"""
Views for authentication, registration, and user management.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import generics, status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import (
    extend_schema, extend_schema_view, OpenApiExample, OpenApiResponse,
)

from .email_tokens import consume_token, issue_token, validate_token
from .models import EmailToken
from .serializers import (
    CustomTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
    UserUpdateSerializer,
    AdminUserSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    EmailVerificationConfirmSerializer,
)
from .permissions import IsBankAdmin
from .throttles import LoginRateThrottle, RegisterRateThrottle

User = get_user_model()
logger = logging.getLogger(__name__)

# Threshold above which repeated failed logins trigger a security email.
FAILED_LOGIN_EMAIL_THRESHOLD = 3
FAILED_LOGIN_WINDOW_SECONDS = 15 * 60  # 15 minutes


def _set_refresh_cookie(response, refresh_token: str) -> None:
    """Attach the refresh token as an httpOnly Secure cookie.

    JavaScript on the page CANNOT read this cookie (httpOnly), so even
    if an XSS payload runs it can't exfiltrate the refresh token to
    the attacker's server. The browser still sends the cookie on
    requests to the auth endpoints automatically.
    """
    if not refresh_token:
        return
    response.set_cookie(
        key=getattr(settings, 'REFRESH_COOKIE_NAME', 'cg_refresh'),
        value=refresh_token,
        max_age=getattr(settings, 'REFRESH_COOKIE_MAX_AGE', 86400),
        httponly=True,
        secure=getattr(settings, 'REFRESH_COOKIE_SECURE', True),
        samesite=getattr(settings, 'REFRESH_COOKIE_SAMESITE', 'Lax'),
        path=getattr(settings, 'REFRESH_COOKIE_PATH', '/api/v1/auth/'),
    )


def _clear_refresh_cookie(response) -> None:
    """Delete the refresh cookie — used on logout."""
    response.delete_cookie(
        key=getattr(settings, 'REFRESH_COOKIE_NAME', 'cg_refresh'),
        path=getattr(settings, 'REFRESH_COOKIE_PATH', '/api/v1/auth/'),
        samesite=getattr(settings, 'REFRESH_COOKIE_SAMESITE', 'Lax'),
    )


def _refresh_from_cookie_or_body(request) -> str:
    """Pull the refresh token from the cookie first, then the body.

    Prefer the cookie because:
      * older clients still POST {refresh: "..."} for backward compat
      * once the new SPA is the only consumer the body field can be
        deprecated without breaking anything
    """
    cookie_name = getattr(settings, 'REFRESH_COOKIE_NAME', 'cg_refresh')
    return request.COOKIES.get(cookie_name) or request.data.get('refresh') or ''


# ──────────────────────────────────────────────
# Authentication Views
# ──────────────────────────────────────────────

@extend_schema(
    tags=['Auth'],
    summary='Log in with email + password (+ optional OTP)',
    description=(
        'Exchanges a valid email / password pair for a JWT **access** '
        '(30-minute lifetime) and **refresh** (24-hour) token. If the user '
        'has 2FA enabled, an additional `otp` field is required — either '
        'a 6-digit TOTP code or one of the user\'s backup codes. '
        'Rate-limited to 5 requests / minute per IP.'
    ),
    examples=[
        OpenApiExample(
            'Password only',
            value={'email': 'alice@example.com', 'password': 'Customer123!'},
            request_only=True,
        ),
        OpenApiExample(
            'With 2FA code',
            value={
                'email': 'alice@example.com',
                'password': 'Customer123!',
                'otp': '123456',
            },
            request_only=True,
        ),
        OpenApiExample(
            'Successful response',
            value={
                'access': 'eyJhbGciOi...',
                'refresh': 'eyJhbGciOi...',
                'user': {
                    'id': '0f4c3...', 'email': 'alice@example.com',
                    'role': 'customer', 'full_name': 'Alice Johnson',
                },
            },
            response_only=True,
        ),
    ],
)
class CustomTokenObtainPairView(TokenObtainPairView):
    """Login endpoint. Returns access and refresh tokens with role info.

    Adds two critical security behaviours on top of the base JWT flow:

    * On success, fires a SECURITY notification (which auto-dispatches an
      email to the account owner so a stolen-credentials login is visible
      to the real user).
    * On failure, increments a per-email counter. Once the counter crosses
      :data:`FAILED_LOGIN_EMAIL_THRESHOLD` within a sliding window, an email
      is sent to the registered address warning of a possible attack.
    """
    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        email = (request.data.get('email') or '').strip().lower()
        ip = _client_ip(request)

        try:
            response = super().post(request, *args, **kwargs)
        except Exception:
            # Only record a failure when the credentials were actually
            # wrong — throttling / rate-limiting exceptions shouldn't
            # trigger warning emails. The JWT serializer raises
            # AuthenticationFailed / ValidationError on bad credentials;
            # both inherit from APIException and propagate here.
            self._record_failed_login(email, ip)
            raise

        if response.status_code == 200 and email:
            self._record_successful_login(email, ip, request)
            # Move the refresh token into an httpOnly cookie so XSS
            # can't exfiltrate it. We also leave it in the response
            # body for backward compatibility with older clients
            # (they'll keep working; the new SPA ignores the body
            # field and relies on the cookie instead).
            refresh_token = (response.data or {}).get('refresh', '')
            if refresh_token:
                _set_refresh_cookie(response, refresh_token)
        return response

    @staticmethod
    def _record_failed_login(email, ip):
        if not email:
            return
        key = f'login_fail:{email}'
        try:
            count = cache.get(key, 0) + 1
            cache.set(key, count, timeout=FAILED_LOGIN_WINDOW_SECONDS)
        except Exception:
            count = 0

        if count != FAILED_LOGIN_EMAIL_THRESHOLD:
            return

        # Only notify the real account holder; silently drop if the email
        # doesn't map to a user so we don't leak account existence.
        try:
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                return
            from notifications.models import Notification, notify
            notify(
                user=user,
                notification_type=Notification.NotificationType.SECURITY,
                severity='warning',
                title='Multiple failed sign-in attempts',
                message=(
                    f'We blocked {count} sign-in attempts on your account '
                    f'in the last 15 minutes (most recent IP: {ip}). '
                    f'If this wasn\'t you, please change your password '
                    f'and enable 2FA immediately.'
                ),
                link='/settings/security',
                ip=ip,
            )
        except Exception:
            logger.exception('failed-login notification dispatch failed')

    @staticmethod
    def _record_successful_login(email, ip, request):
        try:
            # Reset the failed-login counter on a successful login.
            cache.delete(f'login_fail:{email}')
        except Exception:
            pass

        try:
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                return
            ua = (request.META.get('HTTP_USER_AGENT') or '')[:180]
            from notifications.models import Notification, notify
            notify(
                user=user,
                notification_type=Notification.NotificationType.SECURITY,
                severity='info',  # won't email unless it's a new device
                title='New sign-in to your account',
                message=(
                    f'Your account was accessed from IP {ip}. '
                    f'If this wasn\'t you, please change your password '
                    f'and review recent activity.'
                ),
                link='/settings/security',
                ip=ip,
                user_agent=ua,
            )
        except Exception:
            logger.exception('login-success notification dispatch failed')


def _client_ip(request):
    """Best-effort client IP extraction for notifications."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '') or 'unknown'


