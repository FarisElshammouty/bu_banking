"""
Chatbot services — Ollama client + prompt builder + user-context snapshot.

Local LLM only (Llama 3.1 via Ollama). No paid API. The Ollama daemon
runs on the user's laptop at ``localhost:11434``; if it isn't running
we raise ``OllamaUnavailable`` and the frontend falls back to its
heuristic matcher. Zero hard dependency.

Why proxy through Django at all (vs the browser calling Ollama directly):
  • Ollama doesn't ship CORS headers — direct browser calls fail.
  • The system prompt embeds the *server's* knowledge of who the user
    is and what data they own. Keeping that assembly server-side stops
    a malicious client from impersonating someone else's context.
  • Easy to swap providers (Anthropic / OpenAI / on-prem) without
    touching the React code.
"""
from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class OllamaUnavailable(Exception):
    """Raised when the local Ollama daemon can't be reached."""


class OllamaError(Exception):
    """Raised when Ollama responds but the call failed."""


# ──────────────────────────────────────────────────────────────────────
# User-context snapshot
# ──────────────────────────────────────────────────────────────────────

def _format_money(value) -> str:
    try:
        return f'£{Decimal(str(value)):,.2f}'
    except Exception:  # noqa: BLE001
        return f'£{value}'


def build_user_context(user) -> dict:
    """Snapshot the caller's banking state for the LLM prompt.

    Read-only, fast (single-digit number of queries), tolerant of
    missing fields (so this works for fresh accounts too).
    """
    if user is None or not user.is_authenticated:
        return {'authenticated': False}

    role = getattr(user, 'role', None) or 'customer'
    full_name = (
        user.get_full_name()
        or getattr(user, 'username', None)
        or user.email
    )

    ctx: dict[str, Any] = {
        'authenticated': True,
        'first_name': (user.first_name or full_name.split(' ')[0]) if full_name else 'there',
        'full_name': full_name,
        'email': user.email,
        'role': role,
    }

    # Customer-specific facts — staff users don't need this and surfacing
    # it would be confusing in their UI.
    if role == 'customer':
        try:
            from banking.models import BankAccount, Transaction
            accounts = list(
                BankAccount.objects
                .filter(owner=user)
                .order_by('-balance')[:5]
            )
            ctx['accounts'] = [
                {
                    'type': a.account_type,
                    'last4': a.account_number[-4:] if a.account_number else '',
                    'balance': str(a.balance),
                }
                for a in accounts
            ]
            total_bank = sum((a.balance for a in accounts), Decimal('0'))

            from payment_cards.models import PaymentCard
            cards = list(
                PaymentCard.objects.filter(
                    cardholder=user,
                    status=PaymentCard.Status.ACTIVE,
                ).select_related('linked_account')[:5]
            )
            total_cards = sum(
                (c.network_balance or Decimal('0') for c in cards),
                Decimal('0'),
            )
            ctx['cards'] = [
                {
                    'last4': c.card_number[-4:],
                    'balance': str(c.network_balance) if c.network_balance is not None else 'unknown',
                    'starting_balance': str(c.starting_balance),
                    'nickname': c.nickname or '',
                }
                for c in cards
            ]
            ctx['total_balance'] = str(total_bank + total_cards)
            ctx['bank_balance'] = str(total_bank)
            ctx['card_balance'] = str(total_cards)

            recent = list(
                Transaction.objects
                .filter(sender_account__owner=user)
                .select_related('receiver_account', 'business')
                .order_by('-created_at')[:5]
            )
            ctx['recent_transactions'] = [
                {
                    'amount': str(t.amount),
                    'description': t.description or t.transaction_type,
                    'when': t.created_at.strftime('%Y-%m-%d %H:%M'),
                }
                for t in recent
            ]
        except Exception:  # noqa: BLE001
            logger.exception('failed to build customer context for chatbot')

    return ctx


# ──────────────────────────────────────────────────────────────────────
# System prompt — routes available per role + behavioural instructions
# ──────────────────────────────────────────────────────────────────────

