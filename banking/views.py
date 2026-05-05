"""
Views for bank accounts, transactions, beneficiaries, and businesses.
"""
import csv
from datetime import timedelta
from decimal import Decimal
from rest_framework import generics, status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiExample, OpenApiParameter
from drf_spectacular.types import OpenApiTypes
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.permissions import IsStaffRole, IsTeller, IsOwnerOrStaff, IsBankAdmin
from accounts.throttles import TransferRateThrottle
from .idempotency import idempotent_view
from .models import BankAccount, Transaction, Beneficiary, Business, ScheduledPayment, CsvExport
from .serializers import (
    BankAccountSerializer,
    BankAccountCreateSerializer,
    TransactionSerializer,
    TransferSerializer,
    DepositSerializer,
    BeneficiarySerializer,
    BusinessSerializer,
    ScheduledPaymentSerializer,
    CsvExportRequestSerializer,
    CsvExportStatusSerializer,
)


# ──────────────────────────────────────────────
# Bank Account Views
# ──────────────────────────────────────────────

@extend_schema(
    tags=['Accounts'],
    summary='List / create bank accounts',
    description=(
        'GET returns the caller\'s own accounts (customer) or every account '
        'in the system (staff). POST opens a new `current` or `savings` '
        'account under the caller, auto-generating a unique 8-digit account '
        'number and an XX-XX-XX sort code.'
    ),
    examples=[
        OpenApiExample(
            'Open a savings account',
            value={'account_type': 'savings'},
            request_only=True,
        ),
    ],
)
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
            # Staff see every CUSTOMER's accounts. Staff-owned accounts
            # (rare — usually only created by a stale signal or a manual
            # test row) are filtered out so the "All Customer Accounts"
            # admin browser doesn't list employee-owned bookkeeping
            # accounts alongside actual customers.
            return BankAccount.objects.filter(owner__role='customer')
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


@extend_schema(
    tags=['Transactions'],
    summary='Export transactions as CSV',
    description=(
        'Streams a CSV of every transaction the caller can see — own '
        'transactions for customers, every transaction for staff. '
        'Optional `start` / `end` query params (YYYY-MM-DD) bound the '
        'range; otherwise the last 90 days are returned. Useful for '
        'customer record-keeping, accountants, and audit exports.'
    ),
    parameters=[
        OpenApiParameter(
            name='start', type=OpenApiTypes.DATE, location=OpenApiParameter.QUERY,
            description='Inclusive lower bound, ISO format (e.g. 2026-01-01).',
            required=False,
        ),
        OpenApiParameter(
            name='end', type=OpenApiTypes.DATE, location=OpenApiParameter.QUERY,
            description='Inclusive upper bound, ISO format (e.g. 2026-01-31).',
            required=False,
        ),
    ],
    responses={200: OpenApiTypes.BINARY},
)
class TransactionCSVExportView(APIView):
    """GET /api/v1/transactions/export.csv — download transactions as CSV."""
    permission_classes = [permissions.IsAuthenticated]

    CSV_HEADERS = [
        'Reference', 'Date', 'Type', 'Status',
        'Sender Account', 'Receiver Account',
        'Amount (GBP)', 'Description',
        'Risk Score', 'Flagged',
    ]

    def _base_queryset(self, user):
        if user.is_staff_role:
            return Transaction.objects.all()
        user_accounts = user.bank_accounts.values_list('id', flat=True)
        return Transaction.objects.filter(
            Q(sender_account__in=user_accounts) |
            Q(receiver_account__in=user_accounts)
        )

    def get(self, request):
        qs = self._base_queryset(request.user).select_related(
            'sender_account', 'receiver_account',
        )

        # Date-range filter — default to last 90 days so CSV files stay sensible.
        start = request.query_params.get('start')
        end = request.query_params.get('end')
        if start:
            parsed = parse_date(start)
            if parsed:
                qs = qs.filter(created_at__date__gte=parsed)
        if end:
            parsed = parse_date(end)
            if parsed:
                qs = qs.filter(created_at__date__lte=parsed)
        if not start and not end:
            ninety_days_ago = timezone.now() - timedelta(days=90)
            qs = qs.filter(created_at__gte=ninety_days_ago)

        qs = qs.order_by('-created_at')

        # Stream directly into HttpResponse — csv module handles escaping.
        filename = f"transactions_{timezone.now():%Y%m%d_%H%M%S}.csv"
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)
        writer.writerow(self.CSV_HEADERS)
        for t in qs.iterator(chunk_size=500):
            writer.writerow([
                t.reference,
                t.created_at.isoformat(timespec='seconds'),
                t.transaction_type,
                t.status,
                t.sender_account.account_number if t.sender_account else '',
                t.receiver_account.account_number if t.receiver_account else '',
                f'{t.amount:.2f}',
                (t.description or '').replace('\n', ' ').replace('\r', ' '),
                t.risk_score,
                'yes' if t.is_flagged else 'no',
            ])
        return response


