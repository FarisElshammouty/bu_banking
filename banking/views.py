"""
Views for bank accounts, transactions, beneficiaries, and businesses.
"""
from decimal import Decimal
from rest_framework import generics, status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404

from accounts.permissions import IsStaffRole, IsOwnerOrStaff, IsBankAdmin
from .models import BankAccount, Transaction, Beneficiary, Business
from .serializers import (
    BankAccountSerializer,
    BankAccountCreateSerializer,
    TransactionSerializer,
    TransferSerializer,
    DepositSerializer,
    BeneficiarySerializer,
    BusinessSerializer,
)


# ──────────────────────────────────────────────
# Bank Account Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Accounts'])
class BankAccountListCreateView(generics.ListCreateAPIView):
    """
    GET: List the current user's bank accounts (or all accounts for staff).
    POST: Create a new bank account for the current user.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return BankAccountCreateSerializer
        return BankAccountSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_staff_role:
            return BankAccount.objects.all()
        return BankAccount.objects.filter(owner=user)


@extend_schema(tags=['Accounts'])
class BankAccountDetailView(generics.RetrieveAPIView):
    """Get details of a specific bank account."""
    serializer_class = BankAccountSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrStaff]
    queryset = BankAccount.objects.all()


# ──────────────────────────────────────────────
# Transaction Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Transactions'])
class TransactionListView(generics.ListAPIView):
    """
    List transactions for the current user's accounts.
    Staff can see all transactions.
    Supports filtering by status, type, date range.
    """
    serializer_class = TransactionSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['status', 'transaction_type', 'is_flagged']
    ordering_fields = ['created_at', 'amount']
    search_fields = ['reference', 'description']

    def get_queryset(self):
        user = self.request.user
        if user.is_staff_role:
            return Transaction.objects.all()
        user_accounts = user.bank_accounts.values_list('id', flat=True)
        return Transaction.objects.filter(
            Q(sender_account__in=user_accounts) |
            Q(receiver_account__in=user_accounts)
        )


@extend_schema(tags=['Transactions'])
class TransactionDetailView(generics.RetrieveAPIView):
    """Get details of a specific transaction."""
    serializer_class = TransactionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff_role:
            return Transaction.objects.all()
        user_accounts = user.bank_accounts.values_list('id', flat=True)
        from django.db.models import Q
        return Transaction.objects.filter(
            Q(sender_account__in=user_accounts) |
            Q(receiver_account__in=user_accounts)
        )


@extend_schema(tags=['Transactions'])
class TransferView(APIView):
    """Process a fund transfer between accounts."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = TransferSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        transaction = serializer.save()
        return Response(
            TransactionSerializer(transaction).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=['Transactions'])
class DepositView(APIView):
    """Process a deposit into an account. Teller/Admin only."""
    permission_classes = [permissions.IsAuthenticated, IsStaffRole]

    def post(self, request):
        serializer = DepositSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        transaction = serializer.save()
        return Response(
            TransactionSerializer(transaction).data,
            status=status.HTTP_201_CREATED,
        )


# ──────────────────────────────────────────────
# Beneficiary Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Beneficiaries'])
class BeneficiaryListCreateView(generics.ListCreateAPIView):
    """List and create beneficiaries for the current user."""
    serializer_class = BeneficiarySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Beneficiary.objects.filter(user=self.request.user)


@extend_schema(tags=['Beneficiaries'])
class BeneficiaryDetailView(generics.RetrieveDestroyAPIView):
    """View or delete a beneficiary."""
    serializer_class = BeneficiarySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Beneficiary.objects.filter(user=self.request.user)


# ──────────────────────────────────────────────
# Business Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Businesses'])
class BusinessListCreateView(generics.ListCreateAPIView):
    """List and create businesses. Staff only."""
    serializer_class = BusinessSerializer
    permission_classes = [permissions.IsAuthenticated, IsStaffRole]
    queryset = Business.objects.all()
    filterset_fields = ['category', 'sanctioned']
    search_fields = ['name', 'category']


