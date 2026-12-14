/**
 * Formatting utilities for currency, dates, and badges.
 */

const CURRENCY_FORMATTER = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/**
 * Format a numeric amount to a standard currency string.
 * @param {number|string} amount
 * @returns {string}
 */
export function formatCurrency(amount) {
  const num = typeof amount === 'number' ? amount : parseFloat(amount);
  if (isNaN(num)) return '₹0.00';
  return CURRENCY_FORMATTER.format(num);
}

/**
 * Format currency with explicit colorblind-accessible sign prefix (+, -, or ⇄).
 * @param {number|string} amount
 * @param {string} type - 'INCOME' | 'EXPENSE' | 'TRANSFER'
 * @returns {string}
 */
export function formatSignedCurrency(amount, type = 'EXPENSE') {
  const num = Math.abs(typeof amount === 'number' ? amount : parseFloat(amount) || 0);
  const base = CURRENCY_FORMATTER.format(num);
  const upper = (type || 'EXPENSE').toUpperCase();
  if (upper === 'INCOME') return `+${base}`;
  if (upper === 'TRANSFER') return `⇄ ${base}`;
  return `-${base}`;
}

/**
 * Format date string into a user-friendly format (e.g., 'Sep 06, 2026').
 * @param {string} dateStr
 * @returns {string}
 */
export function formatDate(dateStr) {
  if (!dateStr) return 'N/A';
  try {
    const parsed = new Date(dateStr);
    if (isNaN(parsed.getTime())) return dateStr;
    return parsed.toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC', // Ensure consistent date display
    });
  } catch {
    return dateStr;
  }
}

/**
 * Format YYYY-MM or YYYY-MM-DD into readable Month Year (e.g. 'July 2026').
 * @param {string} dateStr
 * @returns {string}
 */
export function formatMonthYear(dateStr) {
  if (!dateStr || dateStr === 'ALL') return 'All Months';
  try {
    const parts = dateStr.slice(0, 7).split('-');
    if (parts.length === 2) {
      const year = parseInt(parts[0], 10);
      const month = parseInt(parts[1], 10) - 1;
      const d = new Date(Date.UTC(year, month, 1));
      return d.toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    }
    return dateStr;
  } catch {
    return dateStr;
  }
}

/**
 * Return Tailwind badge classes based on transaction category.
 * @param {string} category
 * @returns {string}
 */
export function getCategoryBadgeClass(category = '') {
  const cat = (category || '').toLowerCase();

  if (cat.includes('food') || cat.includes('dining') || cat.includes('grocery')) {
    return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
  }
  if (cat.includes('paycheck') || cat.includes('income') || cat.includes('bonus') || cat.includes('salary')) {
    return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30';
  }
  if (cat.includes('transfer')) {
    return 'bg-sky-500/15 text-sky-300 border-sky-500/30';
  }
  if (cat.includes('rent') || cat.includes('home') || cat.includes('utilities')) {
    return 'bg-blue-500/15 text-blue-300 border-blue-500/30';
  }
  if (cat.includes('health') || cat.includes('medical')) {
    return 'bg-rose-500/15 text-rose-300 border-rose-500/30';
  }
  if (cat.includes('travel') || cat.includes('transportation')) {
    return 'bg-purple-500/15 text-purple-300 border-purple-500/30';
  }
  if (cat.includes('invest') || cat.includes('sip') || cat.includes('stocks') || cat.includes('saving')) {
    return 'bg-teal-500/15 text-teal-300 border-teal-500/30';
  }
  if (cat.includes('debt')) {
    return 'bg-orange-500/15 text-orange-300 border-orange-500/30';
  }
  return 'bg-slate-700/50 text-slate-300 border-slate-600/50';
}

/**
 * Return Tailwind badge classes for transaction type.
 * @param {string} type
 * @returns {string}
 */
