"""Filing suggestions from the text read in a document."""
import datetime

import suggest
from conftest import ok
from samples import pdf_with_text

TODAY = datetime.date(2026, 12, 9)


def test_amount_due():
    assert suggest.amount('Totale prestazioni 48,22\nTOTALE: € 60,00') == 6000
    # labels above the figures (tables): the line below
    assert suggest.amount('Tot. Imponibile Tot. Iva TOTALE Doc.\n49,18 10,82 60,00') == 6000
    assert suggest.amount('Importo da pagare: 1.234,56 euro\nTotale 12,00') == 123456
    assert suggest.amount('Imponibile 49,18') is None              # no total label: better nothing than a guess
    assert suggest.amount('Totale q.tà 2 100,00') == 10000          # a space is not a thousands separator


def test_dates():
    # the date after "del"; OCR split "16/1 1/2026" put back together
    assert suggest.dates('Fattura n. 1468 del 16/1 1/2026', TODAY) == ('2026-11-16', None)
    assert suggest.dates('Data emissione 3 novembre 2026\nScadenza 30/11/2026', TODAY) == ('2026-11-03', '2026-11-30')
    assert suggest.dates('Valida fino al 12.05.2031\nRilasciata il 12.05.2021', TODAY) == ('2021-05-12', '2031-05-12')
    # a birth date and a date in the future are not the document's date
    assert suggest.dates('Paziente nato il 12/03/1980\nreferto del 02/12/2026', TODAY) == ('2026-12-02', None)
    assert suggest.dates('Appuntamento 15/03/2027', TODAY) == (None, None)


def test_tax_codes_with_ocr_look_alikes():
    assert suggest.tax_codes('Cod. Fiscale: RSSMRA80A01H501U') == {'RSSMRA80A01H501U'}
    # 0/O, 1/I, 5/S read the wrong way round by the OCR
    assert suggest.tax_codes('C.F. R5SMRA8OA0IH5O1U') == {'RSSMRA80A01H501U'}
    assert suggest.tax_codes('nessun codice qui 1234567890123456') == set()


def test_person_by_name():
    people = [{'id': 1, 'name': 'Filippo'}, {'id': 2, 'name': 'Luca Rossi'}]
    assert suggest.person_by_name('Cognome e nome:\nGiuliani Filippo', people) == 1
    assert suggest.person_by_name('Filippo Brunelleschi, architetto', people) is None    # one word, no label
    assert suggest.person_by_name('Paziente: ROSSI LUCA', people) == 2
    assert suggest.person_by_name('Paziente Filippo\nAlunno Rossi Luca', people) is None  # two people: nobody


def test_issuer():
    text = 'Sa Dott. Vari p\nCLINICA VETERINARIA ARDEATINA\nVia Roma 1\nFattura n. 12'
    assert suggest.issuer(text) == 'Clinica Veterinaria Ardeatina'
    # one already in the archive wins, with its spelling
    assert suggest.issuer('bolletta di ENEL ENERGIA spa', known=['Enel Energia']) == 'Enel Energia'
    assert suggest.issuer('12345\n---') is None


def test_type_and_category():
    assert suggest.doc_type('Fattura n. 3\nVisita cane') == ('medical_invoice', 'health')
    assert suggest.doc_type('Bolletta energia elettrica, consumi in kWh') == ('bill_power', 'home')
    assert suggest.doc_type('Fattura n. 3\nTelevisore 55 pollici') == ('invoice', 'purchases')
    assert suggest.doc_type('Lorem ipsum') == (None, None)


def _upload(family, lines, name='doc.pdf'):
    return family.upload(pdf_with_text(lines), name)['document_id']


def test_document_suggestions(family):
    f = family
    luca = next(p['id'] for p in ok(f.c.post('/api/family/people', json={'name': 'Luca'}), 201) if p['name'] == 'Luca')
    ok(f.c.put(f'/api/tax/people/{luca}', json={'tax_code': 'RSSMRA80A01H501U'}))
    doc = _upload(f, ['STUDIO DENTISTICO SORRISI SRL', 'Fattura n. 7 del 03/11/2026', 'Paziente: codice fiscale RSSMRA80A01H501U',
                      'Visita odontoiatrica', 'Totale documento 180,00'])
    s = ok(f.c.get(f'/api/documents/{doc}'))['suggestions']
    assert s['person_id'] == {'value': luca, 'from': 'text'}
    assert s['amount_cents']['value'] == 18000 and s['doc_date']['value'] == '2026-11-03'
    assert s['issuer']['value'] == 'Studio Dentistico Sorrisi Srl'
    assert s['doc_type']['value'] == {'key': 'medical_invoice'} and s['category']['value'] == 'health'

    # a field already filled in is not suggested again
    ok(f.c.put(f'/api/documents/{doc}', json={'amount': '180', 'category': 'tax', 'doc_type': 'Fattura dentista', 'person_id': luca,
                                              'issuer': 'Dentista Sorrisi'}))
    s = ok(f.c.get(f'/api/documents/{doc}'))['suggestions']
    assert not {'amount_cents', 'category', 'issuer', 'doc_type', 'person_id'} & set(s)

    # like last time: the next invoice of the same issuer gets what was chosen for this one
    nxt = _upload(f, ['Dentista Sorrisi', 'Fattura n. 9 del 01/12/2026', 'Igiene orale', 'Totale documento 90,00'], 'nuova.pdf')
    s = ok(f.c.get(f'/api/documents/{nxt}'))['suggestions']
    assert s['category'] == {'value': 'tax', 'from': 'previous'}
    assert s['doc_type'] == {'value': {'text': 'Fattura dentista'}, 'from': 'previous'}
    assert s['issuer'] == {'value': 'Dentista Sorrisi', 'from': 'previous'}
    assert s['person_id'] == {'value': luca, 'from': 'previous'}


def test_no_suggestions_without_text_or_in_the_trash(family):
    doc = _upload(family, ['x'])
    assert ok(family.c.get(f'/api/documents/{doc}'))['suggestions'] == {}
    doc = _upload(family, ['Fattura n. 7 del 03/11/2026', 'Totale documento 180,00'], 'b.pdf')
    ok(family.c.delete(f'/api/documents/{doc}'))
    assert ok(family.c.get(f'/api/documents/{doc}'))['suggestions'] == {}
