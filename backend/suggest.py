"""Filing suggestions from the text read in a document: person (by tax code), amount, date, expiry, issuer, type and
category, plus "like last time": what was chosen for an earlier document of the same issuer.

Only rules, on the family's own server: the documents never leave it. Suggestions are proposals shown in the document
sheet, one tap to take each; nothing is saved until the user saves. They are worked out when the document is opened
(from its current text and the current archive), only for the fields still empty."""
import datetime
import re

# ---------- Tax code: the person ----------

_CF = re.compile(r'\b[A-Z0-9]{6}\s?[A-Z0-9]{2}\s?[A-Z0-9][A-Z0-9]{2}\s?[A-Z0-9][A-Z0-9]{3}[A-Z0-9]\b')
# Where a codice fiscale has letters and where digits (omocodia aside): OCR confuses the look-alikes
_CF_SHAPE = 'LLLLLLNNLNNLNNNL'
_TO_LETTER = str.maketrans('0158264', 'OISBZGA')
_TO_DIGIT = str.maketrans('OQDISBZGLT', '0001582617')


def _cf(raw):
    s = re.sub(r'\s', '', raw.upper())
    if len(s) != 16:
        return None
    out = ''.join(c.translate(_TO_LETTER) if kind == 'L' else c.translate(_TO_DIGIT) for c, kind in zip(s, _CF_SHAPE))
    return out if re.fullmatch(r'[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]', out) else None


def tax_codes(text):
    """The tax codes written in the text, OCR look-alikes (0/O, 1/I, 5/S…) put right."""
    return {c for c in (_cf(m.group(0)) for m in _CF.finditer(text.upper())) if c}


_NAME_LABEL = re.compile(r'nome|denominazion|paziente|intestat|\bsig\.?|\bsigra\b|cliente|alunn|assistit|destinatari|beneficiari|'
                         r'contraente|assicurat|dipendente|titolare', re.I)


def _norm_words(s):
    return re.findall(r"[a-zà-ù']{2,}", s.lower())


def person_by_name(text, people):
    """The id of the one person whose name is in the text: every word of a name of two or more words on one line
    (any order: "Giuliani Filippo"); a one-word name only on a line with, or after, a label such as "paziente" or
    "cognome e nome". None when nobody, or more than one, matches."""
    lines = text.splitlines()
    found = set()
    for p in people:
        words = [w for w in _norm_words(p['name']) if len(w) >= 3]
        if not words:
            continue
        for i, line in enumerate(lines):
            here = set(_norm_words(line))
            if not all(w in here for w in words):
                continue
            if len(words) >= 2 or _NAME_LABEL.search(line) or (i and _NAME_LABEL.search(lines[i - 1])):
                found.add(p['id'])
                break
    return found.pop() if len(found) == 1 else None


# ---------- Amount ----------

_AMOUNT = r'(?<![\d,.])(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})(?![\d,])'
# The labels of the amount due, strongest first
_TOTAL_LABELS = [
    r'totale\s+(?:del\s+)?documento|totale\s+doc\b', r'(?:totale|importo)\s+da\s+pagare|netto\s+a\s+pagare',
    r'totale\s+(?:fattura|bolletta|ricevuta|complessivo|dovuto)|importo\s+totale',
    r'totale\s*:?\s*(?:€|eur\b)|totale\s*:', r'\btotale\b', r'\bimporto\b',
]


def _cents(s):
    return round(float(s.replace('.', '').replace(',', '.')) * 100)


def amount(text):
    """Cents of the amount due: the amounts on the line of the strongest total label (or on the next line,
    for tables with the labels above the figures); the last one of those lines, the largest on it."""
    lines = text.splitlines()
    for label in _TOTAL_LABELS:
        rx = re.compile(label, re.I)
        found = None
        for i, line in enumerate(lines):
            m = rx.search(line)
            if not m:
                continue
            after = re.findall(_AMOUNT, line[m.end():])
            if not after and i + 1 < len(lines):
                after = re.findall(_AMOUNT, lines[i + 1])
            if after:
                found = max(_cents(a) for a in after)
        if found:
            return found
    return None


