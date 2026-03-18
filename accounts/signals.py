"""
Auto-create default bank accounts when a customer user is created.
"""
from decimal import Decimal
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_default_accounts(sender, instance, created, **kwargs):
    """Create Current (£1000) and Savings (£0) accounts for new customers."""
    if not created:
        return
    if instance.role != 'customer':
        return

    from banking.models import BankAccount

    BankAccount.objects.create(
        owner=instance,
        account_type=BankAccount.AccountType.CURRENT,
        balance=Decimal('1000.00'),
    )
    BankAccount.objects.create(
        owner=instance,
        account_type=BankAccount.AccountType.SAVINGS,
        balance=Decimal('0.00'),
    )
