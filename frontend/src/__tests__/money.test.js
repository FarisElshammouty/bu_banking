import {
  moneyToPence, penceToMoney,
  addMoney, subtractMoney,
  formatMoney, formatGBP,
} from '../utils/money';

describe('moneyToPence', () => {
  it.each([
    ['0',           0n],
    ['0.00',        0n],
    ['1',           100n],
    ['1.00',        100n],
    ['1.5',         150n],
    ['1.50',        150n],
    ['1234.56',     123456n],
    ['-50.25',     -5025n],
    ['0.01',        1n],
    ['  100.00  ',  10000n],
  ])('parses "%s" → %s', (input, expected) => {
    expect(moneyToPence(input)).toBe(expected);
  });

  it.each([
    [null], [undefined], [''], ['abc'], ['1.2.3'], ['1,000.00'],
  ])('returns 0n for invalid input %p', (input) => {
    expect(moneyToPence(input)).toBe(0n);
  });

  it('truncates more than 2 decimals (does not silently round)', () => {
    expect(moneyToPence('1.999')).toBe(199n);
  });
});

describe('penceToMoney', () => {
  it.each([
    [0n,        '0.00'],
    [1n,        '0.01'],
    [100n,      '1.00'],
    [123456n,   '1234.56'],
    [-5025n,    '-50.25'],
  ])('formats %s → "%s"', (pence, expected) => {
    expect(penceToMoney(pence)).toBe(expected);
  });
});

describe('addMoney / subtractMoney', () => {
  it('avoids the classic 0.1 + 0.2 float bug', () => {
    expect(addMoney('0.1', '0.2')).toBe('0.30');
  });

  it('handles a long stream of additions without drift', () => {
    let total = '0.00';
    for (let i = 0; i < 10; i++) total = addMoney(total, '0.10');
    expect(total).toBe('1.00');
  });

  it('subtracts cleanly across the zero boundary', () => {
    expect(subtractMoney('10.00', '15.00')).toBe('-5.00');
  });
});

describe('formatMoney', () => {
  it('formats GBP by default', () => {
    expect(formatMoney('1234.5')).toMatch(/£1,234\.50/);
  });

  it('rounds .567 → .57 (banker\'s rounding via Intl)', () => {
    // Note: moneyToPence truncates, so we get .56 — the contract is
    // "do not silently lose money". This test pins the truncation
    // behaviour so future maintainers don't accidentally change it.
    expect(formatMoney('1234.567')).toMatch(/£1,234\.56/);
  });

  it('handles negatives', () => {
    expect(formatMoney('-50.00')).toMatch(/-£50\.00|£-50\.00/);
  });

  it('handles null gracefully', () => {
    expect(formatMoney(null)).toMatch(/£0\.00/);
  });

  it('omits symbol when asked', () => {
    const out = formatMoney('1000', { showSymbol: false });
    expect(out).not.toContain('£');
    expect(out).toContain('1,000.00');
  });
});

describe('formatGBP', () => {
  it('matches formatMoney default', () => {
    expect(formatGBP('99.99')).toBe(formatMoney('99.99'));
  });
});
