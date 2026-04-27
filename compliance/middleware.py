"""
Middleware to automatically log all API requests to the AuditLog.
"""
import logging
from .models import AuditLog

logger = logging.getLogger(__name__)

# Map HTTP methods to action types
METHOD_ACTION_MAP = {
    'GET': AuditLog.ActionType.READ,
    'POST': AuditLog.ActionType.CREATE,
    'PUT': AuditLog.ActionType.UPDATE,
    'PATCH': AuditLog.ActionType.UPDATE,
    'DELETE': AuditLog.ActionType.DELETE,
}

# Paths to skip logging (high-frequency/non-sensitive)
SKIP_PATHS = {
    '/api/schema/',
    '/api/swagger/',
    '/api/redoc/',
    '/admin/jsi18n/',
    '/static/',
    '/favicon.ico',
}


class AuditLogMiddleware:
    """Logs all API requests to the audit trail."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Only log API requests
        path = request.path
        if not path.startswith('/api/') or any(path.startswith(skip) for skip in SKIP_PATHS):
            return response

        try:
            self._log_request(request, response)
        except Exception as e:
            logger.error(f"Audit log error: {e}")

        return response

    def _log_request(self, request, response):
        user = request.user if request.user.is_authenticated else None
        method = request.method

        # Determine action type
        action = METHOD_ACTION_MAP.get(method, AuditLog.ActionType.READ)

        # Special action types for specific endpoints
        path = request.path
        if 'login' in path and method == 'POST':
            action = AuditLog.ActionType.LOGIN
        elif 'logout' in path and method == 'POST':
            action = AuditLog.ActionType.LOGOUT
        elif 'transfer' in path and method == 'POST':
            action = AuditLog.ActionType.TRANSFER
        elif 'deposit' in path and method == 'POST':
            action = AuditLog.ActionType.DEPOSIT

        # Get client IP
        ip = self._get_client_ip(request)

        AuditLog.objects.create(
            user=user,
            action=action,
            resource=path,
            http_method=method,
            status_code=response.status_code,
            ip_address=ip,
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
            request_id=getattr(request, 'request_id', '') or '',
            detail=f"{method} {path} -> {response.status_code}",
        )

    @staticmethod
    def _get_client_ip(request):
        x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded:
            return x_forwarded.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR')