@extend_schema(
    tags=['Transactions'],
    summary='Transfer funds between accounts',
    description=(
        'Moves money from one account to another atomically using '
        'PostgreSQL `SELECT FOR UPDATE` row locks. The fraud engine '
        'runs synchronously — if the combined risk score crosses the '
        'blocking threshold the transfer is rejected (HTTP 400) and a '
        'FRAUD_BLOCKED notification is fired. Otherwise the transaction '
        'is created with status=completed, optionally flagged for '
        'compliance review. Round-up savings accrue automatically if '
        'the sender has `round_up_enabled=true`. Rate-limited to 20 '
        'requests / minute per user.'
    ),
    examples=[
        OpenApiExample(
            'Transfer £250 with reference',
            value={
                'sender_account_id': 'd8f0a3c6-...',
                'receiver_account_number': '92863728',
                'receiver_sort_code': '12-34-57',
                'amount': '250.00',
                'description': 'Rent split — June',
            },
            request_only=True,
        ),
    ],
)
class TransferView(APIView):
    """Process a fund transfer between accounts.

    Supports the optional ``Idempotency-Key`` header (Stripe-style):
    re-sending the same key + same body within 24h returns the original
    response without re-executing the transfer. Re-sending the same key
    with a different body returns 422 (developer bug).
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [TransferRateThrottle]

    @idempotent_view(scope='transfer')
    def post(self, request):
        serializer = TransferSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        transaction = serializer.save()
        return Response(
            TransactionSerializer(transaction).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=['Transactions'],
    summary='Process a deposit (teller/admin)',
    description=(
        'Credits an account with cash/cheque received at a branch. '
        'Restricted to `teller` and `admin` roles. Creates a DEPOSIT '
        'transaction and fires a DEPOSIT_RECEIVED notification to the '
        'account owner. No fraud scoring is applied to deposits.'
    ),
)
class DepositView(APIView):
    """Process a deposit into an account. **Teller only.**

    Separation of duties: admins create / disable users and reset
    passwords, so we don't also let them handle cash. Same person
    holding both powers is a classic insider-threat vector. Admins
    who genuinely need to record a deposit during recovery should
    re-elevate via a dedicated workflow; for normal operations,
    deposits are a teller-exclusive task.
    """
    permission_classes = [permissions.IsAuthenticated, IsTeller]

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
    """Top 10 customers by total spending across all their accounts.

    Aggregates at the **user** level (a customer with two accounts is
    one row, not two). Always returns 10 rows when there are 10
    customers — pads with zero-spend customers at the bottom so the
    "Top 10" name matches reality.

    Admin only.
    """
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        from decimal import Decimal
        from django.contrib.auth import get_user_model
        from django.db.models import Sum, Q
        from django.db.models.functions import Coalesce
        User = get_user_model()

        # Single query: for every customer, sum amount across all their
        # sent transactions where status=completed. Coalesce(NULL → 0)
        # so users with no spending appear with 0 rather than being
        # silently dropped.
        spenders = (
            User.objects
            .filter(role='customer')
            .annotate(
                total_spent=Coalesce(
                    Sum(
                        'bank_accounts__sent_transactions__amount',
                        filter=Q(bank_accounts__sent_transactions__status='completed'),
                    ),
                    Decimal('0'),
                ),
            )
            .order_by('-total_spent', 'last_name', 'first_name')[:10]
        )

        return Response([
            {
                # account_id retained for backwards-compat with the
                # frontend's `key` prop, but it now identifies the user
                # (one row per customer).
                'account_id': str(u.id),
                # No single account number now — show "across N accounts"
                # so customers with multiple accounts read correctly.
                'account_number': (
                    f'{u.bank_accounts.count()} acct{"s" if u.bank_accounts.count() != 1 else ""}'
                ),
                'owner_name': u.get_full_name() or u.email,
                # Quantize so the wire format is always ".XX" — fixes
                # frontend rendering bugs caused by Sum() returning
                # excess precision like "1395.80000000000".
                'total_spent': str(Decimal(u.total_spent).quantize(Decimal('0.01'))),
            }
            for u in spenders
        ])


# ──────────────────────────────────────────────
# Scheduled Payments
# ──────────────────────────────────────────────

@extend_schema(
    tags=['Scheduled Payments'],
    summary='List / create scheduled payments',
    description=(
        'Standing orders and one-off future-dated payments. Processed '
        'daily by the `banking.process_scheduled_payments` Celery beat '
        'task at 01:30 Europe/London. Supported frequencies: `one_off`, '
        '`weekly`, `biweekly`, `monthly`. On insufficient funds the '
        'payment is skipped (not failed) and the user is notified; after '
        'three consecutive skips the payment is auto-paused.'
    ),
    examples=[
        OpenApiExample(
            'Monthly standing order',
            value={
                'sender_account': 'd8f0a3c6-...',
                'receiver_account_number': '92863728',
                'receiver_sort_code': '12-34-57',
                'nickname': 'Rent to landlord',
                'amount': '750.00',
                'description': 'Flat 3B rent',
                'frequency': 'monthly',
                'start_date': '2026-05-01',
                'end_date': '2027-04-30',
            },
            request_only=True,
        ),
    ],
)
class ScheduledPaymentListCreateView(generics.ListCreateAPIView):
    """List or create scheduled/recurring payments for the current user."""
    serializer_class = ScheduledPaymentSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['status', 'frequency']

    def get_queryset(self):
        user = self.request.user
        if user.is_staff_role:
            return ScheduledPayment.objects.all().select_related('sender_account')
        return ScheduledPayment.objects.filter(user=user).select_related('sender_account')


@extend_schema(tags=['Scheduled Payments'])
class ScheduledPaymentDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or cancel a scheduled payment."""
    serializer_class = ScheduledPaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff_role:
            return ScheduledPayment.objects.all()
        return ScheduledPayment.objects.filter(user=user)

    def perform_destroy(self, instance):
        # Soft-cancel rather than delete so users keep a history
        instance.status = ScheduledPayment.Status.CANCELLED
        instance.save(update_fields=['status', 'updated_at'])


