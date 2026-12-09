// Documents: categories, suggested types, formatting of sizes and amounts.
import { language, t } from './i18n.svelte.js';
import { daysFromToday, fmtDate } from './date.js';

export const CATEGORIES = ['identity', 'health', 'child', 'home', 'car', 'tax', 'work', 'purchases', 'bank', 'insurance', 'other'];
export const categoryName = (c) => (c ? t('cat.' + c) : t('cat.none'));

// Typical documents of each category, offered while typing the type (the family's own types come first)
const TYPES = {
  it: {
    identity: ["Carta d'identità", 'Passaporto', 'Patente', 'Tessera sanitaria', 'Codice fiscale', 'Permesso di soggiorno', 'Certificato di nascita', 'Stato di famiglia'],
    health: ['Referto', 'Esami del sangue', 'Ricetta', 'Certificato vaccinale', 'Visita specialistica', 'Lettera di dimissione', 'Scontrino farmacia', 'Fattura medica', 'Esenzione'],
    child: ['Visita pediatrica', 'Libretto vaccinale', 'Certificato medico', 'Iscrizione nido', 'Iscrizione scuola', 'Pagella', 'Retta nido', 'Bilancio di salute'],
    home: ['Bolletta luce', 'Bolletta gas', 'Bolletta acqua', 'Bolletta internet', 'Contratto di affitto', 'Rata mutuo', 'Atto di compravendita', 'Spese condominiali', 'Verbale condominio', 'TARI', 'IMU', 'Planimetria', 'Certificazione impianti'],
    car: ['Libretto di circolazione', 'Certificato di proprietà', 'Polizza RC auto', 'Bollo auto', 'Revisione', 'Tagliando', 'Multa', 'Fattura officina'],
    tax: ['Modello 730', 'Certificazione Unica (CU)', 'F24', 'Ricevuta spesa detraibile', 'Dichiarazione dei redditi', 'ISEE'],
    work: ['Busta paga', 'Contratto di lavoro', 'CUD', 'Lettera di assunzione', 'Nota spese', 'Estratto contributivo'],
    purchases: ['Scontrino', 'Fattura', 'Garanzia', 'Manuale', 'Ricevuta', 'Prova di acquisto'],
    bank: ['Estratto conto', 'Contratto conto corrente', 'Contabile bonifico', 'Rendiconto investimenti', 'Mutuo', 'Carta di credito'],
    insurance: ['Polizza casa', 'Polizza vita', 'Polizza salute', 'Quietanza', 'Denuncia sinistro'],
    other: [],
  },
  en: {
    identity: ['ID card', 'Passport', 'Driving licence', 'Health card', 'Tax code', 'Residence permit', 'Birth certificate'],
    health: ['Medical report', 'Blood test', 'Prescription', 'Vaccination certificate', 'Specialist visit', 'Discharge letter', 'Pharmacy receipt', 'Medical invoice'],
    child: ['Paediatric visit', 'Vaccination booklet', 'Medical certificate', 'Nursery enrolment', 'School enrolment', 'School report', 'Nursery fee'],
    home: ['Electricity bill', 'Gas bill', 'Water bill', 'Internet bill', 'Rental contract', 'Mortgage payment', 'Deed', 'Condominium fees', 'Waste tax', 'Property tax'],
    car: ['Registration document', 'Certificate of ownership', 'Car insurance', 'Car tax', 'MOT / inspection', 'Service', 'Fine', 'Garage invoice'],
    tax: ['Tax return (730)', 'Income statement (CU)', 'F24 payment', 'Deductible expense receipt', 'ISEE'],
    work: ['Payslip', 'Employment contract', 'Hiring letter', 'Expense report', 'Pension statement'],
    purchases: ['Receipt', 'Invoice', 'Warranty', 'Manual', 'Proof of purchase'],
    bank: ['Bank statement', 'Account contract', 'Transfer receipt', 'Investment report', 'Mortgage', 'Credit card'],
    insurance: ['Home insurance', 'Life insurance', 'Health insurance', 'Premium receipt', 'Claim'],
    other: [],
  },
};

