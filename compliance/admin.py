from django.contrib import admin
from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ['timestamp', 'user', 'action', 'resource', 'status_code', 'ip_address']
    list_filter = ['action', 'http_method', 'status_code']
    search_fields = ['user__email', 'resource', 'detail']
    readonly_fields = [f.name for f in AuditLog._meta.fields]
    date_hierarchy = 'timestamp'

    def has_add_permission(self, request):
        return False  # Audit logs are created by middleware only

    def has_change_permission(self, request, obj=None):
        return False  # Immutable

    def has_delete_permission(self, request, obj=None):
        return False  # Immutable