ROUTES_BY_ROLE = {
    'customer': [
        ('/dashboard',           'Main dashboard with balance, smart insights, quick actions'),
        ('/accounts',            'List of bank accounts with sort codes and balances'),
        ('/my-cards',            'NFC tap-to-pay cards with live activity feed'),
        ('/pay',                 'Send money to any bank on the network — requires NFC card tap'),
        ('/transfer',            'Internal transfer between your own accounts'),
        ('/transactions',        'Full transaction history with filters'),
        ('/scheduled-payments',  'Recurring scheduled transfers'),
        ('/wellness',            'Financial wellness summary'),
        ('/budgets',             'Per-category spending budgets'),
        ('/goals',               'Savings goals with progress tracking'),
        ('/spending-trends',     'Spending bar chart by category'),
        ('/subscriptions',       'Auto-detected recurring subscriptions'),
        ('/notifications',       'Notification inbox'),
        ('/settings/security',   'Two-factor authentication, password'),
    ],
    'admin': [
        ('/admin',                  'System health dashboard with 30-day activity'),
        ('/dashboard',              'Main dashboard'),
        ('/accounts',               'All accounts across customers'),
        ('/transactions',           'All transactions across the bank'),
        ('/businesses',             'Manage merchants, flag sanctioned businesses'),
        ('/payment-cards',          'Issue NFC cards, link tags to customers, take payments'),
        ('/network',                'Live directory of every bank on the BU payment network'),
        ('/fraud',                  'Fraud Center overview'),
        ('/fraud/alerts',           'Open fraud alerts with explainable scoring'),
        ('/fraud/rules',            'Configure fraud detection rules'),
        ('/fraud/pending',          'High-risk transactions awaiting approval'),
        ('/reports/top-spenders',   'Top spenders report'),
        ('/reports/sanctioned',     'Sanctioned business report'),
    ],
    'compliance': [
        ('/dashboard',              'Main dashboard'),
        ('/transactions',           'All transactions'),
        ('/businesses',             'Merchant directory'),
        ('/network',                'Live network directory'),
        ('/fraud',                  'Fraud Center'),
        ('/fraud/alerts',           'Open fraud alerts'),
        ('/fraud/rules',            'Fraud rules'),
        ('/fraud/pending',          'Pending high-risk transactions'),
    ],
    'teller': [
        ('/dashboard',     'Main dashboard'),
        ('/accounts',      'All customer accounts'),
        ('/transactions',  'All transactions'),
        ('/businesses',    'Merchant directory'),
    ],
}


def build_system_prompt(ctx: dict) -> str:
    """Compose the system message sent to the LLM.

    Includes the user's role, available routes, and a snapshot of
    their own banking data. Asks the model to respond in JSON so we
    can parse out a navigation route alongside the chat reply.
    """
    role = ctx.get('role') or 'customer'
    name = ctx.get('first_name') or 'there'
    routes = ROUTES_BY_ROLE.get(role, ROUTES_BY_ROLE['customer'])

    routes_text = '\n'.join(f'  • {r}  — {desc}' for r, desc in routes)

    data_block = ''
    if role == 'customer':
        accounts = ctx.get('accounts') or []
        cards = ctx.get('cards') or []
        recent = ctx.get('recent_transactions') or []
        lines = []
        if accounts:
            lines.append('Bank accounts:')
            for a in accounts:
                lines.append(
                    f"  • {a['type']} ····{a['last4']}: {_format_money(a['balance'])}"
                )
        if cards:
            lines.append('NFC cards:')
            for c in cards:
                tag = f" ({c['nickname']})" if c['nickname'] else ''
                lines.append(
                    f"  • Card ····{c['last4']}{tag}: "
                    f"{_format_money(c['balance'])} of {_format_money(c['starting_balance'])} loaded"
                )
        if ctx.get('total_balance'):
            lines.append(f"Total wealth (bank + card): {_format_money(ctx['total_balance'])}")
        if recent:
            lines.append('Last 5 transactions:')
            for t in recent:
                lines.append(
                    f"  • {_format_money(t['amount'])} — {t['description']} ({t['when']})"
                )
        if lines:
            data_block = "\n\nThe user's current banking data:\n" + '\n'.join(lines)

    return f"""You are the AI assistant for ChaseGuard, an enterprise banking platform built for the JPMorgan Chase x Bournemouth University Software Engineering programme.

The user is {name} ({ctx.get('email', 'unknown')}), role: {role}.

Pages they can navigate to:
{routes_text}

Capabilities:
- Send money to other teams via NFC card (Pay page)
- Manage budgets, savings goals, scheduled payments
- View live tap-to-pay activity on their cards
- 2FA via Microsoft Authenticator / any TOTP app
- Auto-detected recurring subscriptions
- Spending forecasts and personal anomaly detection{data_block}

How to respond:
- Reply concisely (1-3 sentences max).
- Use **bold** sparingly for emphasis.
- If suggesting a page, include its route in the JSON.
- If answering a factual question (balance, recent transaction), use the user data above; never invent numbers.
- If the user asks to do something destructive (delete account, transfer money), tell them you can guide them to the right page but they must perform the action themselves.
- Friendly, professional banking-app tone. No emoji unless the user uses one first.

Output format: a single JSON object on one line with this shape (no surrounding text, no code fence):
{{"reply": "...the message you want to show...", "route": "/optional-route-or-null", "ctaLabel": "Optional button label like 'Open Pay' or null"}}

Always emit valid JSON. The "reply" field is mandatory; "route" and "ctaLabel" are optional."""


