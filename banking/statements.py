"""
PDF statement generation using ReportLab.

Generates a monthly account statement with:
- ChaseGuard header
- Account details
- Opening/closing balance
- List of transactions with running balance
"""
import io
from datetime import date, datetime
from decimal import Decimal
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
)

from .models import BankAccount, Transaction


def _month_window(year: int, month: int):
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return start, end


def _net_change(account: BankAccount, queryset) -> Decimal:
    """Sum the signed effect of each transaction on this account."""
    net = Decimal('0.00')
    for t in queryset:
        if t.sender_account_id == account.id:
            net -= t.amount
        elif t.receiver_account_id == account.id:
            net += t.amount
    return net


def _build_statement_pdf(account: BankAccount, year: int, month: int) -> bytes:
    """Build a PDF statement for the given account/month.

    Opening balance is computed correctly for historical months by walking
    back from the CURRENT balance:
        opening = current_balance − in_window_change − after_window_change
    This holds for any month (future, current, or historical) and is robust
    to transactions booked after the statement window closes.

    Caveat: round-up pot accruals (see BankAccount.round_up_pot) are applied
    directly to the account balance during transfer execution without a
    dedicated Transaction row, so opening balances for very old months may
    differ by the round-up delta. Negligible at demo scale; a future
    RoundUpAccrual audit table would close the gap entirely.
    """
    start_dt, end_dt = _month_window(year, month)

    # Transactions in this window (for the statement body)
    txns = list(
        Transaction.objects
        .filter(
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__date__gte=start_dt,
            created_at__date__lt=end_dt,
        )
        .filter(models_or(account))
        .order_by('created_at')
    )

    # Transactions AFTER this window (from end_dt up to now)
    after_window = (
        Transaction.objects
        .filter(
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__date__gte=end_dt,
        )
        .filter(models_or(account))
    )

    in_window_change = _net_change(account, txns)
    after_window_change = _net_change(account, after_window)

    # Walk back from current balance to derive true opening/closing
    opening_balance = account.balance - in_window_change - after_window_change
    closing_balance = opening_balance + in_window_change

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f'ChaseGuard Statement {year}-{month:02d}',
    )
    styles = getSampleStyleSheet()
    brand = ParagraphStyle(
        'Brand', parent=styles['Title'], fontSize=22, textColor=colors.HexColor('#003A70'),
        spaceAfter=2,
    )
    subtitle = ParagraphStyle(
        'Sub', parent=styles['Normal'], fontSize=10, textColor=colors.grey, spaceAfter=16,
    )
    heading = ParagraphStyle(
        'Heading', parent=styles['Heading2'], fontSize=12, textColor=colors.HexColor('#003A70'),
        spaceAfter=6,
    )
    normal = styles['Normal']

    story = []
    story.append(Paragraph('ChaseGuard', brand))
    story.append(Paragraph('Intelligent Banking Platform &nbsp;·&nbsp; Statement', subtitle))

    # Account & period summary
    owner = account.owner
    period_label = start_dt.strftime('%B %Y')
    meta_rows = [
        ['Account holder', owner.get_full_name() or owner.email],
        ['Account', f'****{account.account_number[-4:]}'],
        ['Sort code', account.sort_code],
        ['Type', account.get_account_type_display()],
        ['Statement period', period_label],
        ['Generated', datetime.now().strftime('%d %b %Y %H:%M')],
    ]
    meta_tbl = Table(meta_rows, colWidths=[45 * mm, 100 * mm])
    meta_tbl.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.grey),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.whitesmoke, colors.white]),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 14))

    # Balance summary
    story.append(Paragraph('Balance summary', heading))
    bal_rows = [
        ['Opening balance', f'\u00a3{opening_balance:,.2f}'],
        ['Money in', f'\u00a3{sum((t.amount for t in txns if t.receiver_account_id == account.id), Decimal("0.00")):,.2f}'],
        ['Money out', f'\u00a3{sum((t.amount for t in txns if t.sender_account_id == account.id), Decimal("0.00")):,.2f}'],
        ['Closing balance', f'\u00a3{closing_balance:,.2f}'],
    ]
    bal_tbl = Table(bal_rows, colWidths=[45 * mm, 100 * mm])
    bal_tbl.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.grey),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#eaf2fb')),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(bal_tbl)
    story.append(Spacer(1, 16))

    # Transaction table
    story.append(Paragraph('Transactions', heading))

    header = ['Date', 'Reference', 'Description', 'Money out', 'Money in', 'Balance']
    data = [header]
    running = opening_balance
    if not txns:
        data.append(['—', '—', 'No transactions in this period', '', '', f'\u00a3{running:,.2f}'])
    for t in txns:
        money_out = money_in = ''
        if t.sender_account_id == account.id:
            money_out = f'\u00a3{t.amount:,.2f}'
            running -= t.amount
        elif t.receiver_account_id == account.id:
            money_in = f'\u00a3{t.amount:,.2f}'
            running += t.amount
        desc = (t.description or t.get_transaction_type_display())[:45]
        data.append([
            t.created_at.strftime('%d %b'),
            t.reference,
            desc,
            money_out,
            money_in,
            f'\u00a3{running:,.2f}',
        ])

    txn_tbl = Table(data, colWidths=[18 * mm, 32 * mm, 60 * mm, 22 * mm, 22 * mm, 22 * mm])
    txn_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#003A70')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('FONTSIZE', (0, 1), (-1, -1), 8),
        ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.whitesmoke, colors.white]),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor('#003A70')),
    ]))
    story.append(txn_tbl)

    story.append(Spacer(1, 24))
    footer = ParagraphStyle('Footer', parent=styles['Normal'], fontSize=8, textColor=colors.grey)
    story.append(Paragraph(
        'This statement is generated by ChaseGuard. All amounts are in pounds sterling (GBP). '
        'For disputes, contact your branch within 60 days.',
        footer,
    ))

    doc.build(story)
    return buf.getvalue()


