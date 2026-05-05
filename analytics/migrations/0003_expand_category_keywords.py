"""Expand spending-category keywords + add categories for generic patterns.

The original seed (migration 0002) covered only specific UK retailer brand
names — "tesco", "starbucks", "netflix" — which catches polished demo data
but misses the actual transaction descriptions our system produces:

  • Cross-team payments     "Team 7 Bank · ····0001", "CorporatePokemon3"
  • Housing transfers       "Rent — flatshare"
  • Auto-savings sweeps     "Auto-save from current"
  • Memo-style transfers    "Gift transfer", "why not"
  • Income/freelance        "Freelance payment"

Without those patterns matched, ~99% of seeded customer activity dumps into
"Uncategorised" on the Wellness page — which renders as one giant grey blob
in the donut chart. This migration:

  1. Adds five new categories tuned to the seed data + real-world patterns
     (Housing, Income, Savings, Transfers, Network Payments).
  2. Appends generic keywords to existing categories so they catch more
     than just specific brand mentions ("Bills" now matches "utility",
     "Dining" matches "lunch"/"dinner", etc.).

Backwards-compat: reverting this migration restores 0002's original
keyword strings and removes the new categories.
"""
from django.db import migrations


# Categories added by this migration. Keywords use comma-separated
# substrings — `SpendingCategory.matches()` does a case-insensitive
# `kw in text` check, so partial matches like "team" → "team 7 bank"
# work as expected.
NEW_CATEGORIES = [
    {
        'name': 'Housing',
        # "rent" alone is too generic — would match "transparent",
        # "current", etc. Anchored with adjacent-word patterns.
        'keywords': 'rent payment,monthly rent,flatshare,landlord,mortgage,lease,letting,tenancy,housing,deposit return',
        'icon': 'home',
        'color': '#A569BD',
    },
    {
        'name': 'Income',
        'keywords': 'salary,wages,payroll,freelance,bonus,paycheck,paycheque,pay,income,refund,reimburse',
        'icon': 'trending-up',
        'color': '#27AE60',
    },
    {
        'name': 'Savings',
        # Catches our own auto-save sweeps + roundup reclaims so they
        # don't pollute the "spending" donut.
        'keywords': 'auto-save,autosave,savings,saving,roundup,round-up,pot,sweep,emergency fund,nest egg',
        'icon': 'piggy-bank',
        'color': '#16A085',
    },
    {
        'name': 'Transfers',
        # Generic person-to-person and memo transfers that don't
        # belong in any other bucket.
        'keywords': 'gift,birthday,present,loan,iou,paypal,transfer to,p2p,personal,split bill',
        'icon': 'arrow-left-right',
        'color': '#5DADE2',
    },
    {
        'name': 'Network Payments',
        # Cross-team payments via the BU payment network — these
        # show up as "Team 7 Bank · ····0001", "CorporatePokemon3",
        # "Runtime Terrors", etc. Substring match on team/bank
        # name fragments.
        'keywords': 'team5,team6,team7,team1,team2,team3,team4,team8,team9,team 1,team 2,team 3,team 4,team 5,team 6,team 7,team 8,team 9,corporate,corporat,gregs,instructor,runtime,bank app,chaseguard',
        'icon': 'network',
        'color': '#5499C7',
    },
]