# ---------- Dates ----------

_MONTHS = {m: i + 1 for i, m in enumerate(['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto',
                                            'settembre', 'ottobre', 'novembre', 'dicembre'])}
_NUMERIC = re.compile(r'(?<!\d)(\d{1,2})\s?[/.\-]\s?(\d{1,2})\s?[/.\-]\s?(\d{4}|\d{2})(?!\d)')
_WORDS = re.compile(r'(?<!\d)(\d{1,2})\s+(' + '|'.join(_MONTHS) + r')\s+(\d{4})', re.I)
_EXPIRY_BEFORE = re.compile(r'(scaden\w*|scade|entro\s+(?:il|e\s+non\s+oltre\s+il)?|valid\w*\s+fino\s+(?:al|a)|'
                            r'data\s+di\s+scadenza|pagare\s+entro)\W{0,12}$', re.I)
_DOC_BEFORE = re.compile(r'(\bdel|\bdata|emess\w*|emission\w*|\bil|\bdatat\w*)\W{0,6}$', re.I)
_SKIP_BEFORE = re.compile(r'(nat[oa]|nascita|dal|periodo|fornitura)\W{0,15}$', re.I)


def _join_split_digits(text):
    """OCR often splits a number: "16/1 1/2026" → "16/11/2026"."""
    return re.sub(r'(?<!\d)(\d{1,2})/(\d) (\d)/(\d{2,4})(?!\d)', r'\1/\2\3/\4', text)


def _dates(text):
    """[(date, the 40 characters before it)] in reading order."""
    text = _join_split_digits(text)
    out = []
    for m in _NUMERIC.finditer(text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        out.append((m.start(), d, mo, y))
    for m in _WORDS.finditer(text):
        out.append((m.start(), int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))))
    result = []
    for start, d, mo, y in sorted(out):
        try:
            result.append((datetime.date(y, mo, d), text[max(0, start - 40):start]))
        except ValueError:
            pass
    return result


def dates(text, today=None):
    """(document date, expiry date), each an ISO date or None."""
    today = today or datetime.date.today()
    doc_date = expiry = None
    plain = []
    for d, before in _dates(text):
        if _EXPIRY_BEFORE.search(before):
            if expiry is None and today.year - 1 <= d.year <= today.year + 30:
                expiry = d
            continue
        if _SKIP_BEFORE.search(before) or not (today.year - 30 <= d.year and d <= today + datetime.timedelta(days=7)):
            continue
        if doc_date is None and _DOC_BEFORE.search(before):
            doc_date = d
        plain.append(d)
    if doc_date is None and plain:
        doc_date = plain[0]
    return (doc_date.isoformat() if doc_date else None, expiry.isoformat() if expiry else None)


# ---------- Issuer ----------

_COMPANY = re.compile(r'\b(s\.?r\.?l\.?s?|s\.?p\.?a\.?|s\.?n\.?c\.?|s\.?a\.?s\.?|onlus|coop\w*|clinica|studio|farmacia|ospedal\w*|'
                      r'poliambulatori\w*|laboratorio|centro|comune|regione|asl|ausl|agenzia|istituto|scuola|universit\w*|'
                      r'banca|assicurazion\w*|energia|servizi|gruppo|condominio)\b', re.I)
_PERSON_TITLE = re.compile(r'\b(dott\w*|avv|ing|arch|geom|rag)\b\.?', re.I)   # a professional: a weaker hint
_NOT_ISSUER = re.compile(r'\b(fattura|ricevuta|documento|pagina|spett\w*|gentile|cliente|codice|cod\.|data|totale|importo|'
                         r'via|viale|piazza|corso|tel|fax|email|cap|p\.?\s?iva|c\.?\s?f\.?|n\.)\b', re.I)