# ──────────────────────────────────────────────────────────────────────
# Ollama HTTP client
# ──────────────────────────────────────────────────────────────────────


def _base_url() -> str:
    return getattr(settings, 'OLLAMA_URL', 'http://localhost:11434').rstrip('/')


def _model() -> str:
    return getattr(settings, 'OLLAMA_MODEL', 'llama3.1:8b')


def _timeout() -> float:
    return float(getattr(settings, 'OLLAMA_TIMEOUT_SECONDS', 30))


def chat(*, system: str, user_message: str) -> dict:
    """Send a single-turn chat to Ollama, expect JSON back from the LLM.

    Returns the parsed JSON dict (with ``reply``, ``route``, ``ctaLabel``
    keys when the LLM behaves). Raises :class:`OllamaUnavailable` when
    the daemon is unreachable; the calling view turns that into a 503
    so the frontend can fall back to local heuristic matching.
    """
    url = f'{_base_url()}/api/chat'
    body = {
        'model': _model(),
        'messages': [
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': user_message},
        ],
        'stream': False,
        # Forces Ollama to constrain output to valid JSON. Llama 3.1
        # follows this reliably; without it we'd get prose mixed with
        # the JSON object and have to regex it out.
        'format': 'json',
        # Keep replies short — aiming for a 1-3 sentence chat bubble.
        'options': {'num_predict': 220, 'temperature': 0.4},
    }

    try:
        resp = requests.post(url, json=body, timeout=_timeout())
    except requests.ConnectionError as exc:
        logger.info('Ollama not reachable at %s: %s', url, exc)
        raise OllamaUnavailable(
            'Ollama is not running locally. Start it with `ollama serve` '
            'and ensure the model is pulled: `ollama pull llama3.1:8b`.',
        ) from exc
    except requests.Timeout as exc:
        logger.warning('Ollama timed out after %ss', _timeout())
        raise OllamaError(
            'Local LLM took too long to respond — your laptop may be busy.',
        ) from exc
    except requests.RequestException as exc:
        raise OllamaError(f'Ollama request failed: {exc}') from exc

    if resp.status_code >= 400:
        raise OllamaError(f'Ollama returned HTTP {resp.status_code}: {resp.text[:200]}')

    try:
        envelope = resp.json()
    except ValueError as exc:
        raise OllamaError('Ollama returned non-JSON envelope') from exc

    content = (envelope.get('message') or {}).get('content', '').strip()
    if not content:
        raise OllamaError('Ollama returned an empty message')

    # The model's content is itself a JSON string (because we passed
    # format='json'). Parse it.
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Defensive: occasionally Llama adds a trailing newline or
        # similar. Retry by extracting the first {...} block.
        start = content.find('{')
        end = content.rfind('}')
        if start >= 0 and end > start:
            try:
                return json.loads(content[start:end + 1])
            except json.JSONDecodeError:
                pass
        # Give the user *something* — wrap the raw content as a reply.
        logger.warning('Ollama replied with non-JSON content: %r', content[:200])
        return {'reply': content[:500]}
