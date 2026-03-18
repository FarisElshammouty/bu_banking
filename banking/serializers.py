"""
Serializers for bank accounts, transactions, and beneficiaries.
Includes transfer validation with atomic balance updates and fraud scoring.
"""
from decimal import Decimal
from django.db import transaction as db_transaction
from django.utils import timezone
from rest_framework import serializers
from .models import BankAccount, Transaction, Beneficiary, Business


class BankAccountSerializer(serializers.ModelSerializer):
    """Read serializer for bank accounts."""
    owner_name = serializers.CharField(source='owner.get_full_name', read_only=True)

    class Meta:
        model = BankAccount
        fields = [
            'id', 'account_number', 'sort_code', 'account_type',
            'balance', 'currency', 'round_up_enabled', 'round_up_pot',
            'status', 'owner_name', 'created_at',
        ]
        read_only_fields = [
            'id', 'account_number', 'sort_code', 'balance',
            'currency', 'round_up_pot', 'status', 'owner_name', 'created_at',
        ]


class BankAccountCreateSerializer(serializers.ModelSerializer):
    """Create a new bank account."""

    class Meta:
        model = BankAccount
        fields = ['account_type']

    def create(self, validated_data):
        validated_data['owner'] = self.context['request'].user
        return super().create(validated_data)


class TransactionSerializer(serializers.ModelSerializer):
    """Read serializer for transactions."""
    sender_account_number = serializers.CharField(
        source='sender_account.account_number', read_only=True, default=None
    )
    receiver_account_number = serializers.CharField(
        source='receiver_account.account_number', read_only=True, default=None
    )
    initiated_by_name = serializers.CharField(
        source='initiated_by.get_full_name', read_only=True, default=None
    )
    business_name = serializers.CharField(
        source='business.name', read_only=True, default=None
    )

    class Meta:
        model = Transaction
        fields = [
            'id', 'reference', 'sender_account', 'sender_account_number',
            'receiver_account', 'receiver_account_number',
            'business', 'business_name',
            'transaction_type', 'amount', 'currency', 'status',
            'description', 'risk_score', 'is_flagged',
            'initiated_by_name', 'created_at',
        ]


