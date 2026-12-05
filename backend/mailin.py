"""Import by email: forward a message to the archive address and its attachments become documents.

Pelican reads a dedicated mailbox over IMAP every minute (no port to open on the server):
  PELICAN_INBOX_ADDRESS     the address people forward to, shown in the app (e.g. archivio@example.com)
  PELICAN_IMAP_HOST / _PORT (993) / _USER / _PASSWORD / _FOLDER (INBOX)
  PELICAN_IMAP_SECURITY     ssl | starttls | none (default: ssl on 993, starttls otherwise; none only for a mail
                            server on the same private network, e.g. your own Dovecot in the same Docker network)
  PELICAN_IMAP_DONE_FOLDER  optional: handled messages are moved there (otherwise they are only marked as read)
  PELICAN_IMAP_REQUIRE_AUTH 1 (default): accept only messages whose sender passed SPF or DKIM, according to the
                            Authentication-Results header added by the receiving mail server

New emails are found by UID, not by the read mark: one opened first in a webmail is imported all the same.

Who can send: the email address of a Pelican account, or one of the extra addresses a user added. The documents go
to that user's (first) family. Unknown senders are ignored and get no answer (no backscatter). Known senders get one
email back when every file of the message has an outcome: what was imported, what was a duplicate, what failed."""
import datetime
import email.utils
import imaplib
import os
import re
import threading
import time
import traceback
from email import policy
from email.parser import BytesParser

import db
import i18n
import imports
from famkit import mail

ADDRESS = os.environ.get('PELICAN_INBOX_ADDRESS', '').strip()
HOST = os.environ.get('PELICAN_IMAP_HOST', '')
PORT = int(os.environ.get('PELICAN_IMAP_PORT', '993'))
SECURITY = os.environ.get('PELICAN_IMAP_SECURITY', '').strip().lower() or ('ssl' if PORT == 993 else 'starttls')
USER = os.environ.get('PELICAN_IMAP_USER', '')
PASSWORD = os.environ.get('PELICAN_IMAP_PASSWORD', '')
FOLDER = os.environ.get('PELICAN_IMAP_FOLDER', 'INBOX')
DONE_FOLDER = os.environ.get('PELICAN_IMAP_DONE_FOLDER', '')
REQUIRE_AUTH = os.environ.get('PELICAN_IMAP_REQUIRE_AUTH', '1') not in ('0', 'off', 'false', 'no')
INTERVAL = int(os.environ.get('PELICAN_IMAP_INTERVAL', '60'))

# Small inline images are logos and signatures, not documents
MIN_INLINE_IMAGE = 40 * 1024
SKIP_TYPES = {'application/pkcs7-signature', 'application/x-pkcs7-signature', 'application/pgp-signature',
              'application/ms-tnef', 'text/calendar'}

_status = {'last_check': None, 'last_ok': None, 'last_error': None, 'imported': 0}


def enabled():
    return bool(HOST and USER and PASSWORD)


def status():
    return {'address': ADDRESS or None, 'enabled': enabled(), **_status}


# ---------- Parsing ----------

def sender_of(msg):
    return email.utils.parseaddr(str(msg.get('From', '')))[1].lower()


def authenticated(msg):
    """True when the receiving server says SPF or DKIM passed (and DMARC did not fail).
    Only the topmost Authentication-Results header counts: it is the one added by our own mail server."""
    headers = msg.get_all('Authentication-Results') or []
    if not headers:
        return not REQUIRE_AUTH
    top = str(headers[0]).lower()
    if re.search(r'\bdmarc=fail\b', top):
        return False
    return bool(re.search(r'\b(dkim|spf)=pass\b', top)) or not REQUIRE_AUTH


def attachments(msg):
    """[(file name, bytes)] of the documents in the message, forwarded messages included."""
    out = []
    for part in msg.walk():
        if part.is_multipart() or part.get_content_type() in SKIP_TYPES:
            continue
        name = part.get_filename()
        disposition = (part.get_content_disposition() or '').lower()
        ctype = part.get_content_type()
        if not name and disposition != 'attachment':
            continue  # the body of the message (or of a forwarded one)
        data = part.get_payload(decode=True) or b''
        if ctype.startswith('image/') and disposition != 'attachment' and part.get('Content-ID') and len(data) < MIN_INLINE_IMAGE:
            continue
        if not name:
            ext = {'application/pdf': '.pdf', 'image/jpeg': '.jpg', 'image/png': '.png'}.get(ctype, '')
            name = f'allegato{len(out) + 1}{ext}'
        out.append((name, data))
    return out


def _user_for(conn, address):
    r = conn.execute('''SELECT u.id, u.email, u.name, u.language FROM users u WHERE u.email = ?
                        UNION SELECT u.id, u.email, u.name, u.language FROM mail_senders s JOIN users u ON u.id = s.user_id
                        WHERE s.email = ?''', (address, address)).fetchone()
    if not r:
        return None, None
    fam = conn.execute('SELECT family_id FROM members WHERE user_id = ? ORDER BY created_at LIMIT 1', (r['id'],)).fetchone()
    return r, (fam['family_id'] if fam else None)