# Existing categories — append generic keywords on top of the
# original specific brand list. Stored as the FULL replacement
# string to keep migrations idempotent (apply twice → same end
# state). The `EXTRA_KEYWORDS` lookup map is what we add.
EXTRA_KEYWORDS = {
    'Bills & Utilities': (
        'utility,utilities,bill,insurance,subscription,internet,phone,'
        'broadband,electric,electricity,gas,water,heating,council,'
        'rates,tv,licence,license'
    ),
    'Dining': (
        'lunch,dinner,breakfast,brunch,food,drink,meal,snack,bar,pub,'
        'eat,dining,bistro,grill,pizzeria'
    ),
    'Entertainment': (
        'streaming,subscription,music,apple music,youtube,prime video,'
        'hulu,paramount,sky go,now tv,gaming,game,event,ticket'
    ),
    'Groceries': (
        'grocer,groceries,supermarket,shopping,food shop,weekly shop'
    ),
    'Shopping': (
        'shop,store,retail,clothes,clothing,fashion,gift card'
    ),
    'Transport': (
        'transport,commute,travel card,railcard,fare,ticket,car park,'
        'congestion charge,electric vehicle,ev charge'
    ),
    'Health': (
        'health,medical,doctor,clinic,prescription,medicine,wellness,'
        'therapy,counselling,massage,physio'
    ),
    'Travel': (
        'flight,vacation,trip,abroad,international,passport,visa,'
        'booking.com,trivago,kayak'
    ),
}


def add_categories_and_expand(apps, schema_editor):
    SpendingCategory = apps.get_model('analytics', 'SpendingCategory')

    # Add new categories
    for cat in NEW_CATEGORIES:
        SpendingCategory.objects.update_or_create(
            name=cat['name'],
            defaults={
                'keywords': cat['keywords'],
                'icon': cat['icon'],
                'color': cat['color'],
            },
        )

    # Append extra keywords to existing categories. Preserve any
    # custom keywords an operator may have added — only append the
    # delta that isn't already present.
    for name, extra in EXTRA_KEYWORDS.items():
        try:
            cat = SpendingCategory.objects.get(name=name)
        except SpendingCategory.DoesNotExist:
            continue
        existing = {kw.strip().lower() for kw in (cat.keywords or '').split(',') if kw.strip()}
        added = [kw.strip() for kw in extra.split(',') if kw.strip().lower() not in existing]
        if added:
            cat.keywords = (cat.keywords + ',' + ','.join(added)) if cat.keywords else ','.join(added)
            cat.save(update_fields=['keywords', 'updated_at'])


def remove_categories_and_revert(apps, schema_editor):
    SpendingCategory = apps.get_model('analytics', 'SpendingCategory')

    SpendingCategory.objects.filter(
        name__in=[c['name'] for c in NEW_CATEGORIES],
    ).delete()

    # Revert existing categories to their 0002 keyword strings.
    # Pulled verbatim from migration 0002 so a forward-then-backward
    # cycle ends up exactly where 0002 left things.
    ORIGINAL = {
        'Groceries': 'tesco,sainsburys,asda,aldi,lidl,waitrose,morrisons,co-op,iceland,marks,grocery,supermarket',
        'Transport': 'tfl,uber,bolt,taxi,train,bus,rail,oyster,parking,fuel,petrol,shell,bp,esso',
        'Dining': 'restaurant,cafe,coffee,starbucks,costa,pret,mcdonalds,kfc,pizza,nandos,deliveroo,ubereats,justeat,takeaway',
        'Entertainment': 'netflix,spotify,disney,cinema,odeon,vue,theatre,concert,gaming,steam,playstation,xbox',
        'Shopping': 'amazon,ebay,asos,zara,h&m,primark,next,john lewis,argos,boots,superdrug',
        'Bills & Utilities': 'bt,sky,virgin,vodafone,ee,o2,three,british gas,edf,eon,thames water,council tax,tv licence',
        'Health': 'pharmacy,boots,superdrug,nhs,dentist,optician,gym,fitness,pure gym,puregym,virgin active',
        'Travel': 'airline,ryanair,easyjet,ba,british airways,hotel,booking,airbnb,expedia,travel,holiday',
    }
    for name, kws in ORIGINAL.items():
        SpendingCategory.objects.filter(name=name).update(keywords=kws)


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0002_seed_default_categories'),
    ]

    operations = [
        migrations.RunPython(add_categories_and_expand, remove_categories_and_revert),
    ]
