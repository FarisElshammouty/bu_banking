import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Send, AlertCircle, CheckCircle2, Wallet, Loader2, Receipt,
  Building2, RefreshCw, Wifi, ArrowRight, Sparkles, Radio, FileDown,
} from 'lucide-react';
import { paymentCardsAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { generatePayReceipt } from '../utils/pdfReceipt';

/**
 * PayPage — customer-facing cross-team payment.
 *
 * Flow:
 *   1. Pick one of your active cards (auto-selected if you only have one)
 *   2. Pick a destination bank from the live network directory
 *   3. Enter amount + optional note
 *   4. Confirm → backend POST /api/v1/payment-cards/pay/ → network
 *      drains your card and credits the destination team
 *   5. Receipt screen with auth code
 *
 * Unlike the local-terminal "Take payment" flow, this needs no NFC tap —
 * the backend just calls /api/authorize directly with the card number.
 */

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n) || 0);

const fmtCardNumber = (raw) => String(raw || '').replace(/(.{4})/g, '$1 ').trim();

const PayPage = () => {
  const navigate = useNavigate();
  const [cards, setCards] = useState([]);
  const [banks, setBanks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [cardId, setCardId] = useState('');
  const [bankId, setBankId] = useState('');
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  // Instructor-Bank-only routing: when the destination bank is the
  // Instructor Bank, the user picks WHICH internal team account to
  // credit. The team's name flies as merchant_id and the instructor
  // bank routes the deposit accordingly.
  const [instructorBankId, setInstructorBankId] = useState('');
  const [instructorTeams, setInstructorTeams] = useState([]);
  const [targetTeam, setTargetTeam] = useState('');

  // submit phase: idle | working | done | error
  const [phase, setPhase] = useState('idle');
  const [submitErr, setSubmitErr] = useState('');
  const [receipt, setReceipt] = useState(null);

  const fetchAll = useCallback(async () => {
    try {
      // includeSelf so customers can also send to their own bank
       // (useful for testing the integration end-to-end without affecting
       // another team's books, and for legitimate "self-merchant"
       // scenarios e.g. paying our own coffee shop).
      const [myCardsRes, banksRes, teamsRes] = await Promise.all([
        paymentCardsAPI.getMyCards(),
        paymentCardsAPI.getNetworkBanks({ includeSelf: true }),
        // Pre-fetch instructor teams so we don't have a UI delay
        // when the user picks the Instructor Bank in the dropdown.
        // Falls back gracefully if the endpoint is down.
        paymentCardsAPI.getInstructorTeams().catch(() => ({ data: null })),
      ]);
      const myCards = (myCardsRes.data?.cards || [])
        .filter((c) => (c.status || 'active') === 'active');
      setCards(myCards);
      if (myCards.length === 1) setCardId(myCards[0].id);
      // Drop our own bank + any blocked banks from the destination list
      const all = banksRes.data?.banks || [];
      setBanks(all.filter((b) => !b.blocked));
      const t = teamsRes.data || {};
      setInstructorBankId(t.instructor_bank_id || '');
      setInstructorTeams(t.teams || []);
      setError('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load payment data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  // Compute a card's spendable balance with the same precedence as
  // MyCardsPage: prefer the upstream-cached `network_balance` (live,
  // refreshed by MyCardsView on every load), fall back to `starting -
  // sum(charges)` only when the cached figure is missing. Keeps every
  // surface — Pay, My Cards, Card Detail — showing the same number.
  const liveBalance = (card) => {
    if (!card) return 0;
    if (card.network_balance != null) {
      return Math.max(0, Number(card.network_balance));
    }
    const start = Number(card.starting_balance || 0);
    const spent = (card.charges || []).reduce(
      (s, ch) => s + Number(ch.amount || 0), 0,
    );
    return Math.max(0, start - spent);
  };

  const selectedCard = useMemo(
    () => cards.find((c) => c.id === cardId),
    [cards, cardId],
  );
  const cardSpendable = useMemo(() => {
    return liveBalance(selectedCard);
  }, [selectedCard]);

  const selectedBank = useMemo(
    () => banks.find((b) => b.id === bankId),
    [banks, bankId],
  );

  const submit = async () => {
    if (!cardId || !bankId || !amount) return;
    const num = Number(amount);
    if (!Number.isFinite(num) || num <= 0) return;
    // Backend now requires a physical NFC tap matching the cardholder's
    // assigned card. The Pay endpoint blocks for ~30s waiting for the
    // tap, so switch to "tapping" phase first to render the right CTA.
    setPhase('tapping');
    setSubmitErr('');
    try {
      // When the destination is the Instructor Bank, pass the chosen
      // team name as merchant_id so the instructor's bank app routes
      // the deposit to the right internal team account. Otherwise the
      // merchant_id is just the destination bank name (purely for
      // receipt readability).
      const isInstructor = bankId && bankId === instructorBankId;
      const merchantId = isInstructor && targetTeam
        ? targetTeam
        : (selectedBank?.name || 'ChaseGuard');
      const res = await paymentCardsAPI.pay({
        cardId,
        acquiringBankId: bankId,
        amount: num,
        note: note.trim(),
        merchantId,
      });
      // Spread the network response FIRST so locally-known fields
       // (amount, selectedBank, selectedCard) win. The network's
       // /api/authorize response sometimes omits the amount field, and
       // when it does, JS spreads `amount: undefined` on top of our
       // explicit `amount: num`, leaving the receipt showing £0.00.
      setReceipt({
        ...res.data,
        amount: num,
        bank: selectedBank,
        card: selectedCard,
        note: note.trim(),
        // Surface the routed team in the receipt + PDF so the user
        // can see exactly which sub-account they targeted.
        targetTeam: isInstructor && targetTeam ? targetTeam : null,
      });
      setPhase('done');
      // Background refresh so cards/charges show the new tap.
      fetchAll();

      // Optimistic real-time signal for the Network Directory's
      // TransactionFlow visualisation. We have to broadcast through
      // THREE channels because the visualiser might be on a different
      // browser tab (cross-tab) or might mount AFTER the payment
      // happened (e.g. the user pays then navigates to /network):
      //
      //   1. window event       — same-tab listeners (rare, but free)
      //   2. BroadcastChannel   — other tabs' listeners (the main case
      //                           people complain about)
      //   3. localStorage stash — TransactionFlow reads this on mount
      //                           so a pulse still fires if the page
      //                           mounted shortly AFTER the payment
      try {
        const ownBank = banks.find((b) => b.is_self);
        const detail = {
          fromBankId: ownBank?.id || null,
          toBankId: bankId,
          amount: num,
          ts: Date.now(),
        };
        // 1
        window.dispatchEvent(new CustomEvent('chaseguard:network-payment', { detail }));
        // 2
        try {
          const channel = new BroadcastChannel('chaseguard-network');
          channel.postMessage({ type: 'payment', ...detail });
          channel.close();
        } catch (_) { /* BroadcastChannel unsupported (very old browsers) */ }
        // 3
        try {
          localStorage.setItem('chaseguard:last-payment', JSON.stringify(detail));
        } catch (_) { /* storage full / disabled */ }
      } catch (_) { /* CustomEvent unsupported — ignore */ }
    } catch (err) {
      const data = err.response?.data;
      setSubmitErr(data?.detail || data?.upstream?.error || 'Payment failed');
      setPhase('error');
    }
  };

  if (loading) return <SkeletonDashboard />;
  if (error) {
    return (
      <div className="page-enter">
        <div className="alert alert-error" role="alert" style={{ display: 'flex', gap: 10 }}>
          <AlertCircle size={18} /> {error}
        </div>
      </div>
    );
  }

  // No-cards empty state
  if (!cards.length) {
    return (
      <div className="page-enter">
        <div className="page-header">
          <div>
            <h1 className="display">
              Send <span style={{
                background: 'var(--grad-brand)',
                WebkitBackgroundClip: 'text',
                backgroundClip: 'text',
                color: 'transparent',
              }}>Money</span>
            </h1>
            <p>Pay any team's bank directly from your card</p>
          </div>
        </div>
        <div className="card empty-state" style={{ padding: 32 }}>
          <h3 style={{ margin: 0, fontFamily: 'var(--font-display)' }}>You don't have a card yet</h3>
          <p style={{ color: 'var(--text-secondary)', marginTop: 8 }}>
            Visit the bank and ask the teller or admin to issue you a tap-to-pay card. Once
            you have one, you'll be able to pay any team's bank directly from this page.
          </p>
          <Link to="/my-cards" className="btn btn-secondary" style={{ width: 'auto', marginTop: 12 }}>
            Go to My Cards
          </Link>
        </div>
      </div>
    );
  }

  // Receipt screen (after a successful payment)
  if (phase === 'done' && receipt) {
    return (
      <div className="page-enter">
        <div className="page-header">
          <div>
            <h1 className="display">
              Payment <span style={{
                background: 'var(--grad-brand)',
                WebkitBackgroundClip: 'text',
                backgroundClip: 'text',
                color: 'transparent',
              }}>sent</span>
            </h1>
            <p>Confirmation receipt</p>
          </div>
        </div>
        <div className="spotlight-card" style={{ maxWidth: 540, margin: '0 auto' }}>
          <div style={{ textAlign: 'center', padding: '8px 0 18px' }}>
            <div style={{
              width: 64, height: 64, borderRadius: '50%',
              background: 'rgba(0,255,136,0.15)',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              color: 'var(--accent-green)', marginBottom: 12,
            }}>
              <CheckCircle2 size={32} />
            </div>
            <div className="hero-figure num" style={{ marginBottom: 6 }}>
              <span className="hero-figure-currency">£</span>
              <span>{Number(receipt.amount).toFixed(2)}</span>
            </div>
            <div style={{ color: 'var(--text-secondary)' }}>
              sent to <b>{receipt.bank?.name || 'destination bank'}</b>
              {receipt.targetTeam && (
                <> · <b style={{ color: 'var(--accent-cyan)' }}>{receipt.targetTeam}</b></>
              )}
            </div>
            {receipt.authorization_code && (
              <div style={{ marginTop: 10, fontSize: 12, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                auth · {receipt.authorization_code}
              </div>
            )}
          </div>
          <div style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 12,
            padding: 16,
            background: 'rgba(255,255,255,0.04)',
            borderRadius: 12,
            fontSize: 13,
          }}>
            <div>
              <div style={{ color: 'var(--text-muted)', marginBottom: 4 }}>From card</div>
              <div className="num">····{receipt.card?.card_number?.slice(-4)}</div>
            </div>
            <div>
              <div style={{ color: 'var(--text-muted)', marginBottom: 4 }}>To bank</div>
              <div>{receipt.bank?.name}</div>
            </div>
            {receipt.note && (
              <div style={{ gridColumn: '1 / -1' }}>
                <div style={{ color: 'var(--text-muted)', marginBottom: 4 }}>Note</div>
                <div>{receipt.note}</div>
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 18, flexWrap: 'wrap' }}>
            <button
              onClick={() => generatePayReceipt(receipt)}
              className="btn btn-secondary"
              style={{ flex: 1, minWidth: 120 }}
              title="Download a printable PDF receipt"
            >
              <FileDown size={14} /> PDF receipt
            </button>
            <button
              onClick={() => {
                setPhase('idle'); setReceipt(null);
                setAmount(''); setNote('');
              }}
              className="btn btn-secondary"
              style={{ flex: 1, minWidth: 120 }}
            >
              Send another
            </button>
            <button onClick={() => navigate('/my-cards')} className="btn btn-primary" style={{ flex: 1, minWidth: 120 }}>
              <Receipt size={14} /> My Cards
            </button>
          </div>
        </div>
      </div>
    );
  }

  const num = Number(amount);
  const overSpend = Number.isFinite(num) && num > cardSpendable;
  // When sending to the Instructor Bank, the user must also choose
  // which internal team to credit — otherwise the deposit lands in
  // an unspecified bucket and the demo "send to Team5" intent is lost.
  const isInstructorPay = bankId && bankId === instructorBankId;
  const needsTeam = isInstructorPay && instructorTeams.length > 0;
  const valid = cardId && bankId && Number.isFinite(num) && num > 0 && !overSpend
    && (!needsTeam || !!targetTeam);
  const tapping = phase === 'tapping';
  const working = tapping || phase === 'working';

  return (
    <div className="page-enter">
      <div className="page-header">
        <div>
          <h1 className="display">
            Send <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>Money</span>
          </h1>
          <p>Pay any team's bank directly from your card</p>
        </div>
        <button
          className="btn btn-secondary"
          style={{ width: 'auto' }}
          onClick={fetchAll}
        >
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 1fr) 360px',
        gap: 24,
        alignItems: 'start',
      }}>
        {/* Form */}
        <div className="glass-card" style={{ padding: 24 }}>
          {/* Card picker */}
          <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
            Pay from card
          </label>
          {cards.length === 1 ? (
            <div style={{
              padding: 12, borderRadius: 10,
              background: 'rgba(0,212,255,0.08)',
              border: '1px solid rgba(0,212,255,0.2)',
              marginBottom: 18,
              display: 'flex', alignItems: 'center', gap: 12,
            }}>
              <Wifi size={16} style={{ color: 'var(--accent-cyan)' }} />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 500 }}>
                  {cards[0].nickname || `Card ····${cards[0].card_number.slice(-4)}`}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                  {fmtCardNumber(cards[0].card_number)}
                </div>
              </div>
              <div className="num" style={{ fontWeight: 600 }}>{fmtGbp(cardSpendable)}</div>
            </div>
          ) : (
            <select
              className="form-input"
              value={cardId}
              onChange={(e) => setCardId(e.target.value)}
              style={{ marginBottom: 18 }}
            >
              <option value="">— pick a card —</option>
              {cards.map((c) => {
                const left = liveBalance(c);
                return (
                  <option key={c.id} value={c.id}>
                    {c.nickname || `····${c.card_number.slice(-4)}`} · {fmtGbp(left)} available
                  </option>
                );
              })}
            </select>
          )}

          {/* Bank picker */}
          <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
            Send to
          </label>
          <select
            className="form-input"
            value={bankId}
            onChange={(e) => {
              setBankId(e.target.value);
              // Picking a different bank invalidates any previously
              // chosen instructor-team — reset so the form doesn't
              // submit a stale target.
              setTargetTeam('');
            }}
            style={{ marginBottom: 18 }}
          >
            <option value="">— pick a destination bank —</option>
            {banks.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} · network balance {fmtGbp(b.balance)}
              </option>
            ))}
          </select>

          {/* Instructor Bank routing — only shown when the destination
              is the Instructor Bank. Without picking a team, the deposit
              lands in an unspecified bucket on the instructor's side. */}
          {needsTeam && (
            <>
              <label style={{ display: 'block', fontSize: 12, color: 'var(--accent-cyan)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
                Target team within Instructor Bank
              </label>
              <select
                className="form-input"
                value={targetTeam}
                onChange={(e) => setTargetTeam(e.target.value)}
                style={{ marginBottom: 6 }}
              >
                <option value="">— pick a team —</option>
                {instructorTeams.map((t) => (
                  <option key={t.id || t.name} value={t.name}>
                    {t.name} · current balance {fmtGbp(t.balance)}
                  </option>
                ))}
              </select>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 18, lineHeight: 1.5 }}>
                The Instructor Bank routes incoming deposits to internal team
                accounts based on the merchant ID. Pick the team whose balance
                should tick up.
              </div>
            </>
          )}

          {/* Amount */}
          <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
            Amount (£)
          </label>
          <input
            type="number"
            min="0.01"
            step="0.5"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className="form-input"
            placeholder="0.00"
            style={{
              fontSize: 28, textAlign: 'center', fontFamily: 'var(--font-mono)',
              padding: '14px',
              marginBottom: 6,
            }}
            autoFocus
          />
          <div style={{
            display: 'flex', justifyContent: 'space-between',
            fontSize: 12, color: overSpend ? 'var(--accent-red)' : 'var(--text-muted)',
            marginBottom: 18,
          }}>
            <span>
              {selectedCard
                ? `Spendable: ${fmtGbp(cardSpendable)}`
                : 'Pick a card to see your balance'}
            </span>
            {overSpend && (
              <span><AlertCircle size={11} style={{ verticalAlign: -1 }} /> Exceeds available</span>
            )}
          </div>

          {/* Note */}
          <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
            Note (optional)
          </label>
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="form-input"
            placeholder="e.g. Coffee, Lunch, Rent"
            maxLength={200}
            style={{ marginBottom: 18 }}
          />

          {phase === 'error' && (
            <div className="alert alert-error" style={{ marginBottom: 14, display: 'flex', gap: 10 }}>
              <AlertCircle size={16} /> <span>{submitErr}</span>
            </div>
          )}

          <button
            className="btn btn-primary"
            onClick={submit}
            disabled={!valid || working}
            style={{ width: '100%', padding: '14px', fontSize: 15 }}
          >
            {tapping ? (
              <><Radio size={16} className="spin" /> Tap your card now…</>
            ) : working ? (
              <><Loader2 size={16} className="spin" /> Sending…</>
            ) : (
              <><Send size={16} /> Send {amount ? fmtGbp(amount) : 'payment'}</>
            )}
          </button>

          {tapping && (
            <div style={{
              marginTop: 14,
              padding: '14px 16px',
              borderRadius: 10,
              background: 'rgba(0,212,255,0.08)',
              border: '1px solid rgba(0,212,255,0.25)',
              display: 'flex',
              gap: 10,
              alignItems: 'flex-start',
            }}>
              <Radio size={16} style={{ color: 'var(--accent-cyan)', flexShrink: 0, marginTop: 2 }} />
              <div style={{ fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                Place your card ····{selectedCard?.card_number?.slice(-4)} on the NFC reader.
                You have ~30 seconds. Any other card will be rejected.
              </div>
            </div>
          )}

          <div style={{
            marginTop: 14, fontSize: 12, color: 'var(--text-muted)',
            textAlign: 'center', lineHeight: 1.5,
          }}>
            Payments go through the BU payment network instantly. Your card balance drops
            and the destination bank's balance ticks up — there's no settlement delay.
          </div>
        </div>

        {/* Sidebar: live preview + recent destinations */}
        <div>
          <div className="glass-card" style={{ padding: 22, marginBottom: 18 }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 10 }}>
              Payment Preview
            </div>
            {selectedCard && selectedBank && Number.isFinite(num) && num > 0 ? (
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <div style={{
                    width: 36, height: 36, borderRadius: 8,
                    background: 'rgba(0,212,255,0.12)',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    color: 'var(--accent-cyan)',
                  }}>
                    <Wifi size={16} />
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 500 }}>Your card</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      ····{selectedCard.card_number.slice(-4)}
                    </div>
                  </div>
                  <div className="num" style={{ fontSize: 13 }}>{fmtGbp(cardSpendable)}</div>
                </div>
                <div style={{
                  display: 'flex', justifyContent: 'center', alignItems: 'center',
                  margin: '6px 0', color: 'var(--accent-purple)',
                }}>
                  <ArrowRight size={18} />
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div style={{
                    width: 36, height: 36, borderRadius: 8,
                    background: 'rgba(168,85,247,0.12)',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    color: 'var(--accent-purple)',
                  }}>
                    <Building2 size={16} />
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 500 }}>{selectedBank.name}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                      {selectedBank.id.slice(0, 8)}…
                    </div>
                  </div>
                </div>
                <div style={{
                  marginTop: 16,
                  padding: '10px 12px',
                  borderRadius: 10,
                  background: 'var(--grad-brand-soft)',
                  border: '1px solid rgba(0,212,255,0.25)',
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                }}>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>You'll send</span>
                  <span className="num" style={{ fontWeight: 700, fontSize: 18 }}>
                    {fmtGbp(num)}
                  </span>
                </div>
                <div style={{
                  marginTop: 8, fontSize: 11, color: 'var(--text-muted)', textAlign: 'center',
                }}>
                  Card ends with: <b className="num">{fmtGbp(cardSpendable - num)}</b>
                </div>
              </div>
            ) : (
              <div style={{ color: 'var(--text-muted)', fontSize: 13, lineHeight: 1.6 }}>
                <Sparkles size={14} style={{ verticalAlign: -2, marginRight: 6 }} />
                Pick a card, a destination bank and an amount to preview the payment.
              </div>
            )}
          </div>

          {/* Helpful context: quick stats about the network */}
          <div className="glass-card" style={{ padding: 22 }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 10 }}>
              Network
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.6 }}>
              <Building2 size={14} style={{ verticalAlign: -2, marginRight: 6 }} />
              <b>{banks.length}</b> destination banks available right now.
            </div>
            <div style={{
              fontSize: 12, color: 'var(--text-muted)',
              marginTop: 10, paddingTop: 10,
              borderTop: '1px solid var(--glass-border)',
            }}>
              All amounts settle instantly through the BU payment network.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default PayPage;