@extend_schema(
    tags=['Auth'],
    summary='Refresh an access token',
    description=(
        'Exchanges a still-valid refresh token for a new access token. '
        'Refresh tokens are rotated on every use and the previous one is '
        'blacklisted — keep the newly-returned refresh token.'
    ),
)
class CustomTokenRefreshView(TokenRefreshView):
    """Refresh an expired access token using a valid refresh token.

    Accepts the refresh token from EITHER the httpOnly cookie OR the
    request body (the SPA sends nothing in the body and lets the
    browser auto-attach the cookie; older clients still work).

    On success the rotated refresh token is written back into the
    cookie — the body still contains it for backward compatibility
    but the new client ignores that field.
    """

    def post(self, request, *args, **kwargs):
        # If the body lacks a refresh field but the cookie has one,
        # patch it in before delegating to the parent — that lets the
        # base serializer validate the cookie-supplied token without
        # us having to re-implement signature checking.
        cookie_name = getattr(settings, 'REFRESH_COOKIE_NAME', 'cg_refresh')
        cookie_token = request.COOKIES.get(cookie_name)
        if cookie_token and not request.data.get('refresh'):
            # request.data is immutable for some content types; copy first.
            try:
                request.data['refresh'] = cookie_token
            except Exception:
                # Fall through and let the parent surface the missing-token error.
                pass

        response = super().post(request, *args, **kwargs)

        if response.status_code == 200:
            new_refresh = (response.data or {}).get('refresh', '')
            if new_refresh:
                _set_refresh_cookie(response, new_refresh)
        return response