@extend_schema(tags=['Scheduled Payments'])
class ScheduledPaymentPauseView(APIView):
    """Pause an active scheduled payment."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        sp = get_object_or_404(ScheduledPayment, pk=pk, user=request.user)
        if sp.status != ScheduledPayment.Status.ACTIVE:
            return Response(
                {'detail': f'Cannot pause a payment that is {sp.status}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sp.status = ScheduledPayment.Status.PAUSED
        sp.save(update_fields=['status', 'updated_at'])
        return Response(ScheduledPaymentSerializer(sp).data)


@extend_schema(tags=['Scheduled Payments'])
class ScheduledPaymentResumeView(APIView):
    """Resume a paused scheduled payment."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        sp = get_object_or_404(ScheduledPayment, pk=pk, user=request.user)
        if sp.status != ScheduledPayment.Status.PAUSED:
            return Response(
                {'detail': f'Only paused payments can be resumed (was {sp.status}).'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sp.status = ScheduledPayment.Status.ACTIVE
        sp.save(update_fields=['status', 'updated_at'])
        return Response(ScheduledPaymentSerializer(sp).data)


@extend_schema(tags=['Reports'])
class SanctionedReportView(APIView):
    """Get transactions linked to sanctioned businesses. Admin only."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        txns = Transaction.objects.filter(
            business__sanctioned=True,
        ).select_related('sender_account', 'receiver_account', 'business')

        return Response(TransactionSerializer(txns, many=True).data)


# ──────────────────────────────────────────────
# Async CSV Exports
# ──────────────────────────────────────────────

@extend_schema(
    tags=['Transactions'],
    summary='Request an async transaction CSV export',
    description=(
        'Creates a CsvExport job and dispatches a Celery worker to build '
        'the file. Returns 202 with the job ID immediately — poll '
        '`GET /transactions/exports/{id}/` for status, then '
        '`GET /transactions/exports/{id}/download/` once the status is '
        '`completed`. Use this in preference to the synchronous '
        '`/transactions/export.csv` for any export covering >90 days or '
        'spanning multiple users — it removes the request-thread blocking '
        'and protects against proxy timeouts.'
    ),
    request=CsvExportRequestSerializer,
    responses={202: CsvExportStatusSerializer},
)
class CsvExportCreateView(APIView):
    """POST /api/v1/transactions/exports/ — kick off an async export."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CsvExportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Capture filters as serializable JSON. Dates → ISO strings so
        # the worker can re-parse them without an ORM round-trip.
        filters = {
            k: v.isoformat() for k, v in serializer.validated_data.items()
            if v is not None
        }

        export = CsvExport.objects.create(
            user=request.user,
            filters=filters,
            status=CsvExport.Status.PENDING,
        )

        # Dispatch — eager mode in tests/local-dev runs inline; in prod
        # the Celery worker picks it up off Redis.
        from .tasks import build_transaction_csv
        build_transaction_csv.delay(str(export.id))

        # Re-fetch in case the task already completed (eager mode does).
        export.refresh_from_db()

        out = CsvExportStatusSerializer(export, context={'request': request}).data
        return Response(out, status=status.HTTP_202_ACCEPTED)


@extend_schema(tags=['Transactions'], summary='List your CSV export jobs')
class CsvExportListView(generics.ListAPIView):
    """GET /api/v1/transactions/exports/ — list the caller's jobs."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CsvExportStatusSerializer

    def get_queryset(self):
        # Each user only sees their own export jobs — even staff don't
        # see other users' exports, because export files contain data
        # the requesting user already had permission to query.
        return CsvExport.objects.filter(user=self.request.user)


@extend_schema(tags=['Transactions'], summary='Poll a CSV export job\'s status')
class CsvExportDetailView(generics.RetrieveAPIView):
    """GET /api/v1/transactions/exports/{id}/ — single job status."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CsvExportStatusSerializer
    lookup_field = 'id'

    def get_queryset(self):
        return CsvExport.objects.filter(user=self.request.user)


@extend_schema(
    tags=['Transactions'],
    summary='Download a completed CSV export',
    responses={200: OpenApiTypes.BINARY},
)
class CsvExportDownloadView(APIView):
    """GET /api/v1/transactions/exports/{id}/download/ — fetch the file."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, id):
        # Re-check ownership at download time — a user who pasted their
        # download URL into chat shouldn't expose it to a colleague.
        export = get_object_or_404(CsvExport, pk=id, user=request.user)

        if export.status != CsvExport.Status.COMPLETED:
            return Response(
                {'detail': f'Export is {export.status}; not yet downloadable.'},
                status=status.HTTP_409_CONFLICT,
            )
        if not export.file:
            return Response(
                {'detail': 'Export completed but the file is missing.'},
                status=status.HTTP_410_GONE,
            )

        response = HttpResponse(
            export.file.open('rb').read(),
            content_type='text/csv; charset=utf-8',
        )
        # Stable, predictable filename for the browser save dialog.
        filename = f"transactions_{export.id}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
