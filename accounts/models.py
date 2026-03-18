"""
Custom User model with role-based access control.
Four roles: Customer, Teller, Compliance Officer, Admin.
"""
import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom User with role field for RBAC."""

    class Role(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        TELLER = 'teller', 'Teller'
        COMPLIANCE = 'compliance', 'Compliance Officer'
        ADMIN = 'admin', 'Admin'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
    )
    phone_number = models.CharField(max_length=20, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address_line_1 = models.CharField(max_length=255, blank=True)
    address_line_2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    postcode = models.CharField(max_length=10, blank=True)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Use email for login
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return f"{self.get_full_name()} ({self.get_role_display()})"

    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER

    @property
    def is_teller(self):
        return self.role == self.Role.TELLER

    @property
    def is_compliance_officer(self):
        return self.role == self.Role.COMPLIANCE

    @property
    def is_bank_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_staff_role(self):
        """Returns True if user has any internal bank role."""
        return self.role in (self.Role.TELLER, self.Role.COMPLIANCE, self.Role.ADMIN)