class TransferSerializer(serializers.Serializer):
    """Validates and processes a fund transfer between accounts."""
    sender_account_id = serializers.UUIDField()
    receiver_account_number = serializers.CharField(max_length=8)
    receiver_sort_code = serializers.CharField(max_length=8)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    description = serializers.CharField(max_length=255, required=False, default='')

    def validate_amount(self, value):
        if value <= Decimal('0'):
            raise serializers.ValidationError('Amount must be greater than zero.')
        if value > Decimal('50000.00'):
            raise serializers.ValidationError(
                'Single transfer limit is £50,000. Contact your branch for larger transfers.'
            )
        return value

    def validate(self, attrs):
        user = self.context['request'].user

        # Validate sender account belongs to user (or teller acting on behalf)
        try:
            sender = BankAccount.objects.get(id=attrs['sender_account_id'])
        except BankAccount.DoesNotExist:
            raise serializers.ValidationError({'sender_account_id': 'Account not found.'})

        if not user.is_staff_role and sender.owner != user:
            raise serializers.ValidationError(
                {'sender_account_id': 'You can only transfer from your own accounts.'}
            )

        if not sender.is_active:
            raise serializers.ValidationError(
                {'sender_account_id': 'Sender account is not active.'}
            )

        if sender.balance < attrs['amount']:
            raise serializers.ValidationError(
                {'amount': 'Insufficient funds.'}
            )

        # Validate receiver account exists
        try:
            receiver = BankAccount.objects.get(
                account_number=attrs['receiver_account_number'],
                sort_code=attrs['receiver_sort_code'],
            )
        except BankAccount.DoesNotExist:
            raise serializers.ValidationError(
                {'receiver_account_number': 'Recipient account not found.'}
            )

        if not receiver.is_active:
            raise serializers.ValidationError(
                {'receiver_account_number': 'Recipient account is not active.'}
            )

        if sender == receiver:
            raise serializers.ValidationError(
                'Cannot transfer to the same account.'
            )

        attrs['sender'] = sender
        attrs['receiver'] = receiver
        return attrs

    @db_transaction.atomic
    def create(self, validated_data):
        """Execute the transfer with atomic balance updates and fraud scoring."""
        from fraud.engine import score_transaction
        from fraud.models import FraudAlert
        from compliance.models import AuditLog

        sender = validated_data['sender']
        receiver = validated_data['receiver']
        amount = validated_data['amount']
        user = self.context['request'].user

        # Lock rows for update to prevent race conditions
        sender = BankAccount.objects.select_for_update().get(pk=sender.pk)
        receiver = BankAccount.objects.select_for_update().get(pk=receiver.pk)

        # Double-check balance after lock
        if sender.balance < amount:
            raise serializers.ValidationError({'amount': 'Insufficient funds.'})

        # ── Fraud scoring ──
        context = {
            'amount': amount,
            'sender_account': sender,
            'receiver_account': receiver,
            'user': user,
            'hour_of_day': timezone.localtime().hour,
            'description': validated_data.get('description', ''),
        }
        fraud_result = score_transaction(context)

        if fraud_result.should_block:
            # BLOCKED: create PENDING transaction, do NOT move funds
            txn = Transaction.objects.create(
                sender_account=sender,
                receiver_account=receiver,
                transaction_type=Transaction.TransactionType.TRANSFER,
                amount=amount,
                currency=sender.currency,
                status=Transaction.TransactionStatus.PENDING,
                description=validated_data.get('description', ''),
                risk_score=fraud_result.risk_score,
                is_flagged=True,
                initiated_by=user,
            )
        else:
            # Update balances (normal flow or flagged-but-not-blocking)
            sender.balance -= amount

            # Round-up savings
            if sender.round_up_enabled:
                rounded_up = amount.quantize(Decimal('1'), rounding='ROUND_CEILING')
                round_up_amount = rounded_up - amount
                if round_up_amount > Decimal('0.00') and sender.balance >= round_up_amount:
                    sender.balance -= round_up_amount
                    sender.round_up_pot += round_up_amount

            sender.save(update_fields=['balance', 'round_up_pot', 'updated_at'])

            receiver.balance += amount
            receiver.save(update_fields=['balance', 'updated_at'])

            txn = Transaction.objects.create(
                sender_account=sender,
                receiver_account=receiver,
                transaction_type=Transaction.TransactionType.TRANSFER,
                amount=amount,
                currency=sender.currency,
                status=Transaction.TransactionStatus.COMPLETED,
                description=validated_data.get('description', ''),
                risk_score=fraud_result.risk_score,
                is_flagged=fraud_result.is_flagged,
                initiated_by=user,
            )

        # Create fraud alerts for each triggered rule
        if fraud_result.triggered_rules:
            for fraud_rule, points in fraud_result.triggered_rules:
                FraudAlert.objects.create(
                    transaction=txn,
                    rule=fraud_rule,
                    score_contribution=points,
                )

            # Log fraud flag in audit trail
            AuditLog.objects.create(
                user=user,
                action=AuditLog.ActionType.FRAUD_FLAG,
                resource='transactions/transfer',
                resource_id=str(txn.id),
                detail=f'Risk score {fraud_result.risk_score}. '
                       f'{"BLOCKED" if fraud_result.should_block else "FLAGGED"}. '
                       f'Rules: {", ".join(r.name for r, _ in fraud_result.triggered_rules)}',
            )

        return txn


class DepositSerializer(serializers.Serializer):
    """Process a deposit into an account (teller action)."""
    account_id = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    description = serializers.CharField(max_length=255, required=False, default='Cash deposit')

    def validate_amount(self, value):
        if value <= Decimal('0'):
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value

    @db_transaction.atomic
    def create(self, validated_data):
        try:
            account = BankAccount.objects.select_for_update().get(
                id=validated_data['account_id']
            )
        except BankAccount.DoesNotExist:
            raise serializers.ValidationError({'account_id': 'Account not found.'})

        if not account.is_active:
            raise serializers.ValidationError({'account_id': 'Account is not active.'})

        account.balance += validated_data['amount']
        account.save(update_fields=['balance', 'updated_at'])

        txn = Transaction.objects.create(
            receiver_account=account,
            transaction_type=Transaction.TransactionType.DEPOSIT,
            amount=validated_data['amount'],
            currency=account.currency,
            status=Transaction.TransactionStatus.COMPLETED,
            description=validated_data.get('description', ''),
            initiated_by=self.context['request'].user,
        )
        return txn


class BeneficiarySerializer(serializers.ModelSerializer):
    """Serializer for beneficiary management."""

    class Meta:
        model = Beneficiary
        fields = ['id', 'name', 'account_number', 'sort_code', 'is_verified', 'created_at']
        read_only_fields = ['id', 'is_verified', 'created_at']

    def create(self, validated_data):
        validated_data['user'] = self.context['request'].user
        return super().create(validated_data)


class BusinessSerializer(serializers.ModelSerializer):
    """Serializer for business management."""

    class Meta:
        model = Business
        fields = ['id', 'name', 'category', 'sanctioned', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']
