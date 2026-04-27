"""Seed default spending categories."""
from django.db import migrations


DEFAULT_CATEGORIES = [
    {
        'name': 'Groceries',
        'keywords': 'tesco,sainsburys,asda,aldi,lidl,waitrose,morrisons,co-op,iceland,marks,grocery,supermarket',
        'icon': 'shopping-cart',
        'color': '#2ECC71',
    },
    {
        'name': 'Transport',
        'keywords': 'tfl,uber,bolt,taxi,train,bus,rail,oyster,parking,fuel,petrol,shell,bp,esso',
        'icon': 'car',
        'color': '#3498DB',
    },
    {
        'name': 'Dining',
        'keywords': 'restaurant,cafe,coffee,starbucks,costa,pret,mcdonalds,kfc,pizza,nandos,deliveroo,ubereats,justeat,takeaway',
        'icon': 'utensils',
        'color': '#E67E22',
    },
    {
        'name': 'Entertainment',
        'keywords': 'netflix,spotify,disney,cinema,odeon,vue,theatre,concert,gaming,steam,playstation,xbox',
        'icon': 'film',
        'color': '#9B59B6',
    },
    {
        'name': 'Shopping',
        'keywords': 'amazon,ebay,asos,zara,h&m,primark,next,john lewis,argos,boots,superdrug',
        'icon': 'shopping-bag',
        'color': '#F39C12',
    },
    {
        'name': 'Bills & Utilities',
        'keywords': 'bt,sky,virgin,vodafone,ee,o2,three,british gas,edf,eon,thames water,council tax,tv licence',
        'icon': 'file-text',
        'color': '#E74C3C',
    },
    {
        'name': 'Health',
        'keywords': 'pharmacy,boots,superdrug,nhs,dentist,optician,gym,fitness,pure gym,puregym,virgin active',
        'icon': 'heart',
        'color': '#E84393',
    },
    {
        'name': 'Travel',
        'keywords': 'airline,ryanair,easyjet,ba,british airways,hotel,booking,airbnb,expedia,travel,holiday',
        'icon': 'plane',
        'color': '#1ABC9C',
    },
    {
        'name': 'Other',
        'keywords': '',
        'icon': 'more-horizontal',
        'color': '#95A5A6',
    },
]


def seed_categories(apps, schema_editor):
    SpendingCategory = apps.get_model('analytics', 'SpendingCategory')
    for cat in DEFAULT_CATEGORIES:
        SpendingCategory.objects.get_or_create(
            name=cat['name'],
            defaults={
                'keywords': cat['keywords'],
                'icon': cat['icon'],
                'color': cat['color'],
            },
        )


def unseed_categories(apps, schema_editor):
    SpendingCategory = apps.get_model('analytics', 'SpendingCategory')
    SpendingCategory.objects.filter(
        name__in=[c['name'] for c in DEFAULT_CATEGORIES]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_categories, unseed_categories),
    ]
