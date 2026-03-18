"""Audit log views for compliance officers and admins."""
from rest_framework import generics
from drf_spectacular.utils import extend_schema
from accounts.permissions import IsComplianceOrAdmin
from .models import AuditLog
from .serializers import AuditLogSerializer


@extend_schema(tags=['Audit'])
class AuditLogListView(generics.ListAPIView):
    """
    Search and filter audit logs.
    Access restricted to Compliance Officers and Admins.
    """
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsComplianceOrAdmin]
    filterset_fields = ['action', 'user', 'http_method', 'status_code']
    search_fields = ['resource', 'detail', 'user__email']
    ordering_fields = ['timestamp', 'action']


@extend_schema(tags=['Audit'])
class AuditLogDetailView(generics.RetrieveAPIView):
    """Get details of a specific audit log entry."""
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsComplianceOrAdmin]
