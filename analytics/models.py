"""
Analytics models - Phase 3: Financial Wellness.
Includes SpendingCategory for auto-categorisation, Budget for monthly tracking,
and SavingsGoal for goal-based saving.
"""
import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator


class SpendingCategory(models.Model):
    """A category used to classify transactions (e.g. Groceries, Transport).

    Keywords are matched against transaction description and business name
    to auto-categorise spending.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    keywords = models.TextField(
        blank=True,
        help_text='Comma-separated keywords for auto-categorisation '
                  '(e.g. "tesco,sainsburys,aldi,lidl" for Groceries)',
    )
    icon = models.CharField(
        max_length=50,
        blank=True,
        help_text='Lucide icon name (e.g. "shopping-cart", "car", "home")',
    )
    color = models.CharField(
        max_length=7,
        default='#2E86C1',
        help_text='Hex colour for UI display (e.g. "#2E86C1")',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Spending Categories'

    def __str__(self):
        return self.name

    def keyword_list(self):
        """Return list of lowercase keywords, stripped."""
        if not self.keywords:
            return []
        return [kw.strip().lower() for kw in self.keywords.split(',') if kw.strip()]

    def matches(self, text):
        """Return True if any keyword appears in the text (case-insensitive)."""
        if not text:
            return False
        text_lower = text.lower()
        return any(kw in text_lower for kw in self.keyword_list())


class Budget(models.Model):
    """A monthly spending budget for a user in a specific category."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='budgets',
    )
    category = models.ForeignKey(
        SpendingCategory,
        on_delete=models.CASCADE,
        related_name='budgets',
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly budget limit in GBP',
    )
    month = models.DateField(
        help_text='First day of the month this budget applies to',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-month', 'category__name']
        unique_together = ['user', 'category', 'month']
        indexes = [
            models.Index(fields=['user', '-month']),
        ]

    def __str__(self):
        return f"{self.user.email} - {self.category.name} £{self.amount} ({self.month:%b %Y})"


class SavingsGoal(models.Model):
    """A user's savings target with optional deadline and linked account."""

    class GoalStatus(models.TextChoices):
        ACTIVE = 'active', 'Active'
        COMPLETED = 'completed', 'Completed'
        ABANDONED = 'abandoned', 'Abandoned'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='savings_goals',
    )
    name = models.CharField(max_length=100)
    target_amount = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    current_amount = models.DecimalField(
        max_digits=10, decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    target_date = models.DateField(null=True, blank=True)
    linked_account = models.ForeignKey(
        'banking.BankAccount',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='savings_goals',
        help_text='Optional savings account linked to this goal',
    )
    icon = models.CharField(
        max_length=50,
        blank=True,
        help_text='Lucide icon name (e.g. "home", "plane", "graduation-cap")',
    )
    status = models.CharField(
        max_length=10,
        choices=GoalStatus.choices,
        default=GoalStatus.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.email} - {self.name} (£{self.current_amount}/£{self.target_amount})"

    @property
    def progress_percent(self):
        """Return progress as a float 0-100."""
        if self.target_amount <= 0:
            return 0.0
        return min(100.0, float(self.current_amount / self.target_amount * 100))

    @property
    def is_complete(self):
        return self.current_amount >= self.target_amount