/** The types the server can suggest from a document's text (backend/suggest.py), in each language. */
const SUGGESTED_TYPES = {
  it: {
    id_card: "Carta d'identità", passport: 'Passaporto', licence: 'Patente', health_card: 'Tessera sanitaria', f24: 'F24',
    cu: 'Certificazione Unica (CU)', tax_return: 'Modello 730', isee: 'ISEE', payslip: 'Busta paga', bank_statement: 'Estratto conto',
    transfer: 'Contabile bonifico', car_tax: 'Bollo auto', car_insurance: 'Polizza RC auto', fine: 'Multa', tari: 'TARI', imu: 'IMU',
    condo: 'Spese condominiali', bill_power: 'Bolletta luce', bill_gas: 'Bolletta gas', bill_water: 'Bolletta acqua',
    bill_internet: 'Bolletta internet', blood_test: 'Esami del sangue', report: 'Referto', prescription: 'Ricetta',
    pharmacy: 'Scontrino farmacia', medical_invoice: 'Fattura medica', insurance_receipt: 'Quietanza', invoice: 'Fattura',
    receipt: 'Ricevuta', till_receipt: 'Scontrino', warranty: 'Garanzia',
  },
  en: {
    id_card: 'ID card', passport: 'Passport', licence: 'Driving licence', health_card: 'Health card', f24: 'F24 payment',
    cu: 'Income statement (CU)', tax_return: 'Tax return (730)', isee: 'ISEE', payslip: 'Payslip', bank_statement: 'Bank statement',
    transfer: 'Transfer receipt', car_tax: 'Car tax', car_insurance: 'Car insurance', fine: 'Fine', tari: 'Waste tax',
    imu: 'Property tax', condo: 'Condominium fees', bill_power: 'Electricity bill', bill_gas: 'Gas bill', bill_water: 'Water bill',
    bill_internet: 'Internet bill', blood_test: 'Blood test', report: 'Medical report', prescription: 'Prescription',
    pharmacy: 'Pharmacy receipt', medical_invoice: 'Medical invoice', insurance_receipt: 'Premium receipt', invoice: 'Invoice',
    receipt: 'Receipt', till_receipt: 'Receipt', warranty: 'Warranty',
  },
};

/** The text of a suggested type: {key} from the document's text, or {text} chosen for an earlier document. */
export function suggestedType(value) {
  if (!value) return '';
  if (value.text) return value.text;
  return (SUGGESTED_TYPES[language.id] ?? SUGGESTED_TYPES.it)[value.key] ?? '';
}

/** The title a document gets from its file name (as backend/imports.py title_from_name): still to be given a real one. */
export function isFileTitle(title, fileName) {
  const base = (fileName ?? '').split('/').pop().replace(/\.[^.]*$/, '').replaceAll('_', ' ').trim().slice(0, 200) || 'Documento';
  return title === base;
}

/** Types to suggest: the family's own first, then the typical ones of the category. */
export function typeSuggestions(category, own = []) {
  const lang = TYPES[language.id] ?? TYPES.it;
  const typical = category ? lang[category] ?? [] : Object.values(lang).flat();
  return [...new Set([...own, ...typical])];
}

export function fmtSize(bytes) {
  if (bytes == null) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.0', '')} MB`;
}

export function fmtAmount(cents) {
  if (cents == null) return '';
  return new Intl.NumberFormat(language.locale, { style: 'currency', currency: 'EUR' }).format(cents / 100);
}
/** Cents → what the amount field shows ("12,50" in Italian). */
export function amountInput(cents) {
  if (cents == null) return '';
  return new Intl.NumberFormat(language.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false }).format(cents / 100);
}

/** Expiry: { text, level } where level is expired | soon | ok */
export function expiryInfo(date) {
  if (!date) return null;
  const n = daysFromToday(date);
  if (n < 0) return { text: t('expiry.expired_on', { date: fmtDate(date) }), level: 'expired' };
  if (n <= 60) return { text: n === 0 ? t('expiry.today') : t('expiry.in_days', { n }), level: 'soon' };
  return { text: t('expiry.until', { date: fmtDate(date) }), level: 'ok' };
}

/** Message of a reason key (why an import failed or a document is "da sistemare"). */
export const reasonText = (key) => (key ? t('reason.' + key) : '');

/** Highlighted extract from the search: "[[word]]" → <mark>, everything else escaped. */
export function snippetHtml(s) {
  const esc = (x) => x.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  return esc(s).replace(/\[\[/g, '<mark>').replace(/\]\]/g, '</mark>');
}
