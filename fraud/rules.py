"""
Built-in fraud detection rules.
Each rule evaluates a transaction context and returns (triggered, points).
"""
from abc import ABC, abstractmethod
from django.utils import timezone
from datetime import timedelta


RULE_REGISTRY: dict[str, type['BaseRule']] = {}


def register_rule(name: str):
    """Decorator to register a rule class in the global registry."""
    def decorator(cls):
        RULE_REGISTRY[name] = cls
        return cls
    return decorator


class BaseRule(ABC):
    """Abstract base class for fraud detection rules."""

    def __init__(self, parameters: dict, risk_points: int):
        self.parameters = parameters
        self.risk_points = risk_points

    @abstractmethod
    def evaluate(self, context: dict) -> tuple[bool, int]:
        """
        Evaluate the rule against a transaction context.
        Returns (triggered: bool, points: int).
        """
        raise NotImplementedError


@register_rule('high_amount')
class HighAmountRule(BaseRule):
    """Triggers when transfer amount exceeds a configurable threshold."""

    def evaluate(self, context: dict) -> tuple[bool, int]:
        threshold = self.parameters.get('threshold', 5000)
        if float(context['amount']) > threshold:
            return True, self.risk_points
        return False, 0


@register_rule('new_beneficiary')
class NewBeneficiaryRule(BaseRule):
    """Triggers on the first-ever transfer from sender to this receiver."""

    def evaluate(self, context: dict) -> tuple[bool, int]:
        from banking.models import Transaction

        sender = context['sender_account']
        receiver = context['receiver_account']

        has_previous = Transaction.objects.filter(
            sender_account=sender,
            receiver_account=receiver,
            status='completed',
        ).exists()

        if not has_previous:
            return True, self.risk_points
        return False, 0


@register_rule('velocity_check')
class VelocityRule(BaseRule):
    """Triggers when sender exceeds max transfers within a time window."""

    def evaluate(self, context: dict) -> tuple[bool, int]:
        from banking.models import Transaction

        window_hours = self.parameters.get('window_hours', 24)
        max_count = self.parameters.get('max_count', 5)
        sender = context['sender_account']

        cutoff = timezone.now() - timedelta(hours=window_hours)
        recent_count = Transaction.objects.filter(
            sender_account=sender,
            transaction_type='transfer',
            created_at__gte=cutoff,
        ).exclude(status='failed').count()

        if recent_count >= max_count:
            return True, self.risk_points
        return False, 0


@register_rule('odd_hour')
class OddHourRule(BaseRule):
    """Triggers for transactions initiated during unusual hours."""

    def evaluate(self, context: dict) -> tuple[bool, int]:
        start_hour = self.parameters.get('start_hour', 1)
        end_hour = self.parameters.get('end_hour', 5)
        hour = context.get('hour_of_day', timezone.localtime().hour)

        if start_hour <= hour < end_hour:
            return True, self.risk_points
        return False, 0


@register_rule('round_amount')
class RoundAmountRule(BaseRule):
    """Triggers for suspiciously round amounts above a threshold (structuring pattern)."""

    def evaluate(self, context: dict) -> tuple[bool, int]:
        min_amount = self.parameters.get('min_amount', 1000)
        amount = float(context['amount'])

        if amount >= min_amount and amount % 1000 == 0:
            return True, self.risk_points
        return False, 0