def _clean_line(line):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s.&\'’-]', ' ', line)).strip(' .-')


def issuer(text, known=()):
    """Who issued it: an issuer already in the archive that appears in the text, or else the line of the heading that
    looks most like a name of a company/office (title-cased when shouted)."""
    low = ' ' + re.sub(r'\s+', ' ', text.lower()) + ' '
    for name in sorted(known, key=len, reverse=True):
        if len(name) >= 4 and f' {name.lower()} ' in low:
            return name
    best, best_score = None, 0
    for i, line in enumerate(text.splitlines()[:25]):
        clean = _clean_line(line)
        tokens = clean.split()
        words = [w for w in tokens if len(w) >= 3 and w.isalpha()]
        if len(words) < 2 or len(clean) > 70 or sum(c.isdigit() for c in clean) > 2:
            continue
        # OCR noise (bits of a logo) leaves short tokens: "Sa Dott. Vari p"
        noise = sum(1 for w in tokens if len(w.strip('.')) < 3 and w.lower() not in ('di', 'e', 'de', 'la', 'il', 'del'))
        score = (len(words) + (6 if _COMPANY.search(clean) else 3 if _PERSON_TITLE.search(clean) else 0)
                 - (5 if _NOT_ISSUER.search(clean) else 0) - noise * 2 - i * 0.2)
        if score > best_score:
            best, best_score = clean, score
    if best is None or best_score < 5:
        return None
    return best.title() if best.isupper() else best


def vat_numbers(text):
    """The VAT numbers (partita IVA, 11 digits) written in the text."""
    return set(re.findall(r'(?:p\.?\s?iva|partita\s+iva|vat)\D{0,12}(\d{11})\b', text, re.I))


# ---------- Type and category ----------

# (key, category, pattern): the first that matches wins. The key names one of the typical types the app shows
# (frontend/src/lib/docs.js TYPE_KEYS), in the user's language.
_TYPES = [
    ('id_card', 'identity', r"carta\s+d'?\s?identit|carta\s+di\s+identit"),
    ('passport', 'identity', r'\bpassaporto\b'),
    ('licence', 'identity', r'patente\s+di\s+guida'),
    ('health_card', 'identity', r'tessera\s+sanitaria'),
    ('f24', 'tax', r'\bmodello\s+f24\b|\bf24\b'),
    ('cu', 'tax', r'certificazione\s+unica'),
    ('tax_return', 'tax', r'modello\s+730|dichiarazione\s+dei\s+redditi'),
    ('isee', 'tax', r'\bisee\b'),
    ('payslip', 'work', r'busta\s+paga|cedolino|retribuzione\s+(?:lorda|netta)'),
    ('bank_statement', 'bank', r'estratto\s+(?:di\s+)?conto'),
    ('transfer', 'bank', r'contabile\s+(?:del\s+)?bonifico|bonifico\s+(?:eseguito|disposto|sepa)'),
    ('car_tax', 'car', r'tassa\s+automobilistica|bollo\s+auto'),
    ('car_insurance', 'car', r'r\.?\s?c\.?\s+auto|responsabilit\w+\s+civile\s+auto'),
    ('fine', 'car', r'verbale\s+di\s+(?:accertamento|contestazione)|codice\s+della\s+strada'),
    ('tari', 'home', r'\btari\b|tassa\s+(?:sui\s+)?rifiuti'),
    ('imu', 'home', r'\bimu\b'),
    ('condo', 'home', r'condomin'),
    ('bill_power', 'home', r'energia\s+elettrica|\bkwh\b'),
    ('bill_gas', 'home', r'gas\s+naturale|\bsmc\b'),
    ('bill_water', 'home', r'servizio\s+idrico|acquedotto'),
    ('bill_internet', 'home', r'\bfibra\b|\badsl\b|telefonia'),
    ('blood_test', 'health', r'emocromo|esami\s+del\s+sangue'),
    ('report', 'health', r'\breferto\b'),
    ('prescription', 'health', r'ricetta\s+(?:medica|elettronica|dematerializzata)|\bnre\b'),
    ('pharmacy', 'health', r'\bfarmacia\b'),
    ('medical_invoice', 'health', r'\bfattura\b', r'visita|prestazion\w+\s+sanitari|veterinar|ambulatori|odontoiatr|'
                                                  r'fisioterap|\bdott\.|\bmedic'),
    ('insurance_receipt', 'insurance', r'\bquietanza\b'),
    ('invoice', 'purchases', r'\bfattura\b'),
    ('receipt', 'purchases', r'\bricevuta\b'),
    ('till_receipt', 'purchases', r'\bscontrino\b|documento\s+commerciale'),
    ('warranty', 'purchases', r'\bgaranzia\b'),
]
# A fourth item: a pattern that must match too
_TYPES_RX = [(k, c, re.compile(p, re.I), re.compile(also[0], re.I) if also else None) for k, c, p, *also in _TYPES]


