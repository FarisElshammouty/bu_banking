"""
Serializers for authentication, registration, and user management.
"""
from django.contrib.auth import get_user_model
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
    """Admin serializer - can update roles and verification status."""

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'role', 'phone_number', 'date_of_birth', 'is_verified',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'email', 'created_at', 'updated_at']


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
