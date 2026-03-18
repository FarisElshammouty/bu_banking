"""
Seed default fraud detection rules.
"""
from django.db import migrations


def seed_rules(apps, schema_editor):
    FraudRule = apps.get_model('fraud', 'FraudRule')

    rules = [
        {
            'name': 'high_amount',
            'description': 'Flags transfers above a configurable amount threshold.',
            'rule_type': 'builtin',
            'parameters': {'threshold': 5000},
            'risk_points': 30,
            'is_blocking': True,
            'priority': 1,
        },
        {
            'name': 'new_beneficiary',
            'description': 'Flags first-ever transfers to an unknown recipient.',
            'rule_type': 'builtin',
            'parameters': {},
            'risk_points': 15,
            'is_blocking': False,
            'priority': 2,
        },
        {
            'name': 'velocity_check',
            'description': 'Flags accounts exceeding a maximum number of transfers within a time window.',
            'rule_type': 'builtin',
            'parameters': {'window_hours': 24, 'max_count': 5},
            'risk_points': 25,
            'is_blocking': True,
            'priority': 3,
        },
        {
            'name': 'odd_hour',
            'description': 'Flags transactions initiated during unusual hours (e.g., 1am-5am).',
            'rule_type': 'builtin',
            'parameters': {'start_hour': 1, 'end_hour': 5},
            'risk_points': 10,
            'is_blocking': False,
            'priority': 4,
        },
        {
            'name': 'round_amount',
            'description': 'Flags suspiciously round amounts above a threshold (structuring pattern).',
            'rule_type': 'builtin',
            'parameters': {'min_amount': 1000},
            'risk_points': 10,
            'is_blocking': False,
            'priority': 5,
        },
        {
            'name': 'ml_anomaly',
            'description': 'Machine learning anomaly detection using Isolation Forest.',
            'rule_type': 'ml',
            'parameters': {'blocking_threshold': 40},
            'risk_points': 50,
            'is_blocking': False,
            'priority': 10,
        },
    ]

    for rule_data in rules:
        FraudRule.objects.get_or_create(name=rule_data['name'], defaults=rule_data)


def reverse_seed(apps, schema_editor):
    FraudRule = apps.get_model('fraud', 'FraudRule')
    FraudRule.objects.filter(
        name__in=['high_amount', 'new_beneficiary', 'velocity_check', 'odd_hour', 'round_amount', 'ml_anomaly']
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('fraud', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_rules, reverse_seed),
    ]