def doc_type(text):
    """(type key, category) from the first 3000 characters, or (None, None)."""
    head = text[:3000]
    for key, category, rx, also in _TYPES_RX:
        if rx.search(head) and (also is None or also.search(head)):
            return key, category
    return None, None


# ---------- Together ----------

def _previous(conn, family_id, doc_id, name, vats):
    """The latest other document of the same issuer (same name, or a VAT number in common) with something chosen."""
    rows = conn.execute('''SELECT id, issuer, category, doc_type, person_id, ocr_text FROM documents
                           WHERE family_id = ? AND id != ? AND deleted_at IS NULL AND status != 'processing'
                             AND (category IS NOT NULL OR doc_type != '' OR person_id IS NOT NULL)
                           ORDER BY COALESCE(doc_date, created_at) DESC, id DESC LIMIT 500''', (family_id, doc_id)).fetchall()
    for r in rows:
        if name and r['issuer'] and r['issuer'].lower() == name.lower():
            return r
        if vats and vats & vat_numbers(r['ocr_text'] or ''):
            return r
    return None


def suggestions(conn, doc, today=None):
    """{field: {value, from}} for the empty fields of a document (a sqlite row or dict), from its text ('text') or
    from the previous document of the same issuer ('previous'). Field names as in the document; doc_type is a
    {key} (one of the app's typical types) or, from a previous document, the text chosen then."""
    text = doc['ocr_text'] or ''
    if doc['status'] == 'processing' or len(text.strip()) < 20:
        return {}
    out = {}

    def offer(field, value, source='text'):
        if value not in (None, '') and doc[field] in (None, '') and field not in out:
            out[field] = {'value': value, 'from': source}

    people = conn.execute('SELECT id, name, tax_code FROM people WHERE family_id = ?', (doc['family_id'],)).fetchall()
    codes = tax_codes(text)
    for p in people:
        if p['tax_code'] and _cf(p['tax_code']) in codes:
            offer('person_id', p['id'])
            break
    offer('person_id', person_by_name(text, people))

    offer('amount_cents', amount(text))
    doc_date, expiry = dates(text, today)
    offer('doc_date', doc_date)
    offer('expiry_date', expiry)

    known = [r[0] for r in conn.execute("SELECT DISTINCT issuer FROM documents WHERE family_id = ? AND issuer != '' "
                                        'AND deleted_at IS NULL', (doc['family_id'],))]
    name = doc['issuer'] or issuer(text, known)
    prev = _previous(conn, doc['family_id'], doc['id'], name, vat_numbers(text))
    if prev:
        offer('issuer', prev['issuer'], 'previous')
        offer('category', prev['category'], 'previous')
        offer('doc_type', prev['doc_type'] and {'text': prev['doc_type']}, 'previous')
        offer('person_id', prev['person_id'], 'previous')
    offer('issuer', name)
    key, category = doc_type(text)
    offer('doc_type', key and {'key': key})
    offer('category', category)
    return out
