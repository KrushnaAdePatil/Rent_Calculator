"""
Automated Payment Reminders System.
Generates one-click WhatsApp message links, payment deep-links (UPI, PayPal, Venmo),
and customizable HTML/plain-text email templates with PDF attachment support.
"""

import urllib.parse
from decimal import Decimal
from typing import Optional, Dict, Any, List
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication

from rent_calculator.engine import CalculationResult
from rent_calculator.exporters import format_currency


def generate_whatsapp_reminder_link(
    tenant_name: str,
    amount_due: Decimal,
    payee_name: str,
    period_name: str,
    currency_symbol: str = "$",
    phone_number: Optional[str] = None,
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
) -> str:
    """
    Generates a pre-filled WhatsApp click-to-chat URL:
    https://wa.me/<phone>?text=<encoded_message>
    """
    msg_lines = [
        f"👋 Hi {tenant_name}!",
        f"Here is your expense share for *{period_name}*:",
        f"💰 *Amount Due:* {format_currency(amount_due, currency_symbol)}",
        f"👤 *Please pay to:* {payee_name}",
    ]

    if upi_id:
        msg_lines.append(f"📲 *UPI ID:* {upi_id}")
    if paypal_handle:
        msg_lines.append(f"🌐 *PayPal:* https://paypal.me/{paypal_handle}/{amount_due:.2f}")

    msg_lines.append("\n_Thank you! Let me know once transferred._")
    full_text = "\n".join(msg_lines)
    encoded = urllib.parse.quote(full_text)

    clean_phone = ""
    if phone_number:
        clean_phone = "".join(filter(str.isdigit, phone_number))

    if clean_phone:
        return f"https://wa.me/{clean_phone}?text={encoded}"
    return f"https://api.whatsapp.com/send?text={encoded}"


def generate_payment_links(
    amount: Decimal,
    payee_name: str,
    currency_symbol: str = "$",
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
    venmo_handle: Optional[str] = None,
    note: str = "Rent Share"
) -> Dict[str, str]:
    """Generates standard payment URIs for digital wallets."""
    links = {}
    encoded_note = urllib.parse.quote(note)

    if upi_id:
        links["UPI"] = f"upi://pay?pa={upi_id}&pn={urllib.parse.quote(payee_name)}&am={amount:.2f}&cu=INR&tn={encoded_note}"

    if paypal_handle:
        links["PayPal"] = f"https://paypal.me/{paypal_handle}/{amount:.2f}"

    if venmo_handle:
        clean_venmo = venmo_handle.lstrip("@")
        links["Venmo"] = f"https://venmo.com/{clean_venmo}?txn=pay&amount={amount:.2f}&note={encoded_note}"

    return links


def generate_email_reminder_content(
    tenant_name: str,
    amount_due: Decimal,
    payee_name: str,
    period_name: str,
    currency_symbol: str = "$",
    itemized_summary: Optional[Dict[str, Decimal]] = None,
    upi_id: Optional[str] = None,
    paypal_handle: Optional[str] = None,
) -> Dict[str, str]:
    """Generates plain text and HTML email content for a flatmate."""
    subject = f"Rent & Utilities Statement - {period_name} ({format_currency(amount_due, currency_symbol)})"

    # Plain text version
    text_lines = [
        f"Hi {tenant_name},",
        f"",
        f"Here is your monthly shared living expense statement for {period_name}.",
        f"Total Amount Due: {format_currency(amount_due, currency_symbol)}",
        f"Please transfer to: {payee_name}",
        f"",
    ]
    if itemized_summary:
        text_lines.append("Breakdown:")
        for k, v in itemized_summary.items():
            text_lines.append(f" - {k}: {format_currency(v, currency_symbol)}")
        text_lines.append("")

    if upi_id:
        text_lines.append(f"UPI ID: {upi_id}")
    if paypal_handle:
        text_lines.append(f"PayPal: https://paypal.me/{paypal_handle}/{amount_due:.2f}")

    text_lines.append("\nThank you!\nFlat Management")
    plain_text = "\n".join(text_lines)

    # HTML version
    items_html = ""
    if itemized_summary:
        items_html = "<ul>" + "".join([f"<li><b>{k}:</b> {format_currency(v, currency_symbol)}</li>" for k, v in itemized_summary.items()]) + "</ul>"

    payment_links_html = ""
    if paypal_handle:
        payment_links_html += f'<p><a href="https://paypal.me/{paypal_handle}/{amount_due:.2f}" style="background:#0070ba;color:white;padding:10px 16px;text-decoration:none;border-radius:4px;display:inline-block;margin-top:8px;">Pay with PayPal</a></p>'
    if upi_id:
        payment_links_html += f'<p><b>UPI ID:</b> <code>{upi_id}</code></p>'

    html_text = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin: 0; padding: 20px; background-color: #f6f8fa;">
    <div style="font-family: Arial, sans-serif; max-width: 580px; margin: auto; padding: 20px; background: #ffffff; border: 1px solid #e1e4e8; border-radius: 8px;">
        <h2 style="color: #1e3c72; margin-top: 0;">🏡 Monthly Expense Statement</h2>
        <p>Hi <b>{tenant_name}</b>,</p>
        <p>Here is your shared living expense breakdown for <b>{period_name}</b>:</p>
        
        <div style="background: #f6f8fa; padding: 16px; border-radius: 6px; margin: 16px 0;">
            <h3 style="margin: 0; color: #d9534f;">Total Payable: {format_currency(amount_due, currency_symbol)}</h3>
            <p style="margin: 6px 0 0 0; color: #555;">Pay to: <b>{payee_name}</b></p>
        </div>

        {items_html}
        {payment_links_html}

        <hr style="border: 0; border-top: 1px solid #eee; margin: 24px 0;" />
        <p style="font-size: 12px; color: #888;">Generated automatically by Rent Calculator.</p>
    </div>
</body>
</html>
    """

    return {
        "subject": subject,
        "plain_text": plain_text,
        "html": html_text,
    }


def send_email_reminder(
    smtp_server: str,
    smtp_port: int,
    sender_email: str,
    sender_password: str,
    recipient_email: str,
    subject: str,
    html_content: str,
    plain_content: str,
    pdf_bytes: Optional[bytes] = None,
    pdf_filename: str = "Rent_Invoice.pdf"
) -> bool:
    """Sends an email with optional attached PDF invoice via SMTP."""
    msg = MIMEMultipart("mixed")
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = recipient_email

    # Alternative part for plain + html
    alt_part = MIMEMultipart("alternative")
    alt_part.attach(MIMEText(plain_content, "plain"))
    alt_part.attach(MIMEText(html_content, "html"))
    msg.attach(alt_part)

    # Attach PDF if provided
    if pdf_bytes:
        pdf_part = MIMEApplication(pdf_bytes, _subtype="pdf")
        pdf_part.add_header("Content-Disposition", "attachment", filename=pdf_filename)
        msg.attach(pdf_part)

    with smtplib.SMTP(smtp_server, smtp_port) as server:
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, [recipient_email], msg.as_string())

    return True
