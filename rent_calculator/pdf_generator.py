"""
PDF Receipt & Invoice Generator with Payment QR Code.
Uses ReportLab and QRCode to generate branded, itemized payment statements for flatmates.
"""

import io
from decimal import Decimal
from typing import Optional, List, Dict
import qrcode
from PIL import Image as PILImage

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    KeepTogether,
    HRFlowable,
)

from rent_calculator.models import MemberShareBreakdown, BillingPeriod, SettlementTransaction, to_decimal
from rent_calculator.engine import CalculationResult
from rent_calculator.exporters import format_currency


def generate_payment_qr_code(
    payee_name: str,
    amount: Decimal,
    currency_symbol: str = "$",
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
    note: str = "Rent and Utilities"
) -> io.BytesIO:
    """
    Generates a high-resolution QR code image in memory.
    Supports UPI deep-link, PayPal.me link, or standard payment reference text.
    """
    if upi_id:
        # UPI Payment Link standard URI
        clean_note = note.replace(" ", "+")
        qr_data = f"upi://pay?pa={upi_id}&pn={payee_name}&am={amount:.2f}&cu=INR&tn={clean_note}"
    elif paypal_handle:
        # PayPal.me link
        qr_data = f"https://paypal.me/{paypal_handle}/{amount:.2f}"
    else:
        # Standard payment instruction text
        qr_data = f"Payment to {payee_name}\nAmount: {currency_symbol}{amount:.2f}\nNote: {note}"

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1e3c72", back_color="white")

    img_buffer = io.BytesIO()
    img.save(img_buffer, format="PNG")
    img_buffer.seek(0)
    return img_buffer


