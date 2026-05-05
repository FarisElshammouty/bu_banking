import jsPDF from 'jspdf';

/**
 * Generate a printable PDF receipt for a Pay-page transaction.
 *
 * Mirrors the on-screen receipt: brand header, big amount, sender/
 * destination breakdown, auth code, and a footer with the network
 * settlement note. Renders client-side (no backend roundtrip) so it
 * downloads instantly.
 */
export function generatePayReceipt(receipt) {
  const doc = new jsPDF({
    orientation: 'portrait',
    unit: 'pt',
    format: 'a5',  // postcard-sized — mimics real card receipts
  });

  const NAVY = [0, 58, 112];
  const CYAN = [0, 212, 255];
  const GREEN = [0, 184, 107];
  const GREY = [110, 110, 110];
  const PAGE_W = doc.internal.pageSize.getWidth();
  let y = 0;

  // ── Brand header bar ──
  doc.setFillColor(...NAVY);
  doc.rect(0, 0, PAGE_W, 56, 'F');
  doc.setTextColor(255, 255, 255);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(18);
  doc.text('ChaseGuard', 24, 28);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9);
  doc.text('Payment Receipt', 24, 44);

  // Right-aligned receipt date
  const printedAt = new Date().toLocaleString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  });
  doc.setFontSize(8);
  doc.text(printedAt, PAGE_W - 24, 28, { align: 'right' });

  y = 90;

  // ── Status row ──
  doc.setFillColor(220, 252, 231);
  doc.roundedRect(24, y, PAGE_W - 48, 36, 6, 6, 'F');
  doc.setTextColor(...GREEN);
  doc.setFontSize(11);
  doc.setFont('helvetica', 'bold');
  doc.text('Approved', 36, y + 22);
  if (receipt.authorization_code) {
    doc.setFont('helvetica', 'normal');
    doc.setTextColor(...GREY);
    doc.setFontSize(9);
    doc.text(`Auth ${receipt.authorization_code}`, PAGE_W - 36, y + 22, { align: 'right' });
  }
  y += 60;

  // ── Headline amount ──
  doc.setTextColor(0, 0, 0);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(10);
  doc.setTextColor(...GREY);
  doc.text('AMOUNT SENT', 24, y);
  y += 18;
  doc.setTextColor(...NAVY);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(36);
  const amount = Number(receipt.amount || 0).toFixed(2);
  doc.text(`£${amount}`, 24, y);
  y += 28;

  // ── Beneficiary line ──
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(11);
  doc.setTextColor(0, 0, 0);
  doc.text(`To: ${receipt.bank?.name || 'Destination bank'}`, 24, y);
  y += 32;

  // ── Detail block ──
  const detail = [
    ['From card', receipt.card?.card_number
      ? `····${receipt.card.card_number.slice(-4)}`
      : '—'],
    ['To bank', receipt.bank?.name || '—'],
    ['Bank ID', receipt.bank?.id ? `${receipt.bank.id.slice(0, 8)}…${receipt.bank.id.slice(-4)}` : '—'],
    ['Reference', receipt.authorization_code || '—'],
    ['Note', receipt.note || '—'],
  ];

  doc.setDrawColor(220, 220, 220);
  doc.line(24, y, PAGE_W - 24, y);
  y += 14;

  doc.setFontSize(9);
  for (const [label, value] of detail) {
    doc.setTextColor(...GREY);
    doc.text(label.toUpperCase(), 24, y);
    doc.setTextColor(0, 0, 0);
    doc.setFont('helvetica', 'normal');
    // Right-align values; truncate if too long
    const v = String(value).length > 32
      ? String(value).slice(0, 32) + '…'
      : String(value);
    doc.text(v, PAGE_W - 24, y, { align: 'right' });
    y += 18;
  }
  y += 8;

  doc.line(24, y, PAGE_W - 24, y);
  y += 24;

  // ── Footer ──
  doc.setTextColor(...GREY);
  doc.setFontSize(8);
  doc.text(
    'Settled instantly via the BU payment network.',
    PAGE_W / 2, y, { align: 'center' },
  );
  y += 12;
  doc.text(
    'ChaseGuard · JPMorgan × BU Software Engineering in Industry',
    PAGE_W / 2, y, { align: 'center' },
  );
  y += 12;
  doc.setTextColor(...CYAN);
  doc.text('chaseguard.local', PAGE_W / 2, y, { align: 'center' });

  // ── Save with descriptive filename ──
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
  const filename = `chaseguard-receipt-${receipt.authorization_code || stamp}.pdf`;
  doc.save(filename);
}