export function getTypeBadgeClass(type = '') {
  const upper = (type || 'EXPENSE').toUpperCase();
  if (upper === 'INCOME') {
    return 'bg-emerald-950/80 text-emerald-400 border-emerald-700/60';
  }
  if (upper === 'TRANSFER') {
    return 'bg-sky-950/80 text-sky-400 border-sky-700/60';
  }
  return 'bg-slate-800/90 text-slate-200 border-slate-600/60';
}

const CLIENT_BANK_CODES = new Set([
  'hdfc', 'sbin', 'icic', 'utib', 'kkbk', 'yesb', 'pytm', 'fdrl', 'barb', 'cnrb',
  'punb', 'idfb', 'indb', 'airp', 'ubin', 'ioba', 'bkid', 'mahb', 'cbin', 'karb',
  'kvbl', 'srcb', 'ratn', 'scbl', 'hsbc', 'citi', 'dbss',
]);
const CLIENT_RAIL_NOISE = new Set([
  'upi', 'imps', 'neft', 'rtgs', 'ach', 'nach', 'ecs', 'pos', 'pcd', 'atm', 'wdl',
  'dr', 'cr', 'd', 'c', 'p2a', 'p2p', 'p2m', 'in', 'out', 'mb', 'inb', 'trf', 'tfr',
  'tx', 'txn', 'transfer', 'to transfer', 'by transfer', 'wdl tfr', 'dep tfr',
]);
const CLIENT_GENERIC_REMARKS = new Set([
  'payment', 'payment from phonepe', 'payment from gpay', 'payment from paytm',
  'sent via upi', 'paid via upi', 'upi', 'upi transaction', 'upi payment', 'pay',
  'paid', 'ok', 'na', 'n/a', 'none', 'nil', 'null', 'others', 'other', 'transfer',
  'fund transfer', 'mobile banking', 'internet banking', 'verify', 'collect',
  'mandate', 'autopay', 'payment on cred', 'payment from amazon pay', 'upi lite',
]);
const CLIENT_UPPER_ACRONYMS = new Set([
  'hdfc', 'sbi', 'icici', 'upi', 'atm', 'btm', 'hsr', 'bmrcl', 'emi', 'sip', 'nps',
  'ppf', 'lic', 'irctc', 'bescom', 'bwssb', 'act', 'llp', 'hp', 'bpcl', 'iocl',
  'kfc', 'tv', 'ac', 'pg', 'bhk', 'gst', 'tds', 'pan', 'tpsl', 'nach', 'ecs',
  'imps', 'neft', 'rtgs', 'fd', 'rd', 'td', 'mf', 'nse', 'bse', 'ola', 'blr', 'slv',
]);

function smartTitleCase(text) {
  const cleaned = String(text || '').replace(/\s+/g, ' ').trim();
  if (!cleaned) return '';
  if (/[A-Z]/.test(cleaned) && /[a-z]/.test(cleaned)) return cleaned;
  return cleaned
    .split(' ')
    .map((tok) => {
      const alnum = tok.toLowerCase().replace(/[^a-z0-9]/g, '');
      if (CLIENT_UPPER_ACRONYMS.has(alnum) || (alnum.length === 1 && /[a-z]/.test(alnum))) {
        return tok.toUpperCase();
      }
      return tok ? tok[0].toUpperCase() + tok.slice(1).toLowerCase() : tok;
    })
    .join(' ');
}

