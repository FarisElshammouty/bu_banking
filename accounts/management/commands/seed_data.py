"""
Management command to seed the database with demo data.
Creates users for each role, bank accounts, and sample transactions.
Usage: python manage.py seed_data
"""
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from banking.models import BankAccount, Transaction, Beneficiary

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

        self.stdout.write(self.style.SUCCESS(
            '\nSeed data created successfully!\n'
            '\nDemo Credentials:\n'
            '  Admin:      admin@chaseguard.co.uk / Admin123!\n'
            '  Compliance: compliance@chaseguard.co.uk / Compliance123!\n'
            '  Teller:     teller@chaseguard.co.uk / Teller123!\n'
            '  Customer 1: alice@example.com / Customer123!\n'
            '  Customer 2: bob@example.com / Customer123!\n'
        ))
