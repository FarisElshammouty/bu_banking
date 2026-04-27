"""
Two-factor authentication (TOTP) views.

Endpoints:
- POST /auth/2fa/enroll/   Generate a new TOTP secret + QR code (requires auth).
- POST /auth/2fa/verify/   Verify a 6-digit OTP and enable 2FA.
- POST /auth/2fa/disable/  Disable 2FA (requires current password + OTP).
- GET  /auth/2fa/status/   Check if 2FA is enabled for the current user.
"""
import base64
import io
import secrets
import pyotp
import qrcode
from django.utils import timezone
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiExample


ISSUER_NAME = 'ChaseGuard'
BACKUP_CODE_COUNT = 10


def _generate_backup_codes():
    """Generate a batch of one-time use backup codes."""
    return [secrets.token_hex(4).upper() for _ in range(BACKUP_CODE_COUNT)]


def _build_qr_data_uri(provisioning_uri: str) -> str:
    """Convert the TOTP provisioning URI into a base64 PNG data URI."""
    img = qrcode.make(provisioning_uri)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    encoded = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/png;base64,{encoded}'


@extend_schema(
    tags=['Auth'],
    summary='Start 2FA enrolment',
    description=(
        'Generates a new TOTP secret for the current user and returns a '
        'Base64-encoded PNG QR code to scan with an authenticator app '
        '(Google Authenticator, Authy, 1Password, etc.). **2FA is not yet '
        'active** — the user must confirm possession of the secret by '
        'posting a valid 6-digit code to `/auth/2fa/verify/` within a '
        'reasonable window. Re-calling this endpoint rotates the secret.'
    ),
    examples=[
        OpenApiExample(
            'Response',
            value={
                'secret': 'JBSWY3DPEHPK3PXP',
                'provisioning_uri': 'otpauth://totp/ChaseGuard:alice@example.com?...',
                'qr_code': 'data:image/png;base64,iVBORw0KGgoA...',
                'message': 'Scan the QR code...',
            },
            response_only=True,
        ),
    ],
)
class Enroll2FAView(APIView):
    """Generate a TOTP secret and QR code for the current user.

    Does NOT enable 2FA — the user must verify a code first via /verify/.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        secret = pyotp.random_base32()
        # Stage the secret (not yet confirmed)
        user.totp_secret = secret
        user.totp_enabled = False
        user.save(update_fields=['totp_secret', 'totp_enabled'])

        totp = pyotp.TOTP(secret)
        provisioning_uri = totp.provisioning_uri(
            name=user.email,
            issuer_name=ISSUER_NAME,
        )
        return Response({
            'secret': secret,
            'provisioning_uri': provisioning_uri,
            'qr_code': _build_qr_data_uri(provisioning_uri),
            'message': 'Scan the QR code with an authenticator app, then submit a code to /2fa/verify/.',
        })


@extend_schema(
    tags=['Auth'],
    summary='Confirm 2FA enrolment & receive backup codes',
    description=(
        'Verifies a 6-digit TOTP code against the staged secret from '
        '`/auth/2fa/enroll/`. On success, 2FA becomes **active** and the '
        'response contains 10 single-use backup codes. These codes are '
        'shown ONLY ONCE — store them securely. Each backup code is '
        'consumed atomically the first time it is used for login or '
        'disable.'
    ),
    examples=[
        OpenApiExample('Request', value={'code': '123456'}, request_only=True),
        OpenApiExample(
            'Response',
            value={
                'message': '2FA enabled successfully.',
                'backup_codes': [
                    'A1B2C3D4', 'E5F6G7H8', '...'
                ],
                'warning': 'Save these codes somewhere safe. They are shown only once.',
            },
            response_only=True,
        ),
    ],
)
class Verify2FAView(APIView):
    """Verify a 6-digit TOTP and enable 2FA on the account.

    On success, returns a list of one-time backup codes.
    Backup codes are shown once — the user must save them.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        code = str(request.data.get('code', '')).strip()
        user = request.user

        if not user.totp_secret:
            return Response(
                {'detail': 'No pending 2FA enrollment. Call /2fa/enroll/ first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not code or len(code) != 6 or not code.isdigit():
            return Response(
                {'detail': 'Provide a 6-digit code.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        totp = pyotp.TOTP(user.totp_secret)
        # Allow a 1-step window (±30s) to tolerate clock drift
        if not totp.verify(code, valid_window=1):
            return Response(
                {'detail': 'Invalid code. Try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Issue backup codes
        backup_codes = _generate_backup_codes()
        user.totp_enabled = True
        user.totp_confirmed_at = timezone.now()
        user.backup_codes = backup_codes
        user.save(update_fields=['totp_enabled', 'totp_confirmed_at', 'backup_codes'])

        # Fire a notification
        try:
            from notifications.models import Notification, notify
            notify(
                user=user,
                notification_type=Notification.NotificationType.SECURITY,
                severity='success',
                title='Two-Factor Authentication Enabled',
                message='Your account is now protected by 2FA. Keep your backup codes safe.',
                link='/settings/security',
            )
        except Exception:
            pass

        return Response({
            'message': '2FA enabled successfully.',
            'backup_codes': backup_codes,
            'warning': 'Save these codes somewhere safe. They are shown only once.',
        })


@extend_schema(
    tags=['Auth'],
    summary='Disable 2FA',
    description=(
        'Permanently disables 2FA for the current user. Requires both the '
        'account password AND either a current TOTP code or an unused '
        'backup code. A SECURITY notification is auto-generated on '
        'success so the event lands in the audit log and user feed.'
    ),
)
class Disable2FAView(APIView):
    """Disable 2FA. Requires the current password and a valid TOTP code."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        password = request.data.get('password', '')
        code = str(request.data.get('code', '')).strip()

        if not user.totp_enabled:
            return Response(
                {'detail': '2FA is not enabled.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not user.check_password(password):
            return Response(
                {'detail': 'Invalid password.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        totp = pyotp.TOTP(user.totp_secret)
        if not totp.verify(code, valid_window=1):
            # Allow a backup code as fallback
            if code.upper() not in (user.backup_codes or []):
                return Response(
                    {'detail': 'Invalid 2FA code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        user.totp_enabled = False
        user.totp_secret = ''
        user.backup_codes = []
        user.totp_confirmed_at = None
        user.save(update_fields=[
            'totp_enabled', 'totp_secret', 'backup_codes', 'totp_confirmed_at',
        ])

        try:
            from notifications.models import Notification, notify
            notify(
                user=user,
                notification_type=Notification.NotificationType.SECURITY,
                severity='warning',
                title='Two-Factor Authentication Disabled',
                message='2FA has been turned off. We recommend re-enabling it to keep your account secure.',
                link='/settings/security',
            )
        except Exception:
            pass

        return Response({'message': '2FA disabled.'})


@extend_schema(tags=['Auth'])
class Status2FAView(APIView):
    """Check if 2FA is enabled for the current user."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({
            'totp_enabled': user.totp_enabled,
            'confirmed_at': user.totp_confirmed_at,
            'backup_codes_remaining': len(user.backup_codes or []),
        })