@extend_schema(tags=['Businesses'])
class BusinessDetailView(generics.RetrieveUpdateDestroyAPIView):
    """View, update, or delete a business. Staff only."""
    serializer_class = BusinessSerializer
    permission_classes = [permissions.IsAuthenticated, IsStaffRole]
    queryset = Business.objects.all()


# ──────────────────────────────────────────────
# Round-Up Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Round-Up'])
class RoundUpBalanceView(APIView):
    """Get round-up pot balance for an account."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        account = get_object_or_404(BankAccount, pk=pk, owner=request.user)
        return Response({
            'account_id': str(account.id),
            'round_up_enabled': account.round_up_enabled,
            'round_up_pot': str(account.round_up_pot),
        })


@extend_schema(tags=['Round-Up'])
class EnableRoundUpView(APIView):
    """Toggle round-up savings on/off for an account."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        account = get_object_or_404(BankAccount, pk=pk, owner=request.user)
        account.round_up_enabled = not account.round_up_enabled
        account.save(update_fields=['round_up_enabled', 'updated_at'])
        return Response({
            'round_up_enabled': account.round_up_enabled,
        })


@extend_schema(tags=['Round-Up'])
class ReclaimRoundUpView(APIView):
    """Transfer round-up pot back to main balance."""
    permission_classes = [permissions.IsAuthenticated]

    @db_transaction.atomic
    def post(self, request, pk):
        account = BankAccount.objects.select_for_update().get(pk=pk, owner=request.user)
        if account.round_up_pot <= Decimal('0.00'):
            return Response(
                {'error': 'No round-up savings to reclaim.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reclaim_amount = account.round_up_pot
        account.balance += reclaim_amount
        account.round_up_pot = Decimal('0.00')
        account.save(update_fields=['balance', 'round_up_pot', 'updated_at'])

        txn = Transaction.objects.create(
            receiver_account=account,
            transaction_type=Transaction.TransactionType.ROUNDUP_RECLAIM,
            amount=reclaim_amount,
            currency=account.currency,
            status=Transaction.TransactionStatus.COMPLETED,
            description=f'Round-up reclaim of \u00a3{reclaim_amount}',
            initiated_by=request.user,
        )
        return Response(TransactionSerializer(txn).data, status=status.HTTP_201_CREATED)


# ──────────────────────────────────────────────
# Spending Trends & Reports
# ──────────────────────────────────────────────

@extend_schema(tags=['Reports'])
class SpendingTrendsView(APIView):
    """Get monthly spending trends for an account."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        account = get_object_or_404(BankAccount, pk=pk, owner=request.user)
        months = int(request.query_params.get('months', 6))
        months = min(max(months, 1), 24)

        from django.utils import timezone
        from dateutil.relativedelta import relativedelta
        cutoff = timezone.now() - relativedelta(months=months)

        trends = (
            Transaction.objects
            .filter(
                sender_account=account,
                transaction_type__in=['transfer', 'payment'],
                status='completed',
                created_at__gte=cutoff,
            )
            .annotate(month=TruncMonth('created_at'))
            .values('month')
            .annotate(total=Sum('amount'))
            .order_by('month')
        )

        return Response({
            'account_id': str(account.id),
            'months_requested': months,
            'trends': [
                {'month': t['month'].strftime('%Y-%m'), 'total': str(t['total'])}
                for t in trends
            ],
        })


@extend_schema(tags=['Reports'])
class Top10SpendersView(APIView):
    """Get the top 10 accounts by total spending. Admin only."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        top_spenders = (
            BankAccount.objects
            .filter(sent_transactions__status='completed')
            .annotate(total_spent=Sum('sent_transactions__amount'))
            .order_by('-total_spent')[:10]
        )

        return Response([
            {
                'account_id': str(acc.id),
                'account_number': acc.account_number,
                'owner_name': acc.owner.get_full_name(),
                'total_spent': str(acc.total_spent),
            }
            for acc in top_spenders
        ])


@extend_schema(tags=['Reports'])
class SanctionedReportView(APIView):
    """Get transactions linked to sanctioned businesses. Admin only."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        txns = Transaction.objects.filter(
            business__sanctioned=True,
        ).select_related('sender_account', 'receiver_account', 'business')

        return Response(TransactionSerializer(txns, many=True).data)
