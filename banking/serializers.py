"""
Serializers for bank accounts, transactions, and beneficiaries.
Includes transfer validation with atomic balance updates and fraud scoring.
"""
from decimal import Decimal
from django.db import transaction as db_transaction
from django.utils import timezone
from rest_framework import serializers
from .models import BankAccount, Transaction, Beneficiary, Business, ScheduledPayment, CsvExport


class BankAccountSerializer(serializers.ModelSerializer):
    """Read serializer for bank accounts.

    ``balance`` is the in-bank reserve only (what's deposited but not
    loaded onto a card). ``card_balance`` is the cached live balance of
    any NFC card linked to this account, fetched periodically by the
    payment-cards sync task. ``total_balance`` is the sum — what most
    UI surfaces should show as "the customer's spendable money."
    """
    # Expose ``owner`` as the user's UUID so admin-side flows can match
    # accounts to their cardholder when joining client-side (e.g. the
    # "Link card to customer" modal filters accounts by selected user).
    owner = serializers.PrimaryKeyRelatedField(read_only=True)
    owner_name = serializers.CharField(source='owner.get_full_name', read_only=True)
    card_balance = serializers.SerializerMethodField()
    total_balance = serializers.SerializerMethodField()
    linked_card_number = serializers.SerializerMethodField()

    class Meta:
        model = BankAccount
        fields = [
            'id', 'account_number', 'sort_code', 'account_type',
            'balance', 'card_balance', 'total_balance', 'linked_card_number',
            'currency', 'round_up_enabled', 'round_up_pot',
            'status', 'owner', 'owner_name', 'created_at',
        ]
        read_only_fields = [
            'id', 'account_number', 'sort_code', 'balance',
            'card_balance', 'total_balance', 'linked_card_number',
            'currency', 'round_up_pot', 'status',
            'owner', 'owner_name', 'created_at',
        ]

    @staticmethod
    def _active_card(account):
        """Return the active PaymentCard linked to this account, if any."""
        cards = list(account.payment_cards.filter(status='active').only(
            'card_number', 'network_balance',
        )[:1])
        return cards[0] if cards else None

    def get_card_balance(self, account):
        card = self._active_card(account)
        if card is None or card.network_balance is None:
            return None
        return str(card.network_balance)

    def get_total_balance(self, account):
        card = self._active_card(account)
        on_card = card.network_balance if (card and card.network_balance is not None) else Decimal('0')
        return str(account.balance + on_card)

    def get_linked_card_number(self, account):
        card = self._active_card(account)
        return card.card_number if card else None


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


def lock_accounts_for_transfer(account_a, account_b):
    """Lock two accounts in deterministic PK order and return them in
    ``(account_a, account_b)`` order (i.e. the original arguments).

    Concurrent transfers going A→B and B→A will deadlock if each grabs
    its sender lock first. Sorting the lock set by PK guarantees every
    transaction acquires row locks in the same global order, breaking
    the deadlock cycle.

    Extracted to a module-level helper so tests can verify the lock
    ordering without standing up a real database race.
    """
    ordered_pks = sorted([account_a.pk, account_b.pk], key=str)
    locked_qs = (
        BankAccount.objects
        .select_for_update()
        .filter(pk__in=ordered_pks)
        .order_by('pk')
    )
    by_pk = {acc.pk: acc for acc in locked_qs}
    return by_pk[account_a.pk], by_pk[account_b.pk], ordered_pks


