import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import {
  MessageCircle, X, Send, Sparkles, ArrowRight, Bot, Loader2, Mic, MicOff,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import {
  bankingAPI, paymentCardsAPI, analyticsAPI, chatbotAPI,
} from '../services/api';

/**
 * Chatbot — floating assistant with a hybrid intent matcher.
 *
 * Architecture:
 *   • NAVIGATION intents — keyword/phrase scoring with light stemming
 *     and a synonym table. Top match navigates the user to a route.
 *   • DATA intents — same matcher, but instead of a static reply, the
 *     intent has a ``dataFetch`` async function that calls our REST
 *     APIs and returns text + structured data to render. This is what
 *     makes "what's my balance" answer with the actual number rather
 *     than just opening the accounts page.
 *   • Fallback — when no intent scores ≥ 2 we show the top 3
 *     candidates as suggestion chips ("did you mean…"), so users with
 *     unusual phrasing still get pointed at the right thing.
 *
 * Pure client-side, no LLM, no API key. The data-aware intents reuse
 * the same REST endpoints the rest of the app already calls.
 */

// ──────────────────────────────────────────────────────────────────────
// NLP helpers — stemming + synonyms
// ──────────────────────────────────────────────────────────────────────

// Tiny suffix-stripping stemmer. Catches common English plurals + verb
// tenses without pulling in a NLP library: "transferring" → "transfer",
// "payments" → "payment", "spent" stays "spent" (irregular, not stemmed
// — caught instead by the synonym map below).
const stem = (word) => {
  if (word.length < 4) return word;
  const suffixes = ['ing', 'ies', 'ied', 'ies', 'ed', 'es', 's'];
  for (const s of suffixes) {
    if (word.endsWith(s) && word.length - s.length >= 3) {
      let stemmed = word.slice(0, -s.length);
      // ies → y (countries → country)
      if (s === 'ies' || s === 'ied') stemmed += 'y';
      return stemmed;
    }
  }
  return word;
};

// Synonym expansion — words that should be treated as equivalent.
// Built bidirectionally: if any token in a group matches, all the
// other tokens in that group are added to the search set. Cheap and
// keyword-table-friendly.
const SYNONYM_GROUPS = [
  ['money', 'cash', 'funds', 'pounds', 'gbp'],
  ['send', 'pay', 'transfer', 'wire', 'remit'],
  ['get', 'receive', 'show', 'view', 'see', 'check', 'look', 'find'],
  ['card', 'cards', 'nfc', 'tag'],
  ['account', 'accounts', 'wallet'],
  ['balance', 'amount', 'total'],
  ['spend', 'spent', 'spending', 'paid', 'outgoing'],
  ['recent', 'latest', 'last', 'past'],
  ['budget', 'limit', 'cap'],
  ['goal', 'target', 'saving', 'savings'],
  ['settings', 'preferences', 'config'],
  ['help', 'how', 'what', 'why', 'where'],
];

const SYNONYM_INDEX = (() => {
  const m = new Map();
  for (const group of SYNONYM_GROUPS) {
    const set = new Set(group);
    for (const word of group) m.set(word, set);
  }
  return m;
})();

const tokenize = (s) => (s || '')
  .toLowerCase()
  .replace(/[^\w\s]/g, ' ')
  .split(/\s+/)
  .filter(Boolean)
  .map(stem);

// Expand a token list with all known synonyms. Used to build the
// "search bag" for an incoming user message.
const expandTokens = (tokens) => {
  const bag = new Set(tokens);
  for (const t of tokens) {
    const syns = SYNONYM_INDEX.get(t);
    if (syns) for (const s of syns) bag.add(stem(s));
  }
  return bag;
};

// Score an intent against the user message.
//
// Three-tier scoring:
//   Multi-word phrase substring match → +3 (strongest signal)
//   Single-word DIRECT match (token in raw user input)  → +2
//   Single-word SYNONYM match (token only in expanded bag) → +1
//
// The DIRECT-vs-SYNONYM split fixes a tie problem: "pay someone"
// should win for the Pay intent, not tie with Transfer. Without the
// split, "pay" hits both ('pay' is a Pay keyword, AND 'pay'∈synonyms-
// of-transfer) and they tie at 1. With the split, Pay scores 2 (direct
// match) and Transfer scores 1 (synonym only) — Pay wins cleanly.
const scoreIntent = (intent, message, directTokens, expandedBag) => {
  const lower = message.toLowerCase();
  let score = 0;
  for (const k of intent.keywords) {
    const kLower = k.toLowerCase();
    if (kLower.includes(' ')) {
      if (lower.includes(kLower)) score += 3;
    } else {
      const stemmed = stem(kLower);
      if (directTokens.has(stemmed)) {
        score += 2;
      } else if (expandedBag.has(stemmed)) {
        score += 1;
      }
    }
  }
  return score;
};

// ──────────────────────────────────────────────────────────────────────
// Intent knowledge base
// ──────────────────────────────────────────────────────────────────────
// Each intent has:
//   id, keywords, reply, [route], [roles], [ctaLabel], [dataFetch]
// dataFetch(ctx) → { text, route?, ctaLabel? }   (async)
//   When provided, replaces the static `reply` with a dynamic answer
//   built from real API data.

const fmtGbp = (n) => new Intl.NumberFormat('en-GB', {
  style: 'currency', currency: 'GBP',
  minimumFractionDigits: 2, maximumFractionDigits: 2,
}).format(Number(n) || 0);

// Helper: small relative-date label so "3h ago" reads better than ISO
const relTime = (iso) => {
  if (!iso) return '';
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
};

const INTENTS = [
  // ── DATA-AWARE intents (run an API call and answer with real data) ──
  {
    id: 'data-balance',
    keywords: ['my balance', 'balance', 'how much money', 'how much do i have', 'how much is in my account'],
    roles: ['customer'],
    dataFetch: async () => {
      try {
        const res = await bankingAPI.getAccounts();
        const accounts = res.data?.results || res.data || [];
        if (!accounts.length) return { text: "You don't have any accounts yet." };
        const lines = accounts.map((a) => {
          const total = a.total_balance || a.balance;
          const card = a.card_balance != null
            ? ` (bank ${fmtGbp(a.balance)} + card ${fmtGbp(a.card_balance)})`
            : '';
          return `• **${a.account_type}** ····${a.account_number?.slice(-4)}: **${fmtGbp(total)}**${card}`;
        });
        const sum = accounts.reduce((s, a) => s + Number(a.total_balance || a.balance || 0), 0);
        return {
          text: `Your total wealth is **${fmtGbp(sum)}** across ${accounts.length} account${accounts.length !== 1 ? 's' : ''}:\n${lines.join('\n')}`,
          route: '/accounts',
          ctaLabel: 'Open Accounts',
        };
      } catch (e) {
        return { text: 'Sorry, I couldn\'t reach your accounts right now.' };
      }
    },
  },
  {
    id: 'data-card-balance',
    keywords: ['card balance', 'how much on my card', 'card amount', 'left on my card'],
    roles: ['customer'],
    dataFetch: async () => {
      try {
        const res = await paymentCardsAPI.getMyCards();
        const cards = res.data?.cards || [];
        if (!cards.length) {
          return {
            text: "You don't have any payment cards yet. Visit the bank to have one issued.",
            route: '/my-cards',
            ctaLabel: 'Open My Cards',
          };
        }
        const lines = cards.map((c) => {
          const start = Number(c.starting_balance);
          const spent = (c.charges || []).reduce((s, ch) => s + Number(ch.amount || 0), 0);
          const left = Math.max(0, start - spent);
          return `• Card ····${c.card_number.slice(-4)}: **${fmtGbp(left)}** of ${fmtGbp(start)} loaded`;
        });
        return {
          text: `You have ${cards.length} card${cards.length !== 1 ? 's' : ''}:\n${lines.join('\n')}`,
          route: '/my-cards',
          ctaLabel: 'Open My Cards',
        };
      } catch (e) {
        return { text: 'Sorry, I couldn\'t reach your cards right now.' };
      }
    },
  },
  {
    id: 'data-recent-txns',
    keywords: ['recent transactions', 'last transactions', 'transaction history', 'recent activity', 'last payments'],
    roles: ['customer'],
    dataFetch: async () => {
      try {
        const res = await bankingAPI.getTransactions({ page_size: 5 });
        const txns = res.data?.results || res.data || [];
        if (!txns.length) return { text: 'No transactions on your accounts yet.' };
        const lines = txns.slice(0, 5).map((t) => {
          const desc = t.description || t.transaction_type;
          const amt = fmtGbp(t.amount);
          return `• ${desc} — **${amt}** · ${relTime(t.created_at)}`;
        });
        return {
          text: `Your last ${Math.min(5, txns.length)} transactions:\n${lines.join('\n')}`,
          route: '/transactions',
          ctaLabel: 'See full history',
        };
      } catch (e) {
        return { text: 'Sorry, I couldn\'t fetch your transactions right now.' };
      }
    },
  },
  {
    id: 'data-monthly-spend',
    keywords: ['this month', 'spent this month', 'monthly spending', 'month total', 'how much have i spent'],
    roles: ['customer'],
    dataFetch: async () => {
      try {
        const res = await analyticsAPI.getWellness();
        const w = res.data || {};
        const total = Number(w.total_spent_this_month || 0);
        const budgetUsed = w.budgets_used_pct;
        let text = `You've spent **${fmtGbp(total)}** this month.`;
        if (budgetUsed != null) {
          text += ` You're at **${Math.round(budgetUsed)}%** of your monthly budgets.`;
        }
        return {
          text,
          route: '/wellness',
          ctaLabel: 'Open Wellness',
        };
      } catch (e) {
        return { text: 'Sorry, I couldn\'t reach the wellness data right now.' };
      }
    },
  },
  {
    id: 'data-goals',
    keywords: ['my goal', 'savings goal', 'how close am i', 'goal progress'],
    roles: ['customer'],
    dataFetch: async () => {
      try {
        const res = await analyticsAPI.getGoals();
        const goals = res.data?.results || res.data || [];
        if (!goals.length) {
          return {
            text: "You don't have any savings goals set up yet.",
            route: '/goals',
            ctaLabel: 'Set up a goal',
          };
        }
        const lines = goals.slice(0, 4).map((g) => {
          const pct = g.progress_percent != null
            ? Math.round(g.progress_percent)
            : Math.round(100 * Number(g.current_amount) / Math.max(1, Number(g.target_amount)));
          return `• **${g.name}**: ${fmtGbp(g.current_amount)} of ${fmtGbp(g.target_amount)} (${pct}%)`;
        });
        return {
          text: `Your savings goals:\n${lines.join('\n')}`,
          route: '/goals',
          ctaLabel: 'Open Savings Goals',
        };
      } catch (e) {
        return { text: 'Sorry, I couldn\'t fetch your savings goals right now.' };
      }
    },
  },

  // ── NAVIGATION intents (static reply + route) ──
  {
    id: 'transfer',
    keywords: ['transfer', 'send to my account', 'move money', 'between accounts', 'internal transfer'],
    reply: 'Use the **Internal Transfer** page to move money between your own ChaseGuard accounts (e.g. current → savings). Need to send to another team\'s bank instead? Try the **Pay** page.',
    route: '/transfer',
    roles: ['customer'],
    ctaLabel: 'Open Internal Transfer',
  },
  {
    id: 'pay',
    keywords: ['pay', 'send money', 'send to team', 'cross team', 'pay another team', 'pay merchant', 'tap to pay', 'card payment'],
    reply: 'The **Pay** page lets you charge your NFC card and route the money to any other team\'s bank on the network. You\'ll need to tap your assigned card to authorise.',
    route: '/pay',
    roles: ['customer'],
    ctaLabel: 'Open Pay',
  },
  {
    id: 'accounts',
    keywords: ['account', 'accounts', 'open account', 'sort code'],
    reply: 'Your **Accounts** page lists every bank account you own with sort codes, account numbers, and current balances.',
    route: '/accounts',
    ctaLabel: 'Open Accounts',
  },
  {
    id: 'history',
    keywords: ['history', 'transactions', 'past payment', 'recent payment', 'see what i spent', 'past activity'],
    reply: 'The **Transactions** page shows every transfer in/out of your accounts. Filter by type, status, or amount.',
    route: '/transactions',
    ctaLabel: 'Open Transactions',
  },
  {
    id: 'scheduled',
    keywords: ['scheduled', 'recurring', 'standing order', 'automatic payment', 'monthly payment', 'set up payment'],
    reply: '**Scheduled Payments** automate recurring transfers — rent, savings sweeps, etc. They run nightly via Celery.',
    route: '/scheduled-payments',
    roles: ['customer'],
    ctaLabel: 'Open Scheduled Payments',
  },

  // NFC cards
  {
    id: 'my-cards',
    keywords: ['my card', 'my cards', 'nfc', 'tap card', 'card activity', 'see my card'],
    reply: 'Your **My Cards** page shows the NFC tap-to-pay cards your bank has issued you, their live balance, and every charge against them.',
    route: '/my-cards',
    roles: ['customer'],
    ctaLabel: 'Open My Cards',
  },
  {
    id: 'get-card',
    keywords: ['get a card', 'new card', 'request card', 'how do i get a card', 'issue card to me'],
    reply: 'Cards are issued by an admin. Visit the bank in person or ask staff to assign you a card from their **Payment Cards** panel.',
    roles: ['customer'],
  },
  {
    id: 'admin-cards',
    keywords: ['issue card', 'link card', 'manage cards', 'nfc inventory', 'program card', 'unlink card'],
    reply: 'The **Payment Cards** admin page lets you issue new cards, link existing tags to customers, and take payments via the NFC reader.',
    route: '/payment-cards',
    roles: ['admin'],
    ctaLabel: 'Open Payment Cards',
  },
  {
    id: 'network',
    keywords: ['network', 'other banks', 'directory', 'all banks', 'team balances', 'topology'],
    reply: 'The **Network Directory** shows every bank on the BU payment network with live balances. Useful for spotting blocked banks and ranking your bank against others.',
    route: '/network',
    roles: ['admin', 'compliance'],
    ctaLabel: 'Open Network Directory',
  },

  // Wellness
  {
    id: 'wellness',
    keywords: ['wellness', 'financial wellness', 'spending overview', 'monthly summary', 'spending dashboard'],
    reply: 'The **Financial Wellness** page summarises your monthly spending, budgets, and savings progress in one view.',
    route: '/wellness',
    roles: ['customer'],
    ctaLabel: 'Open Wellness',
  },
  {
    id: 'budgets',
    keywords: ['budget', 'budgets', 'set budget', 'monthly budget', 'spending limit', 'category limit'],
    reply: 'Set monthly **Budgets** per spending category (Groceries, Dining, etc.) and we\'ll alert you as you approach the limit.',
    route: '/budgets',
    roles: ['customer'],
    ctaLabel: 'Open Budgets',
  },
  {
    id: 'goals',
    keywords: ['goal', 'goals', 'save for', 'saving target', 'target savings'],
    reply: '**Savings Goals** let you set a target (Emergency Fund, Holiday) and track progress visually. Contributions move from your account into the goal pot.',
    route: '/goals',
    roles: ['customer'],
    ctaLabel: 'Open Savings Goals',
  },
  {
    id: 'spending',
    keywords: ['spending trends', 'where did my money go', 'analytics', 'chart of spending'],
    reply: 'See **Spending Trends** for a bar chart breakdown of your outgoing payments per month, by category.',
    route: '/spending-trends',
    roles: ['customer'],
    ctaLabel: 'Open Spending Trends',
  },

  // Security
  {
    id: '2fa',
    keywords: ['2fa', 'two factor', 'two-factor', 'authenticator', 'totp', 'security settings', 'enable 2fa', 'turn on 2fa'],
    reply: 'Enable **two-factor authentication** in Settings → Security. Scan the QR code with Microsoft Authenticator (or any TOTP app) and save the 10 backup codes — they\'re shown only once.',
    route: '/settings/security',
    ctaLabel: 'Open Security Settings',
  },
  {
    id: 'password',
    keywords: ['password', 'change password', 'reset password', 'forgot password'],
    reply: 'You can reset your password via the login page\'s **Forgot password?** link. We email a secure reset token (valid 30 minutes).',
    route: '/forgot-password',
  },

  // Notifications
  {
    id: 'notifications',
    keywords: ['notification', 'notifications', 'alerts', 'inbox', 'bell'],
    reply: 'Your **Notifications** page is your inbox for security alerts, payment receipts, budget warnings, and more. The bell icon in the sidebar shows unread count in real time.',
    route: '/notifications',
    ctaLabel: 'Open Notifications',
  },

  // Fraud (compliance/admin)
  {
    id: 'fraud',
    keywords: ['fraud', 'fraud alert', 'fraud rules', 'investigate', 'risk score', 'flagged transaction'],
    reply: 'The **Fraud Centre** shows open alerts, the rules engine, and pending high-risk transactions awaiting approval.',
    route: '/fraud',
    roles: ['compliance', 'admin'],
    ctaLabel: 'Open Fraud Centre',
  },
  {
    id: 'audit',
    keywords: ['audit', 'audit log', 'who did what', 'who accessed', 'compliance log'],
    reply: 'Every API request is captured in the audit log. Filter by user, action, IP, or status. Compliance + admin only.',
    route: '/transactions',
    roles: ['compliance', 'admin'],
  },

  // Admin
  {
    id: 'admin-dashboard',
    keywords: ['system health', 'admin dashboard', 'admin', 'system status'],
    reply: 'The **Admin Dashboard** shows system health, 30-day activity charts, and lets you manage users + roles.',
    route: '/admin',
    roles: ['admin'],
    ctaLabel: 'Open Admin Dashboard',
  },
  {
    id: 'businesses',
    keywords: ['business', 'businesses', 'merchant', 'sanctioned', 'company list'],
    reply: 'The **Businesses** page lists every merchant in the system, with sanctioned-status flags. Staff-only.',
    route: '/businesses',
    roles: ['teller', 'compliance', 'admin'],
    ctaLabel: 'Open Businesses',
  },

  // General
  {
    id: 'about',
    keywords: ['what is this', 'what is chaseguard', 'what does this app do', 'help me understand', 'about'],
    reply: 'ChaseGuard is an enterprise banking platform with role-based access (Customer, Teller, Compliance, Admin), real-time fraud detection, and an integrated NFC payment network. Built for the JPMorgan × BU programme.',
  },
  {
    id: 'logout',
    keywords: ['log out', 'logout', 'sign out', 'leave'],
    reply: 'Click the **logout button** at the bottom of the sidebar (the door icon next to the notifications bell).',
  },
  {
    id: 'shortcuts',
    keywords: ['shortcut', 'keyboard', 'cmd', 'ctrl k', 'command palette', 'quick navigation'],
    reply: 'Press **⌘K** (or **Ctrl+K** on Windows) anywhere to open the command palette and jump to any page.',
  },
];

// Confidence rules:
//   - Score >= 2 with a clear lead over runner-up → confident commit
//   - Single intent matched → commit (no ambiguity)
//   - Multiple intents tied within 1 point at low score → fallback chips
const MIN_CONFIDENT_SCORE = 2;

const matchIntents = (message, role) => {
  if (!message?.trim()) return { best: null, candidates: [] };
  const tokens = tokenize(message);
  const directTokens = new Set(tokens);
  const expanded = expandTokens(tokens);
  const scored = INTENTS
    .map((intent) => ({ intent, score: scoreIntent(intent, message, directTokens, expanded) }))
    .filter((s) => s.score > 0)
    // Drop intents the caller can't act on
    .filter(({ intent }) => !intent.roles || !role || intent.roles.includes(role))
    .sort((a, b) => b.score - a.score);
  return {
    best: scored[0]?.intent || null,
    bestScore: scored[0]?.score || 0,
    runnerUpScore: scored[1]?.score || 0,
    candidates: scored.slice(0, 3).map((s) => s.intent),
  };
};

// Strip our small bold markdown so the chat renders it cleanly.
const renderMessage = (text) => {
  // Split on either bold markers OR newlines, preserve both.
  const lines = text.split('\n');
  return lines.map((line, li) => {
    const parts = line.split(/(\*\*[^*]+\*\*)/g);
    return (
      <React.Fragment key={li}>
        {parts.map((p, i) => {
          if (p.startsWith('**') && p.endsWith('**')) {
            return <b key={i}>{p.slice(2, -2)}</b>;
          }
          return <span key={i}>{p}</span>;
        })}
        {li < lines.length - 1 && <br />}
      </React.Fragment>
    );
  });
};

// Friendly label for the suggestion chip — strip the "Open …" prefix
// because it reads weird as a question chip.
const suggestionLabel = (intent) => {
  if (intent.ctaLabel) return intent.ctaLabel.replace(/^Open\s+/, '');
  // Fallback: humanise the id
  return intent.id.replace(/-/g, ' ');
};

// ──────────────────────────────────────────────────────────────────────
// Component
// ──────────────────────────────────────────────────────────────────────

// Per-user history key. The previous version used a single global
// key, which leaked one user's chat into the next user's session
// after a logout-then-login on the same browser — including the
// LLM's factual replies built from the previous user's account data.
// Scoping by user.id fixes that.
const STORAGE_KEY_PREFIX = 'cg_chatbot_history_v2';
const LEGACY_GLOBAL_KEY = 'cg_chatbot_history_v1';

// One-time cleanup of the legacy un-scoped key. Runs once per page
// load — harmless if it doesn't exist.
try {
  if (typeof window !== 'undefined' && window.localStorage) {
    window.localStorage.removeItem(LEGACY_GLOBAL_KEY);
  }
} catch (_) { /* ignore */ }

const Chatbot = () => {
  const { user, role } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  // Per-user storage key. When user is null (rare — the chatbot only
  // mounts when authenticated, but defensive) we don't persist at all.
  const userKey = user?.id ? `${STORAGE_KEY_PREFIX}:${user.id}` : null;
  const [messages, setMessages] = useState([]);
  const [thinking, setThinking] = useState(false);
  // Voice-input state. Web Speech API is browser-native (Chrome/Edge
  // ship it as ``webkitSpeechRecognition``) — no install, no API key.
  // Falls back gracefully if the browser doesn't support it.
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState('');
  const recognitionRef = useRef(null);
  const inputRef = useRef(null);
  const scrollRef = useRef(null);

  const speechSupported = typeof window !== 'undefined' &&
    (window.SpeechRecognition || window.webkitSpeechRecognition);

  const firstName = useMemo(() => (
    user?.first_name
    || user?.full_name?.split(' ')[0]
    || (user?.email ? user.email.split('@')[0] : 'there')
  ), [user]);

  // Hydrate (or reset) when the user changes — covers both initial
  // mount and the logout→login-as-different-user case. Without this,
  // the previous user's chat would persist into the new session and
  // their factual replies (about a different person's data) would be
  // visible. Critical privacy guarantee.
  useEffect(() => {
    if (!userKey) {
      setMessages([]);
      return;
    }
    try {
      const raw = localStorage.getItem(userKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          setMessages(parsed.slice(-30));
          return;
        }
      }
    } catch (_) { /* ignore */ }
    setMessages([]);
  }, [userKey]);

  // Persist on every change (small payload, no debounce needed).
  useEffect(() => {
    if (!userKey) return;
    try {
      localStorage.setItem(userKey, JSON.stringify(messages.slice(-30)));
    } catch (_) { /* ignore quota errors */ }
  }, [messages, userKey]);

  // Seed greeting on first open if no history.
  useEffect(() => {
    if (open && messages.length === 0) {
      setMessages([{
        from: 'bot',
        text: `Hi ${firstName}! I'm your ChaseGuard assistant. Ask me how to do something — for example, "what's my balance?" or "show my last transactions".`,
        suggestions: role === 'customer'
          ? ["What's my balance?", 'Show my cards', 'Recent transactions', 'Set up a budget']
          : role === 'admin'
            ? ['Issue a card', 'Network directory', 'System health']
            : role === 'compliance'
              ? ['Open fraud alerts', 'Pending transactions']
              : role === 'teller'
                ? ['Process a deposit']
                : ['What is ChaseGuard?'],
      }]);
    }
  }, [open, messages.length, firstName, role]);

  // Auto-scroll to latest.
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, thinking]);

  // Focus input when panel opens.
  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 100);
  }, [open]);

  // Local heuristic matcher — used as a fallback when the LLM is
  // unavailable. Same logic that used to live directly in `ask`.
  const askLocal = useCallback(async (trimmed) => {
    const { best, bestScore, runnerUpScore, candidates } = matchIntents(trimmed, role);

    if (!best) {
      setMessages((prev) => [...prev, {
        from: 'bot',
        text: "I'm not sure what you're looking for. Try keywords like \"balance\", \"transfer\", \"cards\", or \"budget\". Press **⌘K** anywhere to browse every page.",
        suggestions: ["What's my balance?", 'Send money', 'My cards', 'Recent transactions'],
        via: 'local',
      }]);
      return;
    }

    const isAmbiguousLowMatch =
      bestScore < MIN_CONFIDENT_SCORE
      && candidates.length > 1
      && (bestScore - runnerUpScore) < 1;
    if (isAmbiguousLowMatch) {
      setMessages((prev) => [...prev, {
        from: 'bot',
        text: "I'm not 100% sure what you mean. Did you mean one of these?",
        suggestions: candidates.map((c) => ({
          label: suggestionLabel(c),
          intentId: c.id,
        })),
        via: 'local',
      }]);
      return;
    }

    await fireIntent(best, { via: 'local' });
  }, [role]);

  const ask = useCallback(async (text) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setMessages((prev) => [...prev, { from: 'user', text: trimmed }]);
    setInput('');

    // ── Try the LLM first ──
    // Backend returns 503 with via=fallback_required when Ollama isn't
    // reachable; we silently fall through to the heuristic matcher so
    // the user never sees an error. Any other failure (timeout, 5xx)
    // also degrades gracefully.
    setThinking(true);
    try {
      const res = await chatbotAPI.ask(trimmed);
      const data = res.data || {};
      setMessages((prev) => [...prev, {
        from: 'bot',
        text: data.reply || "Sorry, I'm not sure how to answer that.",
        route: data.route || undefined,
        ctaLabel: data.ctaLabel || undefined,
        via: 'llm',
      }]);
    } catch (err) {
      const status = err.response?.status;
      const fallback = status === 503 || status === 502 ||
                       err.response?.data?.via === 'fallback_required';
      if (fallback) {
        // Silent degrade — no error shown, just use heuristics.
        await askLocal(trimmed);
      } else if (status === 400) {
        setMessages((prev) => [...prev, {
          from: 'bot',
          text: 'Try a shorter question — I cap at 600 characters.',
          via: 'local',
        }]);
      } else {
        // Unknown error: still try the local matcher so the chat keeps
        // moving rather than dead-ending the user.
        await askLocal(trimmed);
      }
    } finally {
      setThinking(false);
    }
  }, [askLocal]);

  // Render an intent's reply (handling dataFetch vs static), used by
  // both the matcher's confident-commit path and by direct chip clicks
  // that already know which intent to fire.
  const fireIntent = useCallback(async (intent, opts = {}) => {
    const via = opts.via || 'local';
    if (intent.dataFetch) {
      setThinking(true);
      try {
        const result = await intent.dataFetch();
        setMessages((prev) => [...prev, {
          from: 'bot',
          text: result.text,
          route: result.route,
          ctaLabel: result.ctaLabel,
          via,
        }]);
      } catch (e) {
        setMessages((prev) => [...prev, {
          from: 'bot',
          text: "Sorry, I couldn't fetch that data right now. Try again in a moment.",
          via,
        }]);
      } finally {
        setThinking(false);
      }
      return;
    }
    setTimeout(() => {
      setMessages((prev) => [...prev, {
        from: 'bot',
        text: intent.reply,
        route: intent.route,
        ctaLabel: intent.ctaLabel,
        via,
      }]);
    }, 220);
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    ask(input);
  };

  // ── Voice input: Web Speech API ──
  // Start a one-shot recognition session; transcript is dropped
  // straight into the input box. The user reviews it and hits send,
  // which keeps the flow predictable (vs fully-automatic submit-on-
  // -finish, which would mis-send half-formed sentences).
  const startListening = useCallback(() => {
    if (!speechSupported) {
      setVoiceError('Voice input not supported in this browser. Try Chrome or Edge.');
      return;
    }
    setVoiceError('');
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new SR();
    rec.lang = 'en-GB';
    rec.continuous = false;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.onstart = () => setListening(true);
    rec.onresult = (event) => {
      // Update the input live as the user speaks. Final transcript on
      // .isFinal === true; interim updates while they're mid-sentence.
      let transcript = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        transcript += event.results[i][0].transcript;
      }
      setInput(transcript);
    };
    rec.onerror = (event) => {
      setListening(false);
      if (event.error === 'no-speech') {
        setVoiceError("I didn't catch that — try again.");
      } else if (event.error === 'not-allowed') {
        setVoiceError('Microphone access denied. Allow it in browser settings.');
      } else {
        setVoiceError(`Voice error: ${event.error}`);
      }
    };
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    try {
      rec.start();
    } catch (e) {
      setListening(false);
      setVoiceError('Could not start microphone.');
    }
  }, [speechSupported]);

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      try { recognitionRef.current.stop(); } catch (_) { /* noop */ }
    }
    setListening(false);
  }, []);

  // Cleanup if the component unmounts mid-listen
  useEffect(() => () => {
    if (recognitionRef.current) {
      try { recognitionRef.current.abort(); } catch (_) { /* noop */ }
    }
  }, []);

  // Suggestion chip click: if the chip carries an intentId, fire that
  // intent directly (skipping the matcher entirely) so an ambiguous
  // label can never re-tie. Otherwise fall back to treating the chip
  // text as a typed query.
  const handleSuggestion = useCallback((s) => {
    if (typeof s === 'object' && s.intentId) {
      const intent = INTENTS.find((i) => i.id === s.intentId);
      if (intent) {
        setMessages((prev) => [...prev, { from: 'user', text: s.label }]);
        fireIntent(intent);
        return;
      }
    }
    const text = typeof s === 'string' ? s : s.label;
    ask(text);
  }, [ask, fireIntent]);
  const handleAction = (route) => {
    setOpen(false);
    navigate(route);
  };
  const clearHistory = () => {
    setMessages([]);
    if (userKey) {
      try { localStorage.removeItem(userKey); } catch (_) { /* ignore */ }
    }
  };

  return (
    <>
      <button
        type="button"
        className="chatbot-fab"
        aria-label="Open assistant"
        onClick={() => setOpen((o) => !o)}
        title="Ask the assistant"
        data-tour="chatbot-fab"
      >
        {open ? <X size={20} /> : <MessageCircle size={20} />}
      </button>

      {open && createPortal(
        <div className="chatbot-panel" role="dialog" aria-label="ChaseGuard assistant">
          <div className="chatbot-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <div className="chatbot-avatar">
                <Bot size={18} />
              </div>
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>Chase Assistant</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  Local · always available
                </div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              {messages.length > 1 && (
                <button
                  type="button"
                  onClick={clearHistory}
                  className="btn btn-secondary"
                  style={{ fontSize: 11, padding: '4px 8px', height: 30 }}
                  title="Clear chat history"
                >
                  Clear
                </button>
              )}
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="btn btn-secondary"
                style={{ width: 30, height: 30, padding: 0 }}
                aria-label="Close"
              >
                <X size={14} />
              </button>
            </div>
          </div>

          <div className="chatbot-messages" ref={scrollRef}>
            {messages.map((m, i) => (
              <div key={i} className={`chatbot-msg chatbot-msg-${m.from}`}>
                {m.from === 'bot' && (
                  <div className="chatbot-msg-avatar" aria-hidden="true">
                    <Bot size={14} />
                  </div>
                )}
                <div className="chatbot-msg-body">
                  <div className="chatbot-msg-bubble">
                    {renderMessage(m.text)}
                  </div>
                  {/* Provenance badge — tells the user which engine
                      answered, mostly so the demo can showcase that
                      "yes, this really is the local Llama" without
                      having to take it on faith. */}
                  {m.from === 'bot' && m.via && (
                    <div style={{
                      fontSize: 10,
                      color: 'var(--text-muted)',
                      marginTop: -2,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      opacity: 0.7,
                    }}>
                      {m.via === 'llm' ? (
                        <><Sparkles size={9} style={{ color: 'var(--accent-cyan)' }} /> Llama 3.1 · local</>
                      ) : (
                        <>📚 local heuristic</>
                      )}
                    </div>
                  )}
                  {m.route && (
                    <button
                      type="button"
                      onClick={() => handleAction(m.route)}
                      className="chatbot-cta"
                    >
                      <Sparkles size={12} />
                      {m.ctaLabel || 'Take me there'}
                      <ArrowRight size={12} />
                    </button>
                  )}
                  {m.suggestions && (
                    <div className="chatbot-suggestions">
                      {m.suggestions.map((s, idx) => {
                        const label = typeof s === 'string' ? s : s.label;
                        return (
                          <button
                            key={`${label}-${idx}`}
                            type="button"
                            className="chatbot-chip"
                            onClick={() => handleSuggestion(s)}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            ))}
            {thinking && (
              <div className="chatbot-msg chatbot-msg-bot">
                <div className="chatbot-msg-avatar" aria-hidden="true">
                  <Bot size={14} />
                </div>
                <div className="chatbot-msg-body">
                  <div className="chatbot-msg-bubble" style={{
                    display: 'inline-flex', alignItems: 'center', gap: 8,
                    color: 'var(--text-muted)',
                  }}>
                    <Loader2 size={12} className="spin" />
                    <span style={{ fontSize: 13 }}>Looking that up…</span>
                  </div>
                </div>
              </div>
            )}
          </div>

          <form className="chatbot-input-row" onSubmit={handleSubmit}>
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={listening ? 'Listening…' : 'Ask me anything…'}
              className="chatbot-input"
              maxLength={300}
              disabled={thinking}
            />
            {speechSupported && (
              <button
                type="button"
                onClick={listening ? stopListening : startListening}
                className="chatbot-send"
                aria-label={listening ? 'Stop listening' : 'Voice input'}
                disabled={thinking}
                style={{
                  background: listening
                    ? 'linear-gradient(135deg, #ef4444, #f97316)'
                    : 'rgba(255,255,255,0.06)',
                  border: listening ? 'none' : '1px solid var(--glass-border)',
                  color: listening ? '#fff' : 'var(--text-secondary)',
                }}
                title={listening ? 'Stop' : 'Speak'}
              >
                {listening ? <MicOff size={14} /> : <Mic size={14} />}
              </button>
            )}
            <button
              type="submit"
              className="chatbot-send"
              aria-label="Send"
              disabled={!input.trim() || thinking}
            >
              <Send size={14} />
            </button>
          </form>
          {voiceError && (
            <div style={{
              padding: '6px 12px', fontSize: 11,
              color: 'var(--accent-red)', textAlign: 'center',
            }}>{voiceError}</div>
          )}
        </div>,
        document.body,
      )}
    </>
  );
};

export default Chatbot;
