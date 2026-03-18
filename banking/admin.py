from django.contrib import admin
from .models import BankAccount, Transaction, Beneficiary, Business


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = ['account_number', 'owner', 'account_type', 'balance', 'status', 'created_at']
    list_filter = ['account_type', 'status', 'currency']
    search_fields = ['account_number', 'owner__email', 'owner__first_name']
    readonly_fields = ['id', 'account_number', 'sort_code', 'created_at', 'updated_at']


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ['reference', 'transaction_type', 'amount', 'status', 'is_flagged', 'created_at']
    list_filter = ['status', 'transaction_type', 'is_flagged']
    search_fields = ['reference', 'description']
    readonly_fields = ['id', 'reference', 'created_at', 'updated_at']


@admin.register(Beneficiary)
class BeneficiaryAdmin(admin.ModelAdmin):
    list_display = ['name', 'user', 'account_number', 'sort_code', 'is_verified']
    list_filter = ['is_verified']
    search_fields = ['name', 'account_number']


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'sanctioned', 'created_at']
    list_filter = ['sanctioned', 'category']
    search_fields = ['name', 'category']