@extend_schema(
    tags=['Auth'],
    summary='Register a new customer',
    description=(
        'Creates a new customer-role user and returns a session-ready '
        'JWT pair. Passwords must be ≥10 chars with upper, lower, digit, '
        'and special — enforced by ComplexPasswordValidator. '
        'Rate-limited to 3 requests / minute per IP.'
    ),
    examples=[
        OpenApiExample(
            'Registration request',
            value={
                'email': 'newuser@example.com',
                'username': 'newuser',
                'first_name': 'New',
                'last_name': 'User',
                'password': 'SecurePass123!',
                'password_confirm': 'SecurePass123!',
            },
            request_only=True,
        ),
    ],
)
class RegisterView(generics.CreateAPIView):
    """Register a new customer account."""
    queryset = User.objects.all()
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer
    throttle_classes = [RegisterRateThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Generate tokens for immediate login
        refresh = RefreshToken.for_user(user)
        CustomTokenObtainPairSerializer.get_token(user)

        response = Response({
            'user': UserSerializer(user).data,
            'tokens': {
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            },
            'message': 'Registration successful.',
        }, status=status.HTTP_201_CREATED)
        # Mirror the login flow: set the refresh as an httpOnly cookie so
        # the SPA never has to touch the value from JS.
        _set_refresh_cookie(response, str(refresh))
        return response


@extend_schema(tags=['Auth'])
class LogoutView(APIView):
    """Blacklist the refresh token (from cookie or body) and clear the cookie.

    Order of operations matters: we clear the cookie even if blacklisting
    fails, so a malformed/expired token still ends the session client-side
    rather than leaving a stale cookie attached to every future request.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        refresh_token = _refresh_from_cookie_or_body(request)

        # Whatever happens below, build a base response we can attach the
        # cookie-clear to. We mutate it in both branches.
        if not refresh_token:
            response = Response(
                {'detail': 'Logged out.'},
                status=status.HTTP_200_OK,
            )
            _clear_refresh_cookie(response)
            return response

        try:
            RefreshToken(refresh_token).blacklist()
            response = Response(
                {'message': 'Logged out successfully.'},
                status=status.HTTP_200_OK,
            )
        except Exception:
            # The token was bad — but the user clearly wanted out. Clear
            # the cookie anyway so the SPA doesn't loop on a dead token.
            response = Response(
                {'detail': 'Logged out.'},
                status=status.HTTP_200_OK,
            )

        _clear_refresh_cookie(response)
        return response


# ──────────────────────────────────────────────
# User Profile Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Users'])
class UserProfileView(generics.RetrieveUpdateAPIView):
    """Get or update the current user's profile."""
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ('PUT', 'PATCH'):
            return UserUpdateSerializer
        return UserSerializer

    def get_object(self):
        return self.request.user


# ──────────────────────────────────────────────
# Admin User Management Views
# ──────────────────────────────────────────────

@extend_schema_view(
    get=extend_schema(tags=['Users'], description='List all users (Admin only)'),
)
class AdminUserListView(generics.ListAPIView):
    """List all users. Admin only."""
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]
    filterset_fields = ['role', 'is_active', 'is_verified']
    search_fields = ['email', 'first_name', 'last_name', 'username']
    ordering_fields = ['created_at', 'email', 'role']


