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
                if fraud_rule.is_blocking:
                    result.should_block = True

        elif fraud_rule.rule_type == FraudRule.RuleType.ML:
            # Run ML model
            ml_score = ml_model.predict(context)
            result.ml_score = ml_score

            if ml_score > 0:
                result.triggered_rules.append((fraud_rule, ml_score))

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