def handle_message(raw: bytes):
    """Import one email. Returns an outcome string (also stored in mail_seen)."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    message_id = str(msg.get('Message-ID') or '').strip() or None
    with db.transaction() as conn:
        if message_id and conn.execute('SELECT 1 FROM mail_seen WHERE message_id = ?', (message_id,)).fetchone():
            return 'already_seen'
    address = sender_of(msg)
    subject = str(msg.get('Subject') or '').strip()
    with db.transaction() as conn:
        user, family_id = _user_for(conn, address)
        if not user or not family_id:
            outcome = 'unknown_sender'
        elif not authenticated(msg):
            outcome = 'not_authenticated'
        else:
            outcome = None
        if outcome:
            if message_id:
                conn.execute('INSERT OR IGNORE INTO mail_seen (message_id, outcome) VALUES (?, ?)', (message_id, outcome))
    if outcome:
        print(f'[mailin] message from {address or "?"} ignored: {outcome}', flush=True)
        if outcome == 'not_authenticated':
            # It may be forged, but the answer goes to the real owner of the address, who is one of us
            mail.send(user['email'], *i18n.email('mail_rejected', user['language'], subject=subject or '-'))
        return outcome

    files = attachments(msg)
    batch = imports.new_batch()
    with db.transaction() as conn:
        if files:
            for name, data in files:
                imports.intake(conn, family_id, user['id'], 'email', name, data, batch=batch, email_from=address,
                               email_subject=subject)
        else:
            # No attachments: the message itself is the document (a receipt in the body, a booking…)
            imports.intake(conn, family_id, user['id'], 'email', (subject or 'email')[:80] + '.eml', raw, batch=batch,
                           email_from=address, email_subject=subject, title=subject or None)
        if message_id:
            conn.execute('INSERT OR IGNORE INTO mail_seen (message_id, outcome) VALUES (?, ?)', (message_id, f'imported:{batch}'))
    _status['imported'] += max(1, len(files))
    imports.wake()
    imports.batch_finished(batch)  # all duplicates/errors already: answer now
    return 'imported'


def send_summary(batch):
    """One email to the sender with the outcome of every file of their message."""
    with db.transaction() as conn:
        rows = conn.execute('''SELECT i.file_name, i.status, i.error, i.email_from, i.email_subject, i.user_id,
                                      d.status AS doc_status, d.review_reason, d.title
                               FROM imports i LEFT JOIN documents d ON d.id = i.document_id WHERE i.batch = ? ORDER BY i.id''',
                            (batch,)).fetchall()
        if not rows or not rows[0]['email_from']:
            return
        claimed = conn.execute("UPDATE imports SET batch = 'sent:' || batch WHERE batch = ?", (batch,)).rowcount
        u = conn.execute('SELECT language, mail_reply FROM users WHERE id = ?', (rows[0]['user_id'],)).fetchone()
    if not claimed:
        return  # already sent
    if u and not u['mail_reply']:
        return  # they chose not to get an answer (Family → Email)
    lang = u['language'] if u else i18n.DEFAULT
    lines = []
    for r in rows:
        if r['status'] == 'done':
            state = i18n.tr('imported', lang)
            if r['doc_status'] == 'review':
                state += ' – ' + i18n.tr('to fix', lang) + ': ' + i18n.reason(r['review_reason'], lang)
        elif r['status'] == 'duplicate':
            state = i18n.tr('already in the archive', lang)
        else:
            state = i18n.tr('error', lang) + ': ' + i18n.reason(r['error'], lang)
        lines.append(f'- {r["file_name"]}: {state}')
    from auth import BASE_URL
    mail.send(rows[0]['email_from'], *i18n.email('mail_summary', lang, subject=rows[0]['email_subject'] or '-',
                                                 lines='\n'.join(lines), link=f'{BASE_URL}/#/imports' if BASE_URL else ''))


# ---------- IMAP ----------

def _mailbox_names(box):
    """[(name, delimiter)] of every folder, from LIST."""
    typ, data = box.list()
    out = []
    for line in data or []:
        if not isinstance(line, bytes):
            continue
        m = re.match(rb'\((?P<flags>[^)]*)\) (?P<delim>"[^"]*"|NIL) (?P<name>.+)$', line)
        if m:
            name = m.group('name').decode('utf-8', 'replace').strip()
            if name.startswith('"') and name.endswith('"'):
                name = name[1:-1].replace('\\"', '"').replace('\\\\', '\\')
            delim = m.group('delim').decode().strip('"') if m.group('delim') != b'NIL' else ''
            out.append((name, delim))
    return out


def resolve_folder(box, wanted):
    """The folder to move handled messages to, as the server names it: 'ARCHIVED' may be 'Archived' or
    'INBOX.ARCHIVED' (servers that keep every folder under INBOX). Created when there is none. None = unusable."""
    names = _mailbox_names(box)
    delim = next((d for _, d in names if d), '.')
    for candidate in (wanted, f'INBOX{delim}{wanted}'):
        for name, _ in names:
            if name == candidate:
                return name
        for name, _ in names:
            if name.lower() == candidate.lower():
                return name
    # not there: create it, at the top level or under INBOX if the server wants that
    for candidate in (wanted, f'INBOX{delim}{wanted}'):
        if box.create(_quote(candidate))[0] == 'OK':
            box.subscribe(_quote(candidate))
            print(f'[mailin] folder {candidate} created', flush=True)
            return candidate
    return None


def _quote(name):
    return '"' + name.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _uids(box, criteria):
    typ, data = box.uid('SEARCH', None, criteria)
    if typ != 'OK':
        raise RuntimeError(f'SEARCH {criteria}: {data}')
    return sorted(int(u) for u in (data[0] or b'').split())


def _new_uids(box):
    """The messages to read: those after the last one read (by UID). The first time (or when the server rebuilt the
    folder) the unread ones, as before. Returns (uids as bytes, finish(first failed uid or None))."""
    key = f'{USER}@{HOST}/{FOLDER}'.lower()
    try:
        uidvalidity = int((box.response('UIDVALIDITY')[1] or [b'0'])[0] or 0)
    except (AttributeError, TypeError, ValueError):
        uidvalidity = 0
    with db.transaction() as conn:
        row = conn.execute('SELECT uidvalidity, last_uid FROM mail_cursor WHERE mailbox = ?', (key,)).fetchone()
    if row and uidvalidity and row['uidvalidity'] == uidvalidity:
        last = row['last_uid']
        uids = [u for u in _uids(box, f'UID {last + 1}:*') if u > last]
        top = max(uids, default=last)
    else:
        uids = _uids(box, 'UNSEEN')
        top = max(_uids(box, 'ALL'), default=0)

    def finish(failed):
        # a failed one is tried again next time (those after it too: already imported, they are recognized)
        upto = failed - 1 if failed else top
        if uidvalidity:
            with db.transaction() as conn:
                conn.execute('INSERT INTO mail_cursor (mailbox, uidvalidity, last_uid) VALUES (?, ?, ?) ON CONFLICT (mailbox) '
                             'DO UPDATE SET uidvalidity = excluded.uidvalidity, last_uid = excluded.last_uid', (key, uidvalidity, upto))
    return [str(u).encode() for u in uids], finish


def check_mailbox():
    """Read the new messages once. Errors are kept in the status shown on the Family page."""
    _status['last_check'] = datetime.datetime.now().isoformat(timespec='seconds')
    try:
        box = imaplib.IMAP4_SSL(HOST, PORT, timeout=60) if SECURITY == 'ssl' else imaplib.IMAP4(HOST, PORT, timeout=60)
        if SECURITY == 'starttls':
            box.starttls()
        try:
            box.login(USER, PASSWORD)
            typ, _ = box.select(FOLDER)
            if typ != 'OK':
                raise RuntimeError(f'folder {FOLDER} not found')
            done = resolve_folder(box, DONE_FOLDER) if DONE_FOLDER else None
            moved_error = None
            if DONE_FOLDER and not done:
                moved_error = f'folder {DONE_FOLDER} not found and cannot be created'
            uids, finish = _new_uids(box)
            failed = None
            for uid in uids:
                typ, parts = box.uid('FETCH', uid, '(BODY.PEEK[])')
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw is None:
                    continue
                try:
                    handle_message(raw)
                except Exception:
                    # Leave it unread: it will be tried again at the next check, and the error is visible
                    traceback.print_exc()
                    _status['last_error'] = 'message_failed'
                    failed = failed or int(uid)
                    continue
                box.uid('STORE', uid, '+FLAGS', '(\\Seen)')
                if done:
                    typ, resp = box.uid('COPY', uid, _quote(done))
                    if typ == 'OK':
                        box.uid('STORE', uid, '+FLAGS', '(\\Deleted)')
                    else:
                        moved_error = f'cannot move to {done}: {(resp or [b""])[0]!r}'[:200]
            if done:
                box.expunge()
            finish(failed)
            if moved_error:
                raise RuntimeError(moved_error)   # the messages were imported: only the move failed, shown on Family
        finally:
            try:
                box.logout()
            except Exception:
                pass
        _status['last_ok'] = _status['last_check']
        _status['last_error'] = None
    except Exception as e:
        _status['last_error'] = f'{type(e).__name__}: {e}'[:300]
        print(f'[mailin] {_status["last_error"]}', flush=True)


def start_poller():
    if not enabled():
        print('[mailin] email import off (PELICAN_IMAP_HOST/USER/PASSWORD not set)', flush=True)
        return

    def loop():
        while True:
            check_mailbox()
            time.sleep(INTERVAL)

    threading.Thread(target=loop, daemon=True, name='mail-import').start()
    print(f'[mailin] reading {USER}@{HOST}/{FOLDER} every {INTERVAL}s', flush=True)
