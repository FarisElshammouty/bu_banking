from django.urls import path

from .views import (
    BankSummaryView, CardsSummaryView,
    ReaderStatusView, ProgramCardView, ChargeCardView,
    IssueCardView, MyCardsView, SyncChargesView,
    InventoryView, LinkCardView, UnlinkCardView,
    NetworkBanksView, PayView, CardDetailView, UpdateCardView,
    AnnotateChargeView, DisputeChargeView, ResolveDisputeView,
    VelocityView, DisputesInboxView, InstructorTeamsView,
    RecentEventsView, NetworkEventsView,
)

app_name = 'payment_cards'

# URL ordering note: Django's URL resolver picks the first match, so we
# put the more specific (UUID-suffixed) routes BEFORE catch-alls like
# `cards/`. Today the patterns wouldn't actually collide — `cards/`
# matches an empty trailing segment while `cards/<uuid:...>` requires
# one — but ordering by specificity makes the precedence obvious to
# anyone editing this file later.
urlpatterns = [
    # ── Per-card / per-charge / per-bank routes (specific first) ──
    path('cards/<uuid:card_id>/', CardDetailView.as_view(), name='card-detail'),
    path('cards/<uuid:card_id>/update/', UpdateCardView.as_view(), name='card-update'),
    path('cards/<uuid:card_id>/link/', LinkCardView.as_view(), name='link-card'),
    path('cards/<uuid:card_id>/unlink/', UnlinkCardView.as_view(), name='unlink-card'),

    path('charges/<uuid:charge_id>/note/', AnnotateChargeView.as_view(), name='annotate-charge'),
    path('charges/<uuid:charge_id>/dispute/', DisputeChargeView.as_view(), name='dispute-charge'),
    path('charges/<uuid:charge_id>/resolve-dispute/', ResolveDisputeView.as_view(), name='resolve-dispute'),

    # ── Network / state proxies (read-only) ──
    path('bank/', BankSummaryView.as_view(), name='bank-summary'),
    path('cards/', CardsSummaryView.as_view(), name='cards-summary'),
    path('inventory/', InventoryView.as_view(), name='inventory'),
    path('network/banks/', NetworkBanksView.as_view(), name='network-banks'),
    path('network-events/', NetworkEventsView.as_view(), name='network-events'),
    path('recent-events/', RecentEventsView.as_view(), name='recent-events'),
    path('instructor-teams/', InstructorTeamsView.as_view(), name='instructor-teams'),

    # ── Local NFC terminal proxies ──
    path('reader/', ReaderStatusView.as_view(), name='reader-status'),
    path('program/', ProgramCardView.as_view(), name='program-card-orphan'),
    path('charge/', ChargeCardView.as_view(), name='charge-card'),

    # ── Customer flows ──
    path('issue/', IssueCardView.as_view(), name='issue-card'),
    path('my-cards/', MyCardsView.as_view(), name='my-cards'),
    path('pay/', PayView.as_view(), name='pay'),
    path('sync/', SyncChargesView.as_view(), name='sync-charges'),

    # ── Compliance dashboards ──
    path('disputes/', DisputesInboxView.as_view(), name='disputes-inbox'),
    path('velocity/', VelocityView.as_view(), name='velocity'),
]
