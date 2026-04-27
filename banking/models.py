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


class ScheduledPayment(models.Model):
    """Recurring or one-time scheduled payment.

    Executed by a Celery beat task that runs daily to process due payments.
    """

    class Frequency(models.TextChoices):
        ONE_OFF = 'one_off', 'One-off'
        WEEKLY = 'weekly', 'Weekly'
        BIWEEKLY = 'biweekly', 'Every 2 Weeks'
        MONTHLY = 'monthly', 'Monthly'

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        PAUSED = 'paused', 'Paused'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='scheduled_payments',
    )
    sender_account = models.ForeignKey(
        BankAccount,
        on_delete=models.CASCADE,
        related_name='scheduled_outgoing',
    )
    receiver_account_number = models.CharField(max_length=8)
    receiver_sort_code = models.CharField(max_length=8)
    nickname = models.CharField(max_length=120, blank=True)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    currency = models.CharField(max_length=3, default='GBP')
    description = models.CharField(max_length=255, blank=True)
    frequency = models.CharField(
        max_length=12, choices=Frequency.choices, default=Frequency.MONTHLY,
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    next_run_date = models.DateField()
    last_run_date = models.DateField(null=True, blank=True)
    runs_completed = models.IntegerField(default=0)
    runs_failed = models.IntegerField(default=0)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['next_run_date', '-created_at']
        indexes = [
            models.Index(fields=['status', 'next_run_date']),
        ]

    def __str__(self):
        return f"{self.nickname or 'Payment'} £{self.amount} {self.frequency}"

    def compute_next_date(self, from_date):
        """Advance next_run_date based on frequency, starting from from_date."""
        from datetime import timedelta
        from dateutil.relativedelta import relativedelta
        if self.frequency == self.Frequency.WEEKLY:
            return from_date + timedelta(days=7)
        if self.frequency == self.Frequency.BIWEEKLY:
            return from_date + timedelta(days=14)
        if self.frequency == self.Frequency.MONTHLY:
            return from_date + relativedelta(months=1)
        return None  # one-off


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


class CsvExport(models.Model):
    """An asynchronously-generated transaction export.

    The synchronous `/transactions/export.csv` endpoint is fine for small
    ad-hoc downloads, but an admin asking for a year of activity across
    every customer can easily run into tens of thousands of rows — enough
    to tie up a request thread for many seconds and risk a proxy timeout.

    This model backs the async path: the API returns a job ID immediately,
    a Celery worker builds the file in the background, and the client polls
    for status. When status=completed the client downloads the file via a
    dedicated endpoint (permissions re-checked on download).

    Files are owned by the user who requested them — staff exports live on
    the requesting user, not on the customers whose data the file contains.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='csv_exports',
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING,
    )
    # Filter params captured at request time so the worker reproduces
    # exactly what the user asked for. Kept as JSON so new filters can
    # be added without a migration.
    filters = models.JSONField(default=dict, blank=True)
    row_count = models.IntegerField(null=True, blank=True)
    # uploaded_to='csv_exports/%Y/%m/' keeps the media directory tidy.
    # Paths include a UUID so leaked URLs can't be guessed.
    file = models.FileField(upload_to='csv_exports/%Y/%m/', null=True, blank=True)
    error_detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"CsvExport({self.id}, {self.status}, user={self.user_id})"

    def mark_running(self):
        from django.utils import timezone
        self.status = self.Status.RUNNING
        self.started_at = timezone.now()
        self.save(update_fields=['status', 'started_at'])

    def mark_completed(self, row_count):
        from django.utils import timezone
        self.status = self.Status.COMPLETED
        self.row_count = row_count
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'row_count', 'completed_at'])

    def mark_failed(self, error):
        from django.utils import timezone
        self.status = self.Status.FAILED
        # Cap the stored error so a pathological traceback doesn't blow
        # up the DB column — the full trace is still in logs with the
        # request-ID.
        self.error_detail = (str(error) or 'Unknown error')[:4000]
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'error_detail', 'completed_at'])