class TransferSerializer(serializers.Serializer):
    """Validates and processes a fund transfer between accounts.

    Risk-based step-up auth: large transfers (>£500) and any transfer
    to a new beneficiary >£100 require a fresh OTP from the user's
    authenticator app. Mirrors how real retail banks ask for a code
    only when the action warrants it instead of on every transfer.
    """
    sender_account_id = serializers.UUIDField()
    receiver_account_number = serializers.CharField(max_length=8)
    receiver_sort_code = serializers.CharField(max_length=8)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    description = serializers.CharField(max_length=255, required=False, default='')
    # Optional — only populated when step-up has been triggered. Sent
    # back as part of the second-attempt request after the user enters
    # the 6-digit OTP.
    otp = serializers.CharField(required=False, allow_blank=True, default='')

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

        # ── Risk-based step-up authentication ──
        # Real banks don't ask for 2FA on every transfer — only when
        # the action's risk justifies the friction. Two triggers:
        #   1. Amount > £500
        #   2. Amount > £100 AND recipient is new (no prior completed
        #      transfer between these two accounts)
        # Skip entirely for staff-initiated transfers (tellers acting
        # on behalf) and for users who haven't enabled 2FA at all (we
        # can't enforce what they don't have).
        otp = (attrs.get('otp') or '').strip()
        is_self_transfer = receiver.owner_id == sender.owner_id
        skip_step_up = (
            user.is_staff_role
            or not getattr(user, 'totp_enabled', False)
            or is_self_transfer
        )
        if not skip_step_up:
            amount = attrs['amount']
            high_amount = amount > Decimal('500')
            new_beneficiary = not Transaction.objects.filter(
                sender_account=sender,
                receiver_account=receiver,
                status=Transaction.TransactionStatus.COMPLETED,
            ).exists()
            new_and_meaningful = new_beneficiary and amount > Decimal('100')
            if (high_amount or new_and_meaningful) and not otp:
                # Build a clear reason so the frontend can render the
                # step-up prompt with context: "we need a code because
                # this is a £700 transfer to a new beneficiary".
                reasons = []
                if high_amount:
                    reasons.append(f'amount £{amount} exceeds £500')
                if new_and_meaningful:
                    reasons.append('first-time recipient over £100')
                raise serializers.ValidationError({
                    'otp': 'Two-factor authentication required for this transfer.',
                    'step_up_required': True,
                    'reason': '; '.join(reasons),
                })
            if (high_amount or new_and_meaningful) and otp:
                # Verify the supplied OTP. We accept either a current
                # TOTP code or a single-use backup code (consumed on
                # use, same pattern as login OTP).
                import pyotp
                code = otp.strip()
                valid = False
                if len(code) == 6 and code.isdigit() and user.totp_secret:
                    valid = pyotp.TOTP(user.totp_secret).verify(code, valid_window=1)
                if not valid:
                    codes = list(getattr(user, 'backup_codes', []) or [])
                    if code.upper() in codes:
                        codes.remove(code.upper())
                        user.backup_codes = codes
                        user.save(update_fields=['backup_codes'])
                        valid = True
                if not valid:
                    raise serializers.ValidationError({
                        'otp': 'Invalid two-factor code.',
                        'step_up_required': True,
                    })

        attrs['sender'] = sender
        attrs['receiver'] = receiver
        return attrs

    @db_transaction.atomic
    def create(self, validated_data):
        """Execute the transfer with atomic balance updates and fraud scoring."""
        from fraud.engine import score_transaction
        from fraud.models import FraudAlert
        from compliance.models import AuditLog
        from notifications.models import Notification, notify

        sender = validated_data['sender']
        receiver = validated_data['receiver']
        amount = validated_data['amount']
        user = self.context['request'].user

        # Lock both account rows in deterministic PK order — see
        # lock_accounts_for_transfer for the deadlock-avoidance rationale.
        sender, receiver, _ = lock_accounts_for_transfer(sender, receiver)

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
            # Notify sender of blocked transaction
            notify(
                user=sender.owner,
                notification_type=Notification.NotificationType.FRAUD_BLOCKED,
                severity='critical',
                title='Transaction Blocked for Review',
                message=f'Your £{amount} transfer was flagged (risk score {fraud_result.risk_score}) '
                        f'and is awaiting compliance review.',
                link='/transactions',
                transaction_id=str(txn.id),
                amount=str(amount),
                risk_score=fraud_result.risk_score,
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

            # Notify sender and receiver
            notify(
                user=sender.owner,
                notification_type=Notification.NotificationType.TRANSFER_SENT,
                severity='success',
                title=f'Transfer Sent: £{amount}',
                message=f'Your transfer of £{amount} to ****{receiver.account_number[-4:]} completed.',
                link='/transactions',
                transaction_id=str(txn.id),
                amount=str(amount),
            )
            if receiver.owner != sender.owner:
                notify(
                    user=receiver.owner,
                    notification_type=Notification.NotificationType.TRANSFER_RECEIVED,
                    severity='success',
                    title=f'Payment Received: £{amount}',
                    message=f'You received £{amount} from {sender.owner.get_full_name() or sender.owner.email}.',
                    link='/transactions',
                    transaction_id=str(txn.id),
                    amount=str(amount),
                )

            # Flagged-but-not-blocked notification
            if fraud_result.is_flagged and not fraud_result.should_block:
                notify(
                    user=sender.owner,
                    notification_type=Notification.NotificationType.FRAUD_FLAG,
                    severity='warning',
                    title='Transaction Flagged for Review',
                    message=f'Your £{amount} transfer completed but was flagged '
                            f'(risk score {fraud_result.risk_score}) for compliance review.',
                    link='/transactions',
                    transaction_id=str(txn.id),
                    risk_score=fraud_result.risk_score,
                )

        # Create fraud alerts for each triggered rule. Each alert
        # carries the matching slice of the explanation payload so the
        # compliance UI can render "why this fired" without recomputing.
        if fraud_result.triggered_rules:
            explanations_by_factor = {
                e['factor']: e for e in (fraud_result.explanation or [])
            }
            for fraud_rule, points in fraud_result.triggered_rules:
                # Match on rule name; fall back to a single-entry list
                # if we can't find an explicit explanation (defensive).
                exp_entry = explanations_by_factor.get(
                    fraud_rule.name,
                    explanations_by_factor.get('ML anomaly score'),
                )
                FraudAlert.objects.create(
                    transaction=txn,
                    rule=fraud_rule,
                    score_contribution=points,
                    explanation=fraud_result.explanation if not exp_entry else [exp_entry],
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

        # Budget threshold check — fires BUDGET_WARNING / BUDGET_EXCEEDED
        # notifications when the sender's monthly category budgets cross
        # their thresholds. Safe to call outside the txn.atomic block.
        try:
            from analytics.services import check_budget_alerts
            check_budget_alerts(sender.owner)
        except Exception:  # noqa: BLE001 — never block a completed transfer
            pass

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

        # Notify account owner
        from notifications.models import Notification, notify
        amount = validated_data['amount']
        notify(
            user=account.owner,
            notification_type=Notification.NotificationType.DEPOSIT_RECEIVED,
            severity='success',
            title=f'Deposit Received: £{amount}',
            message=f'£{amount} was deposited into your account ending ****{account.account_number[-4:]}.',
            link='/accounts',
            transaction_id=str(txn.id),
            amount=str(amount),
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


class ScheduledPaymentSerializer(serializers.ModelSerializer):
    """Read/write serializer for scheduled payments."""

    sender_account_number = serializers.CharField(
        source='sender_account.account_number', read_only=True,
    )
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    frequency_display = serializers.CharField(source='get_frequency_display', read_only=True)

    class Meta:
        model = ScheduledPayment
        fields = [
            'id', 'sender_account', 'sender_account_number',
            'receiver_account_number', 'receiver_sort_code', 'nickname',
            'amount', 'currency', 'description',
            'frequency', 'frequency_display',
            'start_date', 'end_date', 'next_run_date', 'last_run_date',
            'runs_completed', 'runs_failed',
            'status', 'status_display',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'sender_account_number', 'next_run_date', 'last_run_date',
            'runs_completed', 'runs_failed', 'status_display', 'frequency_display',
            'created_at', 'updated_at',
        ]

    def validate_amount(self, value):
        if value <= Decimal('0'):
            raise serializers.ValidationError('Amount must be greater than zero.')
        if value > Decimal('50000.00'):
            raise serializers.ValidationError('Single payment limit is £50,000.')
        return value

    def validate(self, attrs):
        user = self.context['request'].user
        sender = attrs.get('sender_account')
        if sender and sender.owner_id != user.id and not user.is_staff_role:
            raise serializers.ValidationError(
                {'sender_account': 'You can only schedule payments from your own accounts.'}
            )
        # Confirm receiver exists
        try:
            BankAccount.objects.get(
                account_number=attrs['receiver_account_number'],
                sort_code=attrs['receiver_sort_code'],
            )
        except BankAccount.DoesNotExist:
            raise serializers.ValidationError(
                {'receiver_account_number': 'Recipient account not found.'}
            )
        return attrs

    def create(self, validated_data):
        validated_data['user'] = self.context['request'].user
        validated_data['next_run_date'] = validated_data['start_date']
        return super().create(validated_data)


class CsvExportRequestSerializer(serializers.Serializer):
    """Accepts the filter params a user wants applied to their export.

    Intentionally narrow — only date bounds for now. Adding more fields
    (account filter, transaction type, etc.) just means extending this
    serializer and updating the filter application in `build_transaction_csv`.
    """
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        start = attrs.get('start')
        end = attrs.get('end')
        if start and end and end < start:
            raise serializers.ValidationError(
                {'end': '`end` must be on or after `start`.'}
            )
        return attrs


class CsvExportStatusSerializer(serializers.ModelSerializer):
    """Read-only serializer for polling an export job's progress."""
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = CsvExport
        fields = [
            'id', 'status', 'filters', 'row_count',
            'created_at', 'started_at', 'completed_at',
            'error_detail', 'download_url',
        ]
        read_only_fields = fields

    def get_download_url(self, obj):
        # Only emit the download URL once the file actually exists —
        # polling clients then know they can issue the GET.
        if obj.status != CsvExport.Status.COMPLETED or not obj.file:
            return None
        request = self.context.get('request')
        path = f'/api/v1/transactions/exports/{obj.id}/download/'
        if request is not None:
            return request.build_absolute_uri(path)
        return path