export function extractClientUtr(raw) {
  const str = String(raw || '');
  if (!str) return null;
  const explicit = str.match(/(?:ref(?:\s*no\.?)?|utr|rrn|upi[-\s]?ref|chq\/?ref)\s*[\u003a#-]*\s*(?:upi[-/])?(\d{12})\b/i);
  if (explicit) return explicit[1];
  const plain = str.match(/(?<!\d)\d{12}(?!\d)/);
  return plain ? plain[0] : null;
}

export function extractClientPaymentRail(raw) {
  const str = String(raw || '').replace(/\[[^\]]*\]/g, ' ').trim();
  if (!str) return null;
  const upper = str.toUpperCase();
  if (/\bUPI\b|(?<!\w)VPA\b/.test(upper) || /[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+/.test(str)) return 'UPI';
  if (/\bIMPS\b/.test(upper)) return 'IMPS';
  if (/\bNEFT\b/.test(upper)) return 'NEFT';
  if (/\bRTGS\b/.test(upper)) return 'RTGS';
  if (/\bATM\s*WDL\b|\bATM\b/.test(upper)) return 'ATM';
  if (/^(?:POS|PCD)\b/.test(upper) || /\bPOS\s+\d/.test(upper)) return 'POS';
  if (/\b(?:ACH|NACH|ECS)\b/.test(upper)) return 'ACH';
  if (/\b(?:CREDIT\s+CARD|DEBIT\s+CARD|SPENT\s+ON\s+CARD|CARD\s+[X*\d]{4,})\b/.test(upper)) return 'CARD';
  if (/\bINT\.?\s*PD\b|\bINTEREST\s+(?:CREDIT|PAID)\b/.test(upper)) return 'INT';
  if (/\bSWEEP\s+TRF\b|\bACTIVMONEY\b|\bAUTO\s*SWEEP\b|\bTD\s+CLOSURE\b/.test(upper)) return 'SWEEP';
  return null;
}

/**
 * Fallback cleaner for recorded-demo fixtures or legacy API payloads lacking `display_title`.
 * Mirrors `database.clean_display_title()` in the backend.
 * @param {string} raw
 * @returns {string}
 */
export function cleanNarrationFallback(raw) {
  const trimmed = String(raw || '').replace(/\s+/g, ' ').trim();
  if (!trimmed) return '';
  if (/^(?:prev(?:ious|ous)?\s+balance|opening\s+balance|initial\s+balance|balance\s+b\/?f|month\s+end\s+balance|closing\s+balance)/i.test(trimmed)) {
    return trimmed;
  }

  let noRef = trimmed;
  while (true) {
    const next = noRef.replace(/\s*\(?\b(?:ref(?:\s*no\.?)?|utr|rrn|chq\/?ref)\s*[\u003a#-]*\s*[A-Za-z0-9/-]+\)?\s*$/i, '').trim();
    if (next === noRef) break;
    noRef = next;
  }

  const text = noRef
    .replace(/\[[^\]]*\]/g, ' ')
    .replace(/^(?:TO|BY)\s+TRANSFER\s*[-\u003a/]\s*/i, '')
    .replace(/^(?:WDL|DEP)\s+TFR\s*[-\u003a/]?\s*/i, '')
    .replace(/\s+/g, ' ')
    .replace(/^[\s\-|/\u003a]+|[\s\-|/\u003a]+$/g, '');
  if (!text) return trimmed;

  if (/^int\.?\s*pd\b|^interest\s+(?:credit|paid)\b/i.test(text)) return 'Bank Interest';
  if (/\bactivmoney\b/i.test(text)) return 'ActivMoney Sweep';
  if (/^(?:auto\s*)?sweep\s+trf\b/i.test(text)) return 'Auto Sweep Transfer';
  if (/^(?:td|fd)\s+closure\b/i.test(text)) return 'Fixed Deposit Closure';

  const posMatch = text.match(/^(?:POS|PCD)\s+(?:[A-Za-z0-9*X]{4,20}\s+)?(.+)$/i);
  if (posMatch) {
    const merchant = posMatch[1]
      .replace(/^(?:PAYU|RAZORPAY|BILLDESK|CCA|CASHFREE|INSTAMOJO)\*/i, '')
      .replace(/\b\d{6,}\b/g, ' ')
      .trim();
    if (merchant.replace(/[^A-Za-z]/g, '').length >= 2) return smartTitleCase(merchant);
  }

  const atmMatch = text.match(/^ATM(?:\s+WDL)?[/\-\s]+(.+)$/i);
  if (atmMatch) {
    const parts = atmMatch[1].split(/[/-]+/).map((p) => p.trim()).filter((p) => p && !/^\d+$/.test(p));
    return parts.length ? smartTitleCase(parts.slice(0, 2).join(' ')) : 'ATM Cash Withdrawal';
  }

  const achMatch = text.match(/^(?:ACH|NACH|ECS)\s*(?:[DC]|DR|CR)?\s*[-/\u003a]+\s*(.+)$/i);
  if (achMatch) {
    const body = achMatch[1].replace(/\b\d{6,}\b/g, ' ').trim();
    if (body.replace(/[^A-Za-z]/g, '').length >= 2) return smartTitleCase(body);
  }

  if (/^(?:UPI|IMPS|NEFT|RTGS)\b/i.test(text)) {
    const splitter = text.includes('/') ? '/' : text.includes('*') ? '*' : '-';
    const parts = text.split(splitter).map((p) => p.trim()).filter(Boolean);
    const meaningful = [];
    for (const part of parts) {
      const pClean = part.replace(/\s+/g, ' ').replace(/^[\s\-\u003a,;]+|[\s\-\u003a,;]+$/g, '');
      const low = pClean.toLowerCase();
      if (!pClean || CLIENT_RAIL_NOISE.has(low) || /^(?:upi|imps|neft|rtgs)(?:\s+(?:dr|cr|in|out|p2a|p2p|p2m))?$/.test(low)) {
        continue;
      }
      if (CLIENT_BANK_CODES.has(low) || /^[A-Z]{4}0[A-Z0-9]{6}$/.test(pClean.toUpperCase())) continue;
      if (/^\d+$/.test(pClean) || /^(?:[Xx*]{2,}\d{2,6}|\d{2,6}[Xx*]{2,}\d{2,6}|[Xx*]{4,})$/.test(pClean)) continue;
      if (/^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$/.test(pClean)) continue;
      if (CLIENT_GENERIC_REMARKS.has(low)) continue;
      const noLongDigits = pClean.replace(/\b\d{9,}\b/g, '').trim();
      if (noLongDigits.replace(/[^A-Za-z]/g, '').length < 2) continue;
      if (!meaningful.some((m) => m.toLowerCase() === noLongDigits.toLowerCase())) {
        meaningful.push(noLongDigits);
      }
    }
    if (meaningful.length) {
      const primary = smartTitleCase(meaningful[0]);
      if (meaningful.length >= 2) {
        const remark = smartTitleCase(meaningful[1]);
        if (!primary.toLowerCase().includes(remark.toLowerCase())) {
          return `${primary} · ${remark}`.slice(0, 90);
        }
      }
      return primary.slice(0, 90);
    }
  }

  return smartTitleCase(text).slice(0, 90);
}

export function getTransactionRawNarration(tx) {
  return String(tx?.raw_description || tx?.description || '').trim();
}

export function getTransactionDisplayTitle(tx) {
  const customOrBackend = String(tx?.display_title || '').trim();
  if (customOrBackend) return customOrBackend;
  const raw = getTransactionRawNarration(tx);
  return cleanNarrationFallback(raw) || raw || 'Transaction';
}

export function getTransactionUtr(tx) {
  const stored = String(tx?.utr_reference || '').trim();
  if (stored) return stored;
  return extractClientUtr(getTransactionRawNarration(tx));
}

export function getTransactionRail(tx) {
  const stored = String(tx?.payment_rail || '').trim();
  if (stored) return stored;
  return extractClientPaymentRail(getTransactionRawNarration(tx));
}

export function getRailBadgeClass(rail = '') {
  const r = String(rail || '').toUpperCase();
  if (r === 'UPI') return 'bg-violet-500/15 text-violet-300 border-violet-500/30';
  if (r === 'IMPS' || r === 'NEFT' || r === 'RTGS') return 'bg-sky-500/15 text-sky-300 border-sky-500/30';
  if (r === 'POS' || r === 'CARD') return 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30';
  if (r === 'ATM') return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
  return 'bg-slate-700/60 text-slate-300 border-slate-600/50';
}