@extend_schema(tags=['Users'])
class AdminUserDetailView(generics.RetrieveUpdateDestroyAPIView):
    """View, update, or permanently delete any user. Admin only.

    DELETE cascades to bank accounts, transactions, notifications,
    audit log entries owned by the user, etc. — be sure that's what
    the admin actually wants. The page UI offers a soft-disable
    (PATCH ``is_active=False``) option as the first-line action.

    Self-deletion is blocked. So is deleting the last remaining admin
    on the instance, otherwise a tired admin can lock everyone out.
    """
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]
    lookup_field = 'pk'

    def perform_destroy(self, instance):
        # Refuse to nuke the calling admin
        if instance.id == self.request.user.id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError(
                {'detail': 'You cannot delete your own account.'},
            )
        # Refuse to remove the last admin — keeps the instance usable
        if instance.role == 'admin':
            remaining = User.objects.filter(role='admin').exclude(pk=instance.pk).count()
            if remaining == 0:
                from rest_framework.exceptions import ValidationError
                raise ValidationError(
                    {'detail': 'Cannot delete the last remaining admin.'},
                )
        super().perform_destroy(instance)


# ──────────────────────────────────────────────
# Password Reset & Email Verification
# ──────────────────────────────────────────────

def _build_link(request, path: str, token: str) -> str:
    """Build the absolute URL the user clicks in their email.

    We point at the React frontend (origin pulled from the Origin /
    Referer header when available, else built from the API host). The
    SPA picks the token off the URL and POSTs it to the confirm endpoint.
    """
    from urllib.parse import urlencode
    origin = (
        request.headers.get('Origin')
        or getattr(settings, 'FRONTEND_BASE_URL', '')
        or f'{request.scheme}://{request.get_host()}'
    )
    return f'{origin.rstrip("/")}{path}?{urlencode({"token": token})}'