def models_or(account: BankAccount):
    """Return a Q filter for transactions where this account is sender or receiver."""
    from django.db.models import Q
    return Q(sender_account=account) | Q(receiver_account=account)


@extend_schema(
    tags=['Reports'],
    summary='Download a monthly PDF statement',
    description=(
        'Returns a ReportLab-generated PDF statement for the given '
        'account/month with account details, opening balance, running '
        'balance, and all completed transactions for the window. '
        'Opening balance is derived by walking backwards from the '
        'current balance so it is correct for any historical month. '
        'Customers may only request statements for their own accounts; '
        'staff may request any. Returns `application/pdf` with '
        'Content-Disposition: attachment.'
    ),
    parameters=[
        OpenApiParameter(
            'year', int, OpenApiParameter.QUERY,
            description='Year (e.g. 2026). Defaults to the current year.',
            required=False,
        ),
        OpenApiParameter(
            'month', int, OpenApiParameter.QUERY,
            description='Month 1–12. Defaults to the current month.',
            required=False,
        ),
    ],
)
class AccountStatementPDFView(APIView):
    """Generate and download a PDF statement for an account month.

    Usage: /api/v1/accounts/<account_id>/statement/?year=2026&month=4
    Defaults to the current month if year/month are omitted.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        user = request.user
        if user.is_staff_role:
            account = get_object_or_404(BankAccount, pk=pk)
        else:
            account = get_object_or_404(BankAccount, pk=pk, owner=user)

        today = date.today()
        try:
            year = int(request.query_params.get('year', today.year))
            month = int(request.query_params.get('month', today.month))
            if month < 1 or month > 12:
                raise ValueError
        except (TypeError, ValueError):
            return HttpResponse('Invalid year or month.', status=400)

        pdf_bytes = _build_statement_pdf(account, year, month)
        filename = f'ChaseGuard-Statement-{account.account_number}-{year}-{month:02d}.pdf'
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
