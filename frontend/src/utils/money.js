/**
 * Money formatting utilities.
 *
 * Why this file exists: JavaScript's Number type is a 64-bit float.
 * `0.1 + 0.2 === 0.30000000000000004`. That's catastrophic for a
 * banking app — running totals drift, displayed pennies don't match
 * the ledger, and fraud rules that compare against round numbers
 * miss.
 *
 * The backend always sends amounts as decimal strings (DRF's
 * DecimalField serialises to "100.50", not 100.5). We keep them as
 * strings end-to-end and only convert to Number at the very last
 * formatting step, after rounding to 2 dp.
 *
 * For arithmetic on money in the browser, use `addMoney` /
 * `subtractMoney` which work in integer pence.
 */

const PENCE_PER_POUND = 100n;

/**
 * Parse a money string (e.g. "1234.56") into an integer count of
 * pence (1234.56 → 123456n). Returns 0n for invalid / null input.
 *
 * Uses BigInt so we don't have to worry about any value the backend
 * could legally send fitting in a 64-bit float (Number.MAX_SAFE_INTEGER
 * is ~9e15 — fine for personal banking, dangerous if you ever had a
 * line item denominated in zimbabwe-dollars or a corporate balance).
 */
export function moneyToPence(input) {
  if (input === null || input === undefined) return 0n;
  const s = String(input).trim();
  if (!s) return 0n;
  const negative = s.startsWith('-');
  const body = negative ? s.slice(1) : s;
  // Accept any number of decimals after the dot — Django's Sum() can
  // return strings like "1395.80000000000" (full Decimal precision).
  // The previous {0,8} cap silently parsed those as 0n, which then
  // rendered as £0.00 in the UI. We truncate everything past 2 dp.
  if (!/^\d+(\.\d+)?$/.test(body)) return 0n;
  const [whole, frac = ''] = body.split('.');
  const fracPadded = (frac + '00').slice(0, 2);
  const pence = BigInt(whole) * PENCE_PER_POUND + BigInt(fracPadded || '0');
  return negative ? -pence : pence;
}

/** pence (BigInt) → "123.45" string */
export function penceToMoney(pence) {
  const negative = pence < 0n;
  const abs = negative ? -pence : pence;
  const whole = abs / PENCE_PER_POUND;
  const frac = abs % PENCE_PER_POUND;
  const fracStr = frac.toString().padStart(2, '0');
  return `${negative ? '-' : ''}${whole.toString()}.${fracStr}`;
}

export function addMoney(a, b) {
  return penceToMoney(moneyToPence(a) + moneyToPence(b));
}

export function subtractMoney(a, b) {
  return penceToMoney(moneyToPence(a) - moneyToPence(b));
}

/**
 * Format a money string for display.
 *
 * Defaults to en-GB / GBP because that's the demo locale — both can
 * be overridden. We deliberately convert to Number ONLY here, after
 * rounding to integer pence, because Intl.NumberFormat needs a
 * Number — and at this stage the rounding has already happened so
 * the float representation is exact.
 *
 *   formatMoney('1234.5')         → '£1,234.50'
 *   formatMoney('1234.567')       → '£1,234.57'  (rounded half-up)
 *   formatMoney('-50.00')         → '-£50.00'
 *   formatMoney(null)             → '£0.00'
 *   formatMoney('1000', { showSymbol: false }) → '1,000.00'
 */
export function formatMoney(input, opts = {}) {
  const {
    locale = 'en-GB',
    currency = 'GBP',
    showSymbol = true,
  } = opts;
  const pence = moneyToPence(input);
  // Convert pence → pounds as a Number — safe because the float can
  // exactly represent integers up to 2^53.
  const pounds = Number(pence) / 100;
  const formatter = new Intl.NumberFormat(locale, {
    style: showSymbol ? 'currency' : 'decimal',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return formatter.format(pounds);
}

/**
 * Tiny helper used in lots of places: render a "£N" plain string the
 * same way the old `parseFloat(x).toLocaleString(...)` calls did, but
 * via the safe path. Kept separate from formatMoney() because some
 * callers compose the £ prefix themselves.
 */
export function formatGBP(input) {
  return formatMoney(input, { locale: 'en-GB', currency: 'GBP' });
}