@extend_schema(
    tags=['Auth'],
    summary='Request a password reset email',
    description=(
        'Sends a one-hour password reset link to the supplied email '
        'address. Always returns 202 — the response body never reveals '
        'whether the email matched a real account, to prevent account '
        'enumeration. Throttled by the login rate limiter.'
    ),
    request=PasswordResetRequestSerializer,
    responses={202: OpenApiResponse(description='Reset link dispatched if account exists.')},
)
class PasswordResetRequestView(APIView):
    """Issue a one-hour, single-use reset token and email it."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data['email'].lower().strip()
        user = User.objects.filter(email__iexact=email).first()

        # Always return 202 — never tell the caller whether the email
        # exists, even via timing (the token issuance is short and the
        # email send is async / fire-and-forget).
        if user is not None:
            try:
                _, raw_token = issue_token(
                    user=user,
                    purpose=EmailToken.Purpose.PASSWORD_RESET,
                    requested_ip=_client_ip(request),
                )
                link = _build_link(request, '/reset-password', raw_token)
                from notifications.emails import send_security_email
                send_security_email(
                    user=user,
                    title='Reset your ChaseGuard password',
                    message=(
                        'We received a request to reset your password. '
                        'Click the button below to choose a new one. '
                        'This link expires in 1 hour. If you didn\'t '
                        'request this, you can safely ignore this email.'
                    ),
                    cta_url=link,
                )
            except Exception:  # pragma: no cover - defensive logging only
                logger.exception('Password reset dispatch failed for %s', email)

        return Response(
            {'detail': 'If that email is registered, a reset link is on its way.'},
            status=status.HTTP_202_ACCEPTED,
        )


@extend_schema(
    tags=['Auth'],
    summary='Confirm a password reset',
    description=(
        'Consumes the one-hour token from the reset email and updates '
        'the user\'s password. The token is single-use — a successful '
        'reset invalidates the token immediately. All existing refresh '
        'tokens are blacklisted so any stolen sessions are evicted.'
    ),
    request=PasswordResetConfirmSerializer,
)
class PasswordResetConfirmView(APIView):
    """Consume a reset token and set a new password."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        token = serializer.validated_data['token']
        new_password = serializer.validated_data['new_password']

        # Pre-check the token before consuming so a typoed password
        # doesn't burn the user's only chance to use the link. The
        # confirm step below is what marks it consumed.
        record = validate_token(
            raw=token,
            purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        if record is None:
            return Response(
                {'detail': 'This reset link is invalid or has expired. Please request a new one.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        consumed = consume_token(
            raw=token,
            purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        if consumed is None:
            # Race: someone else (or a parallel tab) burned the token.
            return Response(
                {'detail': 'This reset link is invalid or has expired. Please request a new one.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = consumed.user
        user.set_password(new_password)
        user.save(update_fields=['password'])

        # Evict every active session by blacklisting all outstanding
        # refresh tokens. If the user is here resetting because their
        # account was compromised, we don't want stolen sessions to
        # survive the reset.
        try:
            from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
            from rest_framework_simplejwt.tokens import RefreshToken
            outstanding = OutstandingToken.objects.filter(user=user)
            for ot in outstanding:
                try:
                    RefreshToken(ot.token).blacklist()
                except Exception:  # already blacklisted / expired
                    continue
        except Exception:  # pragma: no cover - blacklist app may not be installed
            logger.warning('Could not blacklist refresh tokens for %s', user.email)

        return Response(
            {'detail': 'Password reset successful. Please log in with your new password.'},
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=['Auth'],
    summary='Send the current user a verification email',
    description=(
        'Issues a 24-hour single-use email verification token and emails '
        'it to the authenticated user\'s registered address. No-op if '
        'the user is already verified.'
    ),
    request=None,
)
class EmailVerificationRequestView(APIView):
    """Issue a verification token for the logged-in user."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        if user.is_verified:
            return Response(
                {'detail': 'Email already verified.'},
                status=status.HTTP_200_OK,
            )

        try:
            _, raw_token = issue_token(
                user=user,
                purpose=EmailToken.Purpose.EMAIL_VERIFY,
                requested_ip=_client_ip(request),
            )
            link = _build_link(request, '/verify-email', raw_token)
            from notifications.emails import send_security_email
            send_security_email(
                user=user,
                title='Verify your ChaseGuard email',
                message=(
                    'Confirm your email address so we can keep your '
                    'account secure. This link expires in 24 hours.'
                ),
                cta_url=link,
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception('Verification dispatch failed for %s', user.email)
            return Response(
                {'detail': 'Could not send verification email. Please try again.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {'detail': 'Verification email sent.'},
            status=status.HTTP_202_ACCEPTED,
        )


@extend_schema(
    tags=['Auth'],
    summary='Confirm an email verification token',
    description=(
        'Consumes the token from the verification email and marks the '
        'account as verified. Idempotent — a second call with a '
        'consumed token returns 400.'
    ),
    request=EmailVerificationConfirmSerializer,
)
class EmailVerificationConfirmView(APIView):
    """Consume a verification token and flip is_verified=True."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        consumed = consume_token(
            raw=serializer.validated_data['token'],
            purpose=EmailToken.Purpose.EMAIL_VERIFY,
        )
        if consumed is None:
            return Response(
                {'detail': 'This verification link is invalid or has expired.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = consumed.user
        if not user.is_verified:
            user.is_verified = True
            user.save(update_fields=['is_verified'])

        return Response(
            {
                'detail': 'Email verified successfully.',
                'is_verified': True,
            },
            status=status.HTTP_200_OK,
        )
