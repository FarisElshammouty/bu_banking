"""
Management command to seed the database with demo data.
Creates users for each role, bank accounts, and sample transactions.
Usage: python manage.py seed_data
"""
from datetime import date, timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from banking.models import BankAccount, Transaction, Beneficiary, ScheduledPayment

User = get_user_model()


class Command(BaseCommand):
    help = 'Seeds the database with demo data for all four roles'

    def handle(self, *args, **options):
        self.stdout.write('Seeding database...\n')

        # ── Create Users ──
        admin_user, _ = User.objects.get_or_create(
            email='admin@chaseguard.co.uk',
            defaults={
                'username': 'admin',
                'first_name': 'System',
                'last_name': 'Admin',
                'role': User.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
                'is_verified': True,
            }
        )
        admin_user.set_password('Admin123!')
        admin_user.save()
        self.stdout.write(f'  Admin: {admin_user.email}')

        compliance_user, _ = User.objects.get_or_create(
            email='compliance@chaseguard.co.uk',
            defaults={
                'username': 'compliance_officer',
                'first_name': 'Sarah',
                'last_name': 'Chen',
                'role': User.Role.COMPLIANCE,
                'is_verified': True,
            }
        )
        compliance_user.set_password('Compliance123!')
        compliance_user.save()
        self.stdout.write(f'  Compliance: {compliance_user.email}')

        teller_user, _ = User.objects.get_or_create(
            email='teller@chaseguard.co.uk',
            defaults={
                'username': 'teller',
                'first_name': 'James',
                'last_name': 'Wilson',
                'role': User.Role.TELLER,
                'is_verified': True,
            }
        )
        teller_user.set_password('Teller123!')
        teller_user.save()
        self.stdout.write(f'  Teller: {teller_user.email}')

        customer1, _ = User.objects.get_or_create(
            email='alice@example.com',
            defaults={
                'username': 'alice',
                'first_name': 'Alice',
                'last_name': 'Johnson',
                'role': User.Role.CUSTOMER,
                'phone_number': '07700900001',
                'address_line_1': '42 High Street',
                'city': 'Bournemouth',
                'postcode': 'BH1 1AA',
                'is_verified': True,
            }
        )
        customer1.set_password('Customer123!')
        customer1.save()
        self.stdout.write(f'  Customer 1: {customer1.email}')

        customer2, _ = User.objects.get_or_create(
            email='bob@example.com',
            defaults={
                'username': 'bob',
                'first_name': 'Bob',
                'last_name': 'Smith',
                'role': User.Role.CUSTOMER,
                'phone_number': '07700900002',
                'address_line_1': '15 Castle Lane',
                'city': 'Bournemouth',
                'postcode': 'BH9 3LT',
                'is_verified': True,
            }
        )
        customer2.set_password('Customer123!')
        customer2.save()
        self.stdout.write(f'  Customer 2: {customer2.email}')

        # ── Create Bank Accounts ──
        alice_current, _ = BankAccount.objects.get_or_create(
            owner=customer1,
            account_type=BankAccount.AccountType.CURRENT,
            defaults={
                'balance': Decimal('5250.00'),
                'sort_code': '12-34-56',
            }
        )
        self.stdout.write(f'  Alice current: {alice_current.account_number} (£{alice_current.balance})')

        alice_savings, _ = BankAccount.objects.get_or_create(
            owner=customer1,
            account_type=BankAccount.AccountType.SAVINGS,
            defaults={
                'balance': Decimal('12800.00'),
                'sort_code': '12-34-56',
            }
        )
        self.stdout.write(f'  Alice savings: {alice_savings.account_number} (£{alice_savings.balance})')

        bob_current, _ = BankAccount.objects.get_or_create(
            owner=customer2,
            account_type=BankAccount.AccountType.CURRENT,
            defaults={
                'balance': Decimal('3100.50'),
                'sort_code': '12-34-57',
            }
        )
        self.stdout.write(f'  Bob current: {bob_current.account_number} (£{bob_current.balance})')

        # ── Customers 3-10 ──
        # Eight more customers so we have one per NFC card on the
        # payment network (10 cards = 10 customers, 1:1). Each gets a
        # single current account with a small starter balance — the
        # teller can top it up further during the demo. The admin can
        # then link card #N to customer #N via the Payment Cards page.
        EXTRA_CUSTOMERS = [
            ('charlie', 'Charlie',  'Wong',     '07700900003', '15 Lansdowne Road',  'BH1 1RT', '350.00'),
            ('dave',    'Dave',     'Patel',    '07700900004', '28 Old Christchurch','BH1 1JE', '780.00'),
            ('eve',     'Eve',      'Reynolds', '07700900005', '7 Bath Road',        'BH1 2EN', '1240.00'),
            ('frank',   'Frank',    'Mueller',  '07700900006', '92 Charminster Rd',  'BH8 8UH', '95.00'),
            ('grace',   'Grace',    'Okafor',   '07700900007', '11 Cavendish Place', 'BH1 1RJ', '2100.00'),
            ('henry',   'Henry',    'Tanaka',   '07700900008', '54 Westover Road',   'BH1 2BU', '430.00'),
            ('iris',    'Iris',     'Novak',    '07700900009', '3 Boscombe Spa Rd',  'BH5 1AY', '1875.50'),
            ('amr',     'Amr',      'Nader',    '07700900010', '21 Wimborne Road',   'BH2 6NJ', '600.00'),
        ]
        extra_customers = []
        for username, first, last, phone, addr, postcode, bal in EXTRA_CUSTOMERS:
            user, _ = User.objects.get_or_create(
                email=f'{username}@example.com',
                defaults={
                    'username': username,
                    'first_name': first,
                    'last_name': last,
                    'role': User.Role.CUSTOMER,
                    'phone_number': phone,
                    'address_line_1': addr,
                    'city': 'Bournemouth',
                    'postcode': postcode,
                    'is_verified': True,
                },
            )
            user.set_password('Customer123!')
            user.save()
            account, _ = BankAccount.objects.get_or_create(
                owner=user,
                account_type=BankAccount.AccountType.CURRENT,
                defaults={
                    'balance': Decimal(bal),
                    # Spread sort codes a bit so the demo doesn't look
                    # like a single branch.
                    'sort_code': '12-34-58',
                },
            )
            extra_customers.append((user, account))
            self.stdout.write(f'  {first} {last}: {account.account_number} (£{account.balance})')

        # ── Create Sample Transactions ──
        txns = [
            ('Rent payment', alice_current, bob_current, '750.00', 'completed'),
            ('Monthly savings', alice_current, alice_savings, '500.00', 'completed'),
            ('Freelance payment', bob_current, alice_current, '1200.00', 'completed'),
            ('Utilities', alice_current, bob_current, '145.80', 'completed'),
            ('Gift transfer', bob_current, alice_current, '50.00', 'completed'),
        ]

        for desc, sender, receiver, amount, txn_status in txns:
            Transaction.objects.get_or_create(
                description=desc,
                sender_account=sender,
                defaults={
                    'receiver_account': receiver,
                    'transaction_type': Transaction.TransactionType.TRANSFER,
                    'amount': Decimal(amount),
                    'status': txn_status,
                    'initiated_by': sender.owner,
                }
            )

        # ── Seed monthly recurring charges so the subscription detector
        # has something to find. The detector clusters by (merchant text
        # before the first digit, amount ±£0.50) and needs ≥3 occurrences
        # with ~30-day spacing within the last 180 days. We create 5
        # charges per merchant going back from today at 30-day intervals
        # so detection is reliable. Balances aren't decremented (matches
        # the existing seed pattern — these are historical snapshots).
        from django.utils import timezone as _tz
        now_ts = _tz.now()
        recurring_subs = [
            ('Netflix', '10.99', 5),
            ('Spotify Premium', '4.99', 5),
            ('PureGym', '24.99', 5),
            ('Vodafone Mobile', '18.50', 4),
        ]
        for merchant, amount, occurrences in recurring_subs:
            for i in range(occurrences):
                # 0 = ~2 days ago (most recent), then -32, -62, -92, -122 days back.
                # Spacing of 30 days ±2 jitter so it looks more natural.
                jitter_days = (i * 30) + 2 + (i % 3)
                txn_time = now_ts - timedelta(days=jitter_days)
                # get_or_create keyed on (sender, description, amount,
                # day-bucket) so re-running seed_data is idempotent.
                day_bucket = txn_time.date().isoformat()
                txn, created = Transaction.objects.get_or_create(
                    sender_account=alice_current,
                    description=f'{merchant} {day_bucket}',
                    amount=Decimal(amount),
                    defaults={
                        'receiver_account': None,
                        'transaction_type': Transaction.TransactionType.PAYMENT,
                        'status': 'completed',
                        'initiated_by': alice_current.owner,
                    },
                )
                if created:
                    # Backdate created_at — auto_now_add ignored the
                    # value passed to create(). .update() bypasses it.
                    Transaction.objects.filter(pk=txn.pk).update(
                        created_at=txn_time,
                    )

        # ── Create Beneficiaries ──
        Beneficiary.objects.get_or_create(
            user=customer1,
            account_number=bob_current.account_number,
            sort_code=bob_current.sort_code,
            defaults={'name': 'Bob Smith'}
        )

        Beneficiary.objects.get_or_create(
            user=customer2,
            account_number=alice_current.account_number,
            sort_code=alice_current.sort_code,
            defaults={'name': 'Alice Johnson'}
        )

        # ── Create Scheduled Payments (demo) ──
        today = date.today()
        ScheduledPayment.objects.get_or_create(
            user=customer1,
            sender_account=alice_current,
            receiver_account_number=bob_current.account_number,
            receiver_sort_code=bob_current.sort_code,
            nickname='Monthly rent to Bob',
            defaults={
                'amount': Decimal('750.00'),
                'description': 'Rent — flatshare',
                'frequency': ScheduledPayment.Frequency.MONTHLY,
                'start_date': today,
                'next_run_date': today + timedelta(days=5),
                'status': ScheduledPayment.Status.ACTIVE,
            },
        )
        ScheduledPayment.objects.get_or_create(
            user=customer1,
            sender_account=alice_current,
            receiver_account_number=alice_savings.account_number,
            receiver_sort_code=alice_savings.sort_code,
            nickname='Weekly savings sweep',
            defaults={
                'amount': Decimal('100.00'),
                'description': 'Auto-save from current',
                'frequency': ScheduledPayment.Frequency.WEEKLY,
                'start_date': today,
                'next_run_date': today + timedelta(days=2),
                'status': ScheduledPayment.Status.ACTIVE,
            },
        )
        self.stdout.write('  Scheduled payments: 2 created for Alice')

        # ── Create Sample Budgets (demo) ──
        try:
            from analytics.models import Budget, SpendingCategory, SavingsGoal

            month_start = today.replace(day=1)
            groceries = SpendingCategory.objects.filter(name='Groceries').first()
            dining = SpendingCategory.objects.filter(name='Dining').first()
            if groceries:
                Budget.objects.get_or_create(
                    user=customer1,
                    category=groceries,
                    month=month_start,
                    defaults={'amount': Decimal('300.00')},
                )
            if dining:
                Budget.objects.get_or_create(
                    user=customer1,
                    category=dining,
                    month=month_start,
                    defaults={'amount': Decimal('150.00')},
                )

            SavingsGoal.objects.get_or_create(
                user=customer1,
                name='Emergency Fund',
                defaults={
                    'target_amount': Decimal('5000.00'),
                    'current_amount': Decimal('1250.00'),
                    'target_date': today + timedelta(days=365),
                    'linked_account': alice_savings,
                    'icon': 'shield',
                },
            )
            SavingsGoal.objects.get_or_create(
                user=customer1,
                name='Summer Holiday',
                defaults={
                    'target_amount': Decimal('2000.00'),
                    'current_amount': Decimal('800.00'),
                    'target_date': today + timedelta(days=180),
                    'linked_account': alice_savings,
                    'icon': 'plane',
                },
            )
            self.stdout.write('  Budgets + savings goals: created for Alice')
        except Exception as e:
            self.stdout.write(self.style.WARNING(
                f'  Skipped analytics seed ({e})'
            ))

        # ── Create Sample Notifications (demo) ──
        try:
            from notifications.models import Notification, notify
            # Only seed if none exist for Alice (keep command idempotent)
            if not Notification.objects.filter(user=customer1).exists():
                notify(
                    user=customer1,
                    notification_type=Notification.NotificationType.TRANSFER_RECEIVED,
                    severity='success',
                    title='Payment Received: £1,200',
                    message='You received £1,200 from Bob Smith (Freelance payment).',
                    link='/transactions',
                    amount='1200.00',
                )
                notify(
                    user=customer1,
                    notification_type=Notification.NotificationType.ROUNDUP_ACCRUED,
                    severity='info',
                    title='Round-up pot hit £25',
                    message='Your spare-change savings keep growing. Nice work.',
                    link='/accounts',
                )
                notify(
                    user=customer1,
                    notification_type=Notification.NotificationType.SECURITY,
                    severity='warning',
                    title='New device signed in',
                    message='We noticed a login from a new device. If this was not you, secure your account.',
                    link='/settings/security',
                )
                notify(
                    user=customer1,
                    notification_type=Notification.NotificationType.BUDGET_WARNING,
                    severity='warning',
                    title='Budget Warning: Dining',
                    message='You are at 85% of your £150 Dining budget this month.',
                    link='/wellness',
                )
            if not Notification.objects.filter(user=customer2).exists():
                notify(
                    user=customer2,
                    notification_type=Notification.NotificationType.TRANSFER_SENT,
                    severity='success',
                    title='Transfer Sent: £50',
                    message='Your £50 gift transfer to Alice completed.',
                    link='/transactions',
                )
                notify(
                    user=customer2,
                    notification_type=Notification.NotificationType.SYSTEM,
                    severity='info',
                    title='Welcome to ChaseGuard',
                    message='Your account is fully verified. Explore savings, budgets, and goals.',
                    link='/',
                )
            self.stdout.write('  Notifications: seeded for Alice and Bob')
        except Exception as e:
            self.stdout.write(self.style.WARNING(
                f'  Skipped notifications seed ({e})'
            ))

        self.stdout.write(self.style.SUCCESS(
            '\nSeed data created successfully!\n'
            '\nDemo Credentials:\n'
            '  Admin:      admin@chaseguard.co.uk / Admin123!\n'
            '  Compliance: compliance@chaseguard.co.uk / Compliance123!\n'
            '  Teller:     teller@chaseguard.co.uk / Teller123!\n'
            '\n'
            '  10 Customers (all use password Customer123!):\n'
            '    1. alice@example.com    (Alice Johnson)\n'
            '    2. bob@example.com      (Bob Smith)\n'
            '    3. charlie@example.com  (Charlie Wong)\n'
            '    4. dave@example.com     (Dave Patel)\n'
            '    5. eve@example.com      (Eve Reynolds)\n'
            '    6. frank@example.com    (Frank Mueller)\n'
            '    7. grace@example.com    (Grace Okafor)\n'
            '    8. henry@example.com    (Henry Tanaka)\n'
            '    9. iris@example.com     (Iris Novak)\n'
            '   10. amr@example.com      (Amr Nader)\n'
        ))