def generate_tenant_invoice_pdf(
    result: CalculationResult,
    tenant_id: str,
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
    company_or_apt_name: str = "Co-Living Flat",
) -> bytes:
    """
    Generates a professional, branded single-page PDF invoice for a specific tenant,
    complete with itemized breakdown and a dynamic payment QR code.
    """
    breakdown = result.member_breakdowns.get(tenant_id)
    if not breakdown:
        raise ValueError(f"Tenant ID '{tenant_id}' not found in calculation results.")

    bp = result.billing_period
    sym = bp.currency_symbol

    # Find who this tenant needs to pay (from settlement transactions)
    matching_txs = [tx for tx in result.settlement_transactions if tx.from_tenant_id == tenant_id]
    payee_name = matching_txs[0].to_tenant_name if matching_txs else "Flat Manager"
    payee_id = matching_txs[0].to_tenant_id if matching_txs else None

    # Determine amount due
    amount_due = max(Decimal("0.00"), -breakdown.net_balance)

    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=35,
        bottomMargin=35
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#1e3c72"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "Subtitle",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#555555"),
    )
    header_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=13,
        leading=16,
        textColor=colors.HexColor("#1e3c72"),
        spaceBefore=12,
        spaceAfter=6,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#333333"),
    )
    cell_bold = ParagraphStyle(
        "CellBold",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#1e3c72"),
    )
    total_style = ParagraphStyle(
        "TotalCell",
        parent=styles["Normal"],
        fontSize=11,
        leading=14,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#d9534f") if breakdown.net_balance < 0 else colors.HexColor("#2e7d32"),
    )

    story = []

    # 1. Header & Title
    header_table_data = [
        [
            Paragraph(f"<b>{company_or_apt_name}</b><br/>Shared Living Expense Invoice", title_style),
            Paragraph(
                f"<b>Statement Period:</b> {bp.period_name}<br/>"
                f"<b>Total Days:</b> {bp.total_days} days<br/>"
                f"<b>Invoice Status:</b> {'PENDING PAYMENT' if breakdown.net_balance < 0 else 'SETTLED / CREDITOR'}",
                subtitle_style
            )
        ]
    ]
    t_header = Table(header_table_data, colWidths=[330, 200])
    t_header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
    ]))
    story.append(t_header)
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1e3c72"), spaceAfter=12))

    # 2. Tenant Details Card
    tenant_info_data = [
        [
            Paragraph(f"<b>Billed To:</b> {breakdown.tenant_name}", cell_style),
            Paragraph(f"<b>Room:</b> {breakdown.room_name or 'N/A'}", cell_style),
            Paragraph(f"<b>Days Stayed:</b> {breakdown.days_stayed} / {bp.total_days}", cell_style)
        ]
    ]
    t_info = Table(tenant_info_data, colWidths=[200, 180, 150])
    t_info.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#f4f6f9")),
        ('PADDING', (0, 0), (-1, -1), 8),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#d0d7de")),
    ]))
    story.append(t_info)
    story.append(Spacer(1, 10))

    # 3. Itemized Charges Table
    story.append(Paragraph("Itemized Expense Breakdown", header_style))

    table_data = [
        [
            Paragraph("<b>Category / Description</b>", cell_bold),
            Paragraph("<b>Split Basis</b>", cell_bold),
            Paragraph("<b>Your Share</b>", cell_bold)
        ],
        [
            Paragraph("Base Rent", cell_style),
            Paragraph(f"{bp.rent_split_method.value.replace('_', ' ').title()}", cell_style),
            Paragraph(format_currency(breakdown.base_rent_share, sym), cell_style)
        ]
    ]

    # Utilities
    for u_name, share in breakdown.utilities_shares.items():
        table_data.append([
            Paragraph(f"Utility: {u_name}", cell_style),
            Paragraph("Shared / Prorated", cell_style),
            Paragraph(format_currency(share, sym), cell_style)
        ])

    # Shared Expenses
    for e_name, share in breakdown.shared_expenses_shares.items():
        table_data.append([
            Paragraph(f"Expense: {e_name}", cell_style),
            Paragraph("Shared Expense", cell_style),
            Paragraph(format_currency(share, sym), cell_style)
        ])

    # Subtotals
    table_data.append([
        Paragraph("<b>Total Monthly Liability</b>", cell_bold),
        Paragraph("", cell_style),
        Paragraph(f"<b>{format_currency(breakdown.total_owed, sym)}</b>", cell_bold)
    ])
    table_data.append([
        Paragraph("Less: Payments Made Upfront (Credits)", cell_style),
        Paragraph("Direct payment", cell_style),
        Paragraph(f"- {format_currency(breakdown.total_paid, sym)}", cell_style)
    ])
    
    # Net Balance Row
    status_label = "NET AMOUNT TO PAY" if breakdown.net_balance < 0 else "NET AMOUNT TO RECEIVE"
    net_display = format_currency(abs(breakdown.net_balance), sym)
    table_data.append([
        Paragraph(f"<b>{status_label}</b>", total_style),
        Paragraph("", cell_style),
        Paragraph(f"<b>{net_display}</b>", total_style)
    ])

    t_breakdown = Table(table_data, colWidths=[270, 140, 120])
    t_breakdown.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
        ('ALIGN', (2, 0), (2, -1), 'RIGHT'),
        ('PADDING', (0, 0), (-1, -1), 5),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#f8f9fa")),
        ('LINEBELOW', (0, -1), (-1, -1), 1.5, colors.HexColor("#1e3c72")),
    ]))
    story.append(t_breakdown)
    story.append(Spacer(1, 14))

    # 4. QR Code & Settlement Instructions
    if breakdown.net_balance < Decimal("0.00"):
        qr_stream = generate_payment_qr_code(
            payee_name=payee_name,
            amount=amount_due,
            currency_symbol=sym,
            upi_id=upi_id,
            paypal_handle=paypal_handle,
            note=f"Rent share {breakdown.tenant_name}"
        )
        qr_img = Image(qr_stream, width=95, height=95)

        settlement_info = [
            f"<b>Payment Instructions:</b>",
            f"Please transfer <b>{format_currency(amount_due, sym)}</b> to <b>{payee_name}</b>.",
            f"Settlement: Direct transfer for {bp.period_name} shared apartment expenses.",
        ]
        if upi_id:
            settlement_info.append(f"UPI ID: <b>{upi_id}</b>")
        if paypal_handle:
            settlement_info.append(f"PayPal: <b>paypal.me/{paypal_handle}</b>")
        
        settle_text = "<br/>".join(settlement_info)

        qr_table_data = [
            [
                qr_img,
                Paragraph(settle_text, cell_style)
            ]
        ]
        t_qr = Table(qr_table_data, colWidths=[110, 420])
        t_qr.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#eef2f7")),
            ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#1e3c72")),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        story.append(Paragraph("Scan & Pay with QR Code", header_style))
        story.append(t_qr)
    else:
        # Creditor notification
        creditor_box = [
            [Paragraph(
                f"<b>Congratulations!</b> You paid {format_currency(breakdown.total_paid, sym)} in upfront expenses. "
                f"You do not owe anything. You will receive <b>{format_currency(breakdown.net_balance, sym)}</b> "
                f"from your flatmates during monthly settlement.",
                cell_style
            )]
        ]
        t_cred = Table(creditor_box, colWidths=[530])
        t_cred.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#e8f5e9")),
            ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#2e7d32")),
            ('PADDING', (0, 0), (-1, -1), 10),
        ]))
        story.append(Spacer(1, 10))
        story.append(t_cred)

    # 5. Footer
    story.append(Spacer(1, 20))
    story.append(Paragraph(
        "Thank you for being a great flatmate! • Generated accurately with Rent Calculator",
        subtitle_style
    ))

    doc.build(story)
    pdf_buffer.seek(0)
    return pdf_buffer.getvalue()


def generate_all_invoices_pdf(
    result: CalculationResult,
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
    company_or_apt_name: str = "Co-Living Flat",
) -> Dict[str, bytes]:
    """Generates a mapping of tenant_id -> PDF bytes for each tenant in the result."""
    invoices: Dict[str, bytes] = {}
    for tid in result.member_breakdowns:
        invoices[tid] = generate_tenant_invoice_pdf(
            result=result,
            tenant_id=tid,
            upi_id=upi_id,
            paypal_handle=paypal_handle,
            company_or_apt_name=company_or_apt_name
        )
    return invoices
