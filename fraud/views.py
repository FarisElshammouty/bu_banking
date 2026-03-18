"""
Fraud detection API views — rule management, alert handling,
and pending transaction approval/rejection.
"""
from django.db import transaction as db_transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, extend_schema_view

from accounts.permissions import IsComplianceOrAdmin
from banking.models import BankAccount, Transaction
from banking.serializers import TransactionSerializer
from compliance.models import AuditLog
from .models import FraudRule, FraudAlert
from .serializers import FraudRuleSerializer, FraudAlertSerializer, FraudAlertResolveSerializer


# ── Fraud Rule Views ──

@extend_schema_view(
    get=extend_schema(tags=['Fraud']),
)
class FraudRuleListView(generics.ListAPIView):
    """List all fraud rules."""
    queryset = FraudRule.objects.all()
    serializer_class = FraudRuleSerializer
    permission_classes = [IsComplianceOrAdmin]


@extend_schema_view(
    get=extend_schema(tags=['Fraud']),
    patch=extend_schema(tags=['Fraud']),
    put=extend_schema(tags=['Fraud']),
)
class FraudRuleDetailView(generics.RetrieveUpdateAPIView):
    """View or update a fraud rule (toggle active, adjust parameters)."""
    queryset = FraudRule.objects.all()
    serializer_class = FraudRuleSerializer
    permission_classes = [IsComplianceOrAdmin]


# ── Fraud Alert Views ──

@extend_schema_view(
    get=extend_schema(tags=['Fraud']),
)
class FraudAlertListView(generics.ListAPIView):
    """List fraud alerts with filtering and search."""
    queryset = FraudAlert.objects.select_related(
        'transaction', 'rule', 'assigned_to', 'resolved_by'
    ).all()
    serializer_class = FraudAlertSerializer
    permission_classes = [IsComplianceOrAdmin]
    filterset_fields = ['status', 'rule', 'assigned_to']
    search_fields = ['transaction__reference', 'resolution_notes']
    ordering_fields = ['created_at', 'score_contribution']


@extend_schema_view(
    get=extend_schema(tags=['Fraud']),
    patch=extend_schema(tags=['Fraud']),
    put=extend_schema(tags=['Fraud']),
)
class FraudAlertDetailView(generics.RetrieveUpdateAPIView):
    """View or update a fraud alert (assign, change status)."""
    queryset = FraudAlert.objects.select_related(
        'transaction', 'rule', 'assigned_to', 'resolved_by'
    ).all()
    serializer_class = FraudAlertSerializer
    permission_classes = [IsComplianceOrAdmin]


@extend_schema(tags=['Fraud'])
class FraudAlertResolveView(APIView):
    """Resolve a fraud alert with status and notes."""
    permission_classes = [IsComplianceOrAdmin]

    def post(self, request, pk):
        try:
            alert = FraudAlert.objects.get(pk=pk)
        except FraudAlert.DoesNotExist:
            return Response({'detail': 'Alert not found.'}, status=status.HTTP_404_NOT_FOUND)

        if alert.status in ('resolved', 'false_positive'):
            return Response(
                {'detail': 'Alert is already resolved.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = FraudAlertResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        alert.status = serializer.validated_data['status']
        alert.resolution_notes = serializer.validated_data['resolution_notes']
        alert.resolved_by = request.user
        alert.resolved_at = timezone.now()
        alert.save()

        # Audit log
        AuditLog.objects.create(
            user=request.user,
            action=AuditLog.ActionType.FRAUD_RESOLVE,
            resource='fraud/alerts',
            resource_id=str(alert.id),
            detail=f'Alert resolved as {alert.status}: {alert.resolution_notes}',
        )

        return Response(FraudAlertSerializer(alert).data)


# ── Pending Transaction Views ──

@extend_schema(tags=['Fraud'])
class PendingTransactionApproveView(APIView):
    """Approve a pending (fraud-blocked) transaction — executes the deferred balance transfer."""
    permission_classes = [IsComplianceOrAdmin]

    @db_transaction.atomic
    def post(self, request, txn_id):
        try:
            txn = Transaction.objects.get(pk=txn_id)
        except Transaction.DoesNotExist:
            return Response({'detail': 'Transaction not found.'}, status=status.HTTP_404_NOT_FOUND)

        if txn.status != Transaction.TransactionStatus.PENDING:
            return Response(
                {'detail': f'Transaction is {txn.status}, not pending.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Lock both accounts
        sender = BankAccount.objects.select_for_update().get(pk=txn.sender_account_id)
        receiver = BankAccount.objects.select_for_update().get(pk=txn.receiver_account_id)

        # Check balance
        if sender.balance < txn.amount:
            return Response(
                {'detail': 'Insufficient funds — sender balance has changed since the transfer was initiated.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Execute deferred balance transfer
        sender.balance -= txn.amount
        sender.save(update_fields=['balance', 'updated_at'])

        receiver.balance += txn.amount
        receiver.save(update_fields=['balance', 'updated_at'])

        txn.status = Transaction.TransactionStatus.COMPLETED
        txn.save(update_fields=['status', 'updated_at'])

        # Audit log
        AuditLog.objects.create(
            user=request.user,
            action=AuditLog.ActionType.FRAUD_RESOLVE,
            resource='fraud/pending',
            resource_id=str(txn.id),
            detail=f'Pending transaction approved by {request.user.email}',
        )

        return Response(TransactionSerializer(txn).data)


@extend_schema(tags=['Fraud'])
class PendingTransactionRejectView(APIView):
    """Reject a pending (fraud-blocked) transaction."""
    permission_classes = [IsComplianceOrAdmin]

    def post(self, request, txn_id):
        try:
            txn = Transaction.objects.get(pk=txn_id)
        except Transaction.DoesNotExist:
            return Response({'detail': 'Transaction not found.'}, status=status.HTTP_404_NOT_FOUND)

        if txn.status != Transaction.TransactionStatus.PENDING:
            return Response(
                {'detail': f'Transaction is {txn.status}, not pending.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        txn.status = Transaction.TransactionStatus.FAILED
        txn.save(update_fields=['status', 'updated_at'])

        # Audit log
        AuditLog.objects.create(
            user=request.user,
            action=AuditLog.ActionType.FRAUD_RESOLVE,
            resource='fraud/pending',
            resource_id=str(txn.id),
            detail=f'Pending transaction rejected by {request.user.email}',
        )

        return Response(TransactionSerializer(txn).data)


# ── Dashboard ──

@extend_schema(tags=['Fraud'])
class FraudDashboardView(APIView):
    """Summary statistics for the fraud detection dashboard."""
    permission_classes = [IsComplianceOrAdmin]

    def get(self, request):
        open_alerts = FraudAlert.objects.filter(status='open').count()
        investigating_alerts = FraudAlert.objects.filter(status='investigating').count()
        pending_transactions = Transaction.objects.filter(
            status=Transaction.TransactionStatus.PENDING, is_flagged=True
        ).count()

        alerts_by_rule = list(
            FraudAlert.objects.filter(status__in=['open', 'investigating'])
            .values('rule__name')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        return Response({
            'open_alerts': open_alerts,
            'investigating_alerts': investigating_alerts,
            'pending_transactions': pending_transactions,
            'alerts_by_rule': alerts_by_rule,
        })
