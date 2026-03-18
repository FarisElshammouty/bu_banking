"""
Core banking models: Bank Accounts, Transactions, and Beneficiaries.
"""
import uuid
import random
import string
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator


def generate_account_number():
    """Generate a unique 8-digit account number."""
    return ''.join(random.choices(string.digits, k=8))


def generate_sort_code():
    """Generate a sort code in XX-XX-XX format."""
    return f"{random.randint(10,99)}-{random.randint(10,99)}-{random.randint(10,99)}"


class BankAccount(models.Model):
    """Represents a bank account owned by a customer."""

    class AccountType(models.TextChoices):
        CURRENT = 'current', 'Current Account'
        SAVINGS = 'savings', 'Savings Account'

    class AccountStatus(models.TextChoices):
        ACTIVE = 'active', 'Active'
        FROZEN = 'frozen', 'Frozen'
        CLOSED = 'closed', 'Closed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bank_accounts',
    )
    account_number = models.CharField(
        max_length=8, unique=True, default=generate_account_number
    )
    sort_code = models.CharField(max_length=8, default=generate_sort_code)
    account_type = models.CharField(
        max_length=10,
        choices=AccountType.choices,
        default=AccountType.CURRENT,
    )
    balance = models.DecimalField(
        max_digits=12, decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    currency = models.CharField(max_length=3, default='GBP')
    round_up_enabled = models.BooleanField(default=False)
    round_up_pot = models.DecimalField(
        max_digits=12, decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    status = models.CharField(
        max_length=10,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.account_type.title()} ****{self.account_number[-4:]} ({self.owner.get_full_name()})"

    @property
    def is_active(self):
        return self.status == self.AccountStatus.ACTIVE


class Transaction(models.Model):
    """Represents a financial transaction between accounts."""

    class TransactionType(models.TextChoices):
        TRANSFER = 'transfer', 'Transfer'
        DEPOSIT = 'deposit', 'Deposit'
        WITHDRAWAL = 'withdrawal', 'Withdrawal'
        PAYMENT = 'payment', 'Payment'
        ROUNDUP_RECLAIM = 'roundup_reclaim', 'Round-Up Reclaim'

    class TransactionStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        FLAGGED = 'flagged', 'Flagged for Review'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=20, unique=True, editable=False)
    sender_account = models.ForeignKey(
        BankAccount,
        on_delete=models.PROTECT,
        related_name='sent_transactions',
        null=True, blank=True,  # Null for deposits
    )
    receiver_account = models.ForeignKey(
        BankAccount,
        on_delete=models.PROTECT,
        related_name='received_transactions',
        null=True, blank=True,  # Null for withdrawals
    )
    business = models.ForeignKey(
        'Business',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='transactions',
        help_text='Business receiving payment (for payment transactions)',
    )
    transaction_type = models.CharField(
        max_length=20, choices=TransactionType.choices
    )
    amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    currency = models.CharField(max_length=3, default='GBP')
    status = models.CharField(
        max_length=12,
        choices=TransactionStatus.choices,
        default=TransactionStatus.PENDING,
    )
    description = models.CharField(max_length=255, blank=True)
    # Fraud detection
    risk_score = models.IntegerField(default=0, help_text='0-100 risk score')
    is_flagged = models.BooleanField(default=False)
    # Metadata
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='initiated_transactions',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['is_flagged']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f"{self.reference} - {self.transaction_type} £{self.amount}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"TXN-{uuid.uuid4().hex[:12].upper()}"
        super().save(*args, **kwargs)


class Beneficiary(models.Model):
    """A saved transfer recipient for a user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='beneficiaries',
    )
    name = models.CharField(max_length=255)
    account_number = models.CharField(max_length=8)
    sort_code = models.CharField(max_length=8)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Beneficiaries'
        unique_together = ['user', 'account_number', 'sort_code']

    def __str__(self):
        return f"{self.name} (****{self.account_number[-4:]})"


class Business(models.Model):
    """Represents a business that can receive payments."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=100)
    sanctioned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Businesses'

    def __str__(self):
        prefix = '[SANCTIONED] ' if self.sanctioned else ''
        return f"{prefix}{self.name} ({self.category})"
