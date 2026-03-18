"""
Custom permission classes for role-based access control.
"""
from rest_framework.permissions import BasePermission


class IsCustomer(BasePermission):
    """Only allows customers."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_customer


class IsTeller(BasePermission):
    """Only allows tellers."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_teller


class IsComplianceOfficer(BasePermission):
    """Only allows compliance officers."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_compliance_officer


class IsBankAdmin(BasePermission):
    """Only allows admins."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_bank_admin


class IsStaffRole(BasePermission):
    """Allows tellers, compliance officers, and admins."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_staff_role


class IsComplianceOrAdmin(BasePermission):
    """Allows compliance officers and admins."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_compliance_officer or request.user.is_bank_admin
        )


class IsOwnerOrStaff(BasePermission):
    """Object-level: owner can access their own, staff can access any."""
    def has_object_permission(self, request, view, obj):
        if request.user.is_staff_role:
            return True
        # Check common owner fields
        if hasattr(obj, 'user'):
            return obj.user == request.user
        if hasattr(obj, 'owner'):
            return obj.owner == request.user
        return False
