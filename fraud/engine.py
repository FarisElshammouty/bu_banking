"""
Fraud scoring engine — orchestrates rule-based and ML-based scoring.
Called synchronously during transfer processing.
"""
import logging
from dataclasses import dataclass, field
from django.conf import settings
from django.utils import timezone

from .models import FraudRule
from .rules import RULE_REGISTRY
from . import ml_model

logger = logging.getLogger(__name__)


@dataclass
class FraudResult:
    """Result of fraud scoring for a transaction."""
    risk_score: int = 0             # 0-100 combined score
    is_flagged: bool = False        # risk_score >= threshold
    should_block: bool = False      # a blocking rule triggered
    triggered_rules: list = field(default_factory=list)  # [(FraudRule, points), ...]
    ml_score: int = 0               # 0-50 from ML model
    # Per-factor explanation: list of dicts ready to surface in the UI.
    # Each entry: {factor, contribution, detail}. Built up as the
    # engine runs each rule + the ML model.
    explanation: list = field(default_factory=list)


def score_transaction(context: dict) -> FraudResult:
    """
    Score a transaction by running all active fraud rules and the ML model.

    Args:
        context: dict with keys: amount, sender_account, receiver_account,
                 user, hour_of_day, description

    Returns:
        FraudResult with combined score and triggered rules.
    """
    result = FraudResult()
    rule_points_total = 0

    # Ensure hour_of_day is set
    if 'hour_of_day' not in context:
        context['hour_of_day'] = timezone.localtime().hour

    # Fetch all active rules, ordered by priority
    active_rules = FraudRule.objects.filter(is_active=True).order_by('priority')

    for fraud_rule in active_rules:
        if fraud_rule.rule_type == FraudRule.RuleType.BUILTIN:
            rule_cls = RULE_REGISTRY.get(fraud_rule.name)
            if rule_cls is None:
                logger.warning('No rule class registered for "%s"', fraud_rule.name)
                continue

            rule_instance = rule_cls(
                parameters=fraud_rule.parameters,
                risk_points=fraud_rule.risk_points,
            )
            try:
                triggered, points = rule_instance.evaluate(context)
            except Exception as e:
                logger.error('Rule "%s" failed: %s', fraud_rule.name, e)
                continue

            if triggered:
                rule_points_total += points
                result.triggered_rules.append((fraud_rule, points))
                # Plain-English explanation built per rule. Compliance
                # team gets to see WHY each contribution exists.
                result.explanation.append({
                    'factor': fraud_rule.name,
                    'contribution': points,
                    'detail': _explain_rule(fraud_rule.name, context),
                })
                if fraud_rule.is_blocking:
                    result.should_block = True

        elif fraud_rule.rule_type == FraudRule.RuleType.ML:
            # Run ML model
            ml_score = ml_model.predict(context)
            result.ml_score = ml_score

            if ml_score > 0:
                result.triggered_rules.append((fraud_rule, ml_score))
                # ML explanation: describe each feature relative to the
                # population baseline. The IsolationForest itself is
                # opaque, but the input features ARE inspectable, so
                # we surface those rather than hand-wave "model said so".
                result.explanation.append({
                    'factor': 'ML anomaly score',
                    'contribution': ml_score,
                    'detail': _explain_ml(context),
                })

            # Check if ML model should block
            blocking_threshold = fraud_rule.parameters.get('blocking_threshold', 40)
            if fraud_rule.is_blocking and ml_score >= blocking_threshold:
                result.should_block = True

    # Combine scores: rule points + ML score, capped at 100
    result.risk_score = min(rule_points_total + result.ml_score, 100)

    # Flag if above threshold
    flag_threshold = getattr(settings, 'FRAUD_FLAG_THRESHOLD', 50)
    result.is_flagged = result.risk_score >= flag_threshold

    logger.info(
        'Fraud score: %d (rules=%d, ml=%d, flagged=%s, block=%s)',
        result.risk_score, rule_points_total, result.ml_score,
        result.is_flagged, result.should_block,
    )

    return result


# ──────────────────────────────────────────────────────────────────────
# Explanation generators
# ──────────────────────────────────────────────────────────────────────


def _explain_rule(rule_name: str, context: dict) -> str:
    """Plain-English description of why a named rule contributed."""
    amount = context.get('amount')
    hour = context.get('hour_of_day')
    name = (rule_name or '').lower()
    if 'amount' in name:
        return f'Transaction amount £{amount} crossed the high-amount threshold.'
    if 'beneficiary' in name or 'new' in name:
        return 'First-time recipient — no prior payment history with this beneficiary.'
    if 'velocity' in name:
        return 'Multiple transfers in a short window — unusually high recent activity.'
    if 'hour' in name or 'odd' in name:
        return f'Transaction at {hour:02d}:00 — outside typical business hours.'
    if 'round' in name:
        return f'Round-number amount £{amount} — common in test/fraud patterns.'
    if 'balance' in name:
        return 'Transaction would drain the sender account close to zero.'
    return f'Rule "{rule_name}" matched the transaction context.'


def _explain_ml(context: dict) -> str:
    """Describe the input features relative to typical values.

    The IsolationForest is opaque, but its inputs aren't. Calling out
    the unusual features gives compliance a defensible answer to "why
    did the model flag this?" without breaking the model open.
    """
    parts = []
    amount = float(context.get('amount') or 0)
    hour = context.get('hour_of_day', 12)
    if amount > 1000:
        parts.append(f'amount £{amount:.2f} is large')
    if hour < 6 or hour >= 22:
        parts.append(f'hour {hour:02d}:00 is off-hours')
    sender = context.get('sender_account')
    receiver = context.get('receiver_account')
    if sender and receiver:
        from banking.models import Transaction
        prior = Transaction.objects.filter(
            sender_account=sender, receiver_account=receiver,
            status='completed',
        ).exists()
        if not prior:
            parts.append('first-time recipient')
    if not parts:
        return 'Model identified statistical anomalies in the feature vector.'
    return 'Anomalous features: ' + ', '.join(parts) + '.'
