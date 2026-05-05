"""
Serializers for authentication, registration, and user management.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

User = get_user_model()


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Adds role and full name to JWT token claims.

    Also enforces 2FA (TOTP) if the user has it enabled.
    The client must include an `otp` field with a valid 6-digit TOTP code
    or a single-use backup code.
    """

    otp = serializers.CharField(required=False, allow_blank=True, default='')

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['role'] = user.role
        token['full_name'] = user.get_full_name()
        token['email'] = user.email
        return token

    def validate(self, attrs):
        otp = attrs.pop('otp', '') if 'otp' in attrs else ''
        # Run the base validation first to confirm password
        data = super().validate(attrs)

        user = self.user
        if getattr(user, 'totp_enabled', False):
            import pyotp
            code = (otp or '').strip()
            if not code:
                raise serializers.ValidationError({
                    'otp': 'Two-factor authentication required.',
                    'otp_required': True,
                })
            valid = False
            if len(code) == 6 and code.isdigit():
                valid = pyotp.TOTP(user.totp_secret).verify(code, valid_window=1)
            if not valid:
                # Try backup code (consumed on use)
                codes = list(user.backup_codes or [])
                if code.upper() in codes:
                    codes.remove(code.upper())
                    user.backup_codes = codes
                    user.save(update_fields=['backup_codes'])
                    valid = True
            if not valid:
                raise serializers.ValidationError({
                    'otp': 'Invalid two-factor code.',
                })

        # Bump `last_login` only after every check (password + OTP)
        # has passed. SimpleJWT's built-in UPDATE_LAST_LOGIN setting
        # would fire too early — between the password check and the
        # OTP check — and bump the timestamp on failed-OTP attempts,
        # so we do it manually here. This drives the "Last login"
        # column on the admin Manage Users page.
        update_last_login(None, user)
        return data


class RegisterSerializer(serializers.ModelSerializer):
    """Registration serializer with password confirmation."""

    password = serializers.CharField(
        write_only=True, required=True, validators=[validate_password]
    )
    password_confirm = serializers.CharField(write_only=True, required=True)

    class Meta:
        model = User
        fields = [
            'email', 'username', 'first_name', 'last_name',
            'password', 'password_confirm', 'phone_number',
            'date_of_birth',
        ]
        extra_kwargs = {
            'first_name': {'required': True},
            'last_name': {'required': True},
        }

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError(
                {'password_confirm': 'Passwords do not match.'}
            )
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        user = User(**validated_data)
        user.role = User.Role.CUSTOMER  # All registrations create customers
        user.set_password(password)
        user.save()
        return user


class UserSerializer(serializers.ModelSerializer):
    """Read-only user serializer for profiles."""

    full_name = serializers.CharField(source='get_full_name', read_only=True)
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'full_name', 'role', 'role_display', 'phone_number',
            'date_of_birth', 'address_line_1', 'address_line_2',
            'city', 'postcode', 'is_verified', 'created_at',
        ]
        read_only_fields = ['id', 'email', 'role', 'is_verified', 'created_at']


class UserUpdateSerializer(serializers.ModelSerializer):
    """Allows users to update their own profile."""

    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'phone_number',
            'date_of_birth', 'address_line_1', 'address_line_2',
            'city', 'postcode',
        ]


class AdminUserSerializer(serializers.ModelSerializer):
    """Admin serializer - can update roles and verification status.

    Returns enough detail to power the admin "Manage Account" page
    without making the frontend fan out to four separate endpoints to
    fill the user-detail card.
    """
    full_name = serializers.CharField(source='get_full_name', read_only=True)
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    last_login = serializers.DateTimeField(read_only=True)
    totp_enabled = serializers.BooleanField(read_only=True)
    backup_codes_remaining = serializers.SerializerMethodField()
    bank_accounts_count = serializers.SerializerMethodField()
    total_balance = serializers.SerializerMethodField()
    active_sessions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name', 'full_name',
            'role', 'role_display', 'phone_number', 'date_of_birth',
            'address_line_1', 'address_line_2', 'city', 'postcode',
            'is_verified', 'is_active',
            'totp_enabled', 'backup_codes_remaining',
            'last_login', 'created_at', 'updated_at',
            'bank_accounts_count', 'total_balance', 'active_sessions',
        ]
        read_only_fields = [
            'id', 'email', 'created_at', 'updated_at', 'last_login',
            'totp_enabled', 'backup_codes_remaining',
            'bank_accounts_count', 'total_balance', 'active_sessions',
            'full_name', 'role_display',
        ]

    def get_backup_codes_remaining(self, obj):
        return len(obj.backup_codes or [])

    def get_bank_accounts_count(self, obj):
        # Lazy import — banking imports accounts, so a top-level import
        # would create a circular dependency at app startup.
        from banking.models import BankAccount
        return BankAccount.objects.filter(owner=obj).count()

    def get_total_balance(self, obj):
        from banking.models import BankAccount
        from django.db.models import Sum
        agg = BankAccount.objects.filter(owner=obj).aggregate(t=Sum('balance'))
        return str(agg['t'] or '0.00')

    def get_active_sessions(self, obj):
        # Outstanding tokens minus blacklisted = live refresh tokens.
        try:
            from rest_framework_simplejwt.token_blacklist.models import (
                OutstandingToken, BlacklistedToken,
            )
            outstanding = OutstandingToken.objects.filter(user=obj)
            blacklisted_ids = set(
                BlacklistedToken.objects.filter(
                    token__in=outstanding,
                ).values_list('token_id', flat=True)
            )
            return outstanding.exclude(id__in=blacklisted_ids).count()
        except Exception:  # noqa: BLE001
            return None


# ──────────────────────────────────────────────
# Password reset & email verification
# ──────────────────────────────────────────────

class PasswordResetRequestSerializer(serializers.Serializer):
    """Body of POST /auth/password/reset/request/.

    We do NOT validate that the email maps to a real user — leaking
    account existence is a known information disclosure issue. The view
    handles the lookup and always responds 202 regardless.
    """
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Body of POST /auth/password/reset/confirm/.

    Reuses Django's password validators (length, complexity, common-password
    blacklist) so the new password meets the same bar as the original one.
    """
    token = serializers.CharField(write_only=True, max_length=128)
    new_password = serializers.CharField(
        write_only=True, validators=[validate_password],
    )
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError(
                {'new_password_confirm': 'Passwords do not match.'},
            )
        return attrs


class EmailVerificationConfirmSerializer(serializers.Serializer):
    """Body of POST /auth/email/verify/confirm/."""
    token = serializers.CharField(write_only=True, max_length=128)
