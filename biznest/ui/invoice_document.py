"""HTML invoice layout shared by print and PDF export.

The layout is deliberately built from tables and conservative CSS because
QTextDocument's HTML renderer supports a smaller CSS subset than a browser.
"""
from __future__ import annotations

from html import escape
from pathlib import Path
from datetime import date, datetime


def _date(value) -> str:
    if not value:
        return "—"
    try:
        parsed = value if isinstance(value, (date, datetime)) else date.fromisoformat(str(value)[:10])
        return parsed.strftime("%d %b %Y")
    except (TypeError, ValueError):
        return str(value)


def _e(value) -> str:
    return escape(str(value or ""), quote=True)


def _money(value, currency="INR") -> str:
    symbol = "₹" if currency == "INR" else currency
    return f"{_e(symbol)} {_e(f'{float(value or 0):,.2f}')}"


def _logo_url(path: str) -> str:
    if not path:
        return ""
    file_path = Path(path)
    if not file_path.is_file():
        return ""
    try:
        return file_path.resolve().as_uri()
    except (OSError, ValueError):
        return ""


def build_invoice_html(invoice: dict, business) -> str:
    """Build a professional, compact A4 GST invoice for the active business."""
    currency = (getattr(business, "currency", "INR") or "INR").upper()
    logo = _logo_url(getattr(business, "logo_path", ""))
    logo_html = (
        f'<img class="logo" src="{logo}" width="140" alt="Business logo">'
        if logo else '<div class="logo-placeholder"> </div>'
    )
    business_name = _e(getattr(business, "business_name", "") or "Your Business")
    business_address = _e(getattr(business, "address", "")).replace("\n", "<br>")
    business_contact = " &nbsp;|&nbsp; ".join(filter(None, [
        _e(getattr(business, "phone", "")), _e(getattr(business, "email", ""))
    ]))
    business_gstin = _e(getattr(business, "gstin", ""))

    customer_address_parts = [
        invoice.get("customer_address", ""), invoice.get("customer_city", ""),
        invoice.get("customer_state", ""), invoice.get("customer_pincode", ""),
    ]
    customer_address = ", ".join(str(x).strip() for x in customer_address_parts if str(x or "").strip())
    customer_lines = [
        f'<div class="customer-name">{_e(invoice.get("customer", ""))}</div>',
        f'<div>{_e(customer_address)}</div>' if customer_address else "",
        f'<div>GSTIN: {_e(invoice.get("customer_gstin"))}</div>' if invoice.get("customer_gstin") else "",
        f'<div>Phone: {_e(invoice.get("customer_phone"))}</div>' if invoice.get("customer_phone") else "",
        f'<div>Email: {_e(invoice.get("customer_email"))}</div>' if invoice.get("customer_email") else "",
    ]

    rows = []
    for index, item in enumerate(invoice.get("items", []), 1):
        tax = (float(item.get("cgst_amount", 0) or 0)
               + float(item.get("sgst_amount", 0) or 0)
               + float(item.get("igst_amount", 0) or 0))
        qty = f'{float(item.get("quantity", 0) or 0):,.3f}'.rstrip("0").rstrip(".")
        rows.append("""<tr>
          <td class="center">{index}</td>
          <td><b>{product}</b><br><span class="muted">SKU: {sku}</span></td>
          <td class="right">{qty} {unit}</td>
          <td class="right">{price}</td>
          <td class="right">{discount}%</td>
          <td class="right">{taxable}</td>
          <td class="right">{gst}%</td>
          <td class="right">{tax}</td>
          <td class="right"><b>{total}</b></td>
        </tr>""".format(
            index=index, product=_e(item.get("product")), sku=_e(item.get("sku")),
            qty=_e(qty), unit=_e(item.get("unit", "")),
            price=_money(item.get("unit_price"), currency),
            discount=_e(f'{float(item.get("discount_percent", 0) or 0):g}'),
            taxable=_money(item.get("taxable_amount"), currency),
            gst=_e(f'{float(item.get("gst_rate", 0) or 0):g}'),
            tax=_money(tax, currency), total=_money(item.get("line_total"), currency),
        ))

    tax_rows = []
    for label, value in [("CGST", invoice.get("cgst_total", 0)),
                         ("SGST", invoice.get("sgst_total", 0)),
                         ("IGST", invoice.get("igst_total", 0))]:
        if float(value or 0) > 0:
            tax_rows.append(f'<tr><td>{label}</td><td class="right">{_money(value, currency)}</td></tr>')

    receipts = invoice.get("receipts", []) or []
    receipt_rows = []
    for receipt in receipts:
        ref = receipt.get("reference_number") or "—"
        note = receipt.get("note") or ""
        details = " · ".join(x for x in [str(receipt.get("method") or ""), str(ref), str(note)] if x and x != "—")
        receipt_rows.append(
            '<tr><td>{date}</td><td>{details}</td><td class="right">{amount}</td></tr>'.format(
                date=_e(_date(receipt.get("date"))), details=_e(details),
                amount=_money(receipt.get("amount"), currency),
            )
        )

    received = float(invoice.get("received_total", 0) or 0)
    balance = float(invoice.get("balance", 0) or 0)
    cancelled = bool(invoice.get("is_cancelled"))
    status = "CANCELLED" if cancelled else ("PAID" if balance <= 0 else ("PARTIALLY PAID" if received > 0 else "UNPAID"))
    status_class = "cancelled" if cancelled else ("paid" if balance <= 0 else "unpaid")
    supply = "Inter-state (IGST)" if invoice.get("supply_type") == "INTER" else "Intra-state (CGST + SGST)"
    notes_html = f'<div class="notes"><b>Notes:</b> {_e(invoice.get("notes"))}</div>' if invoice.get("notes") else ""
    receipts_html = "".join(receipt_rows) if receipt_rows else '<tr><td colspan="3" class="muted center">No receipts recorded</td></tr>'

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      @page {{ size: A4; margin: 10mm; }}
      body {{ font-family: Arial, sans-serif; color: #202b3c; font-size: 8pt; }}
      table {{ border-collapse: collapse; }}
      .header {{ width:100%; border-bottom:2px solid #245da8; }}
      .header td {{ vertical-align:middle; padding:0 0 9px 0; }}
      .logo-cell {{ width:112px; height:62px; }}
      .logo {{ width:auto; height:auto; max-width:140px; max-height:85px; object-fit:contain; }}
      .logo-placeholder {{ width:92px; height:54px; }}
      .business {{ text-align:right; }}
      .business-name {{ font-size:16pt; font-weight:bold; color:#172033; }}
      .business-meta {{ color:#536176; line-height:1.35; }}
      .status {{ display:inline-block; padding:4px 9px; font-weight:bold; color:#fff; }}
      .paid {{ background:#32965b; }} .unpaid {{ background:#c74740; }} .cancelled {{ background:#737b87; }}
      .title-band {{ width:100%; margin-top:12px; background:#edf0f3; }}
      .title-band td {{ padding:7px 9px; }}
      .invoice-title {{ font-size:13pt; font-weight:bold; color:#172033; }}
      .meta {{ width:100%; margin-top:10px; }}
      .meta td {{ vertical-align:top; width:50%; padding:3px 4px; }}
      .section-title {{ font-size:9pt; font-weight:bold; color:#245da8; margin:7px 0 4px 0; }}
      .customer-name {{ font-weight:bold; font-size:9pt; margin-bottom:2px; }}
      .invoice-meta {{ text-align:right; line-height:1.5; }}
      .items {{ width:100%; margin-top:7px; }}
      .items th {{ background:#edf0f3; color:#24344b; font-weight:bold; }}
      .items th, .items td {{ border:1px solid #cbd1d9; padding:5px 4px; }}
      .items th {{ font-size:7.2pt; }} .items td {{ font-size:7.4pt; }}
      .right {{ text-align:right; }} .center {{ text-align:center; }} .muted {{ color:#687588; }}
      .summary-wrap {{ width:100%; margin-top:8px; }}
      .summary-wrap td {{ vertical-align:top; padding:0; }}
      .summary-cell {{ text-align:right; }}
      .totals {{ width:100%; }}
      .totals td {{ padding:4px 6px; border-bottom:1px solid #e0e4e9; }}
      .totals td:last-child {{ text-align:right; white-space:nowrap; }}
      .grand td {{ background:#e8eef7; border-top:1px solid #b9c8dc; border-bottom:1px solid #b9c8dc; font-size:10pt; font-weight:bold; color:#173f78; padding-top:6px; padding-bottom:6px; }}
      .payment-title {{ margin-top:10px; }}
      .payments {{ width:100%; margin-top:5px; }}
      .payments th {{ background:#edf0f3; }}
      .payments th, .payments td {{ border:1px solid #cbd1d9; padding:4px 6px; }}
      .notes {{ margin-top:9px; }}
      .footer {{ width:100%; margin-top:92px; }}
      .footer td {{ padding:0; }}
      .footer .sign {{ text-align:right; vertical-align:bottom; line-height:1.5; }}
      .footer .thanks {{ text-align:center; padding-top:72px; color:#687588; }}
      .sign-line {{ color:#536176; }}
    </style></head><body>
      <table class="header"><tr>
        <td class="logo-cell">{logo_html}</td>
        <td class="business"><div class="business-name">{business_name}</div>
          <div class="business-meta">{business_address}</div>
          <div class="business-meta">{business_contact}</div>
          {f'<div class="business-meta"><b>GSTIN:</b> {business_gstin}</div>' if business_gstin else ''}
        </td>
      </tr></table>
      <table class="title-band"><tr>
        <td><div class="invoice-title">TAX INVOICE&nbsp; #{_e(invoice.get('invoice_number'))}</div>
          <div>Date: {_e(_date(invoice.get('invoice_date')))}</div></td>
        <td class="right"><span class="status {status_class}">{status}</span></td>
      </tr></table>
      <table class="meta"><tr>
        <td><div class="section-title">BILLED TO</div>{''.join(customer_lines)}</td>
        <td class="invoice-meta">
          <div><b>Due date:</b> {_e(_date(invoice.get('due_date')))}</div>
          <div><b>Customer reference:</b> {_e(invoice.get('customer_reference') or '—')}</div>
          <div><b>Place of supply:</b> {_e(invoice.get('customer_state') or '—')}</div>
          <div><b>Supply:</b> {_e(supply)}</div>
        </td>
      </tr></table>
      <div class="section-title">INVOICE DETAILS</div>
      <table class="items"><thead><tr>
        <th width="4%">#</th><th width="22%">Description / SKU</th><th width="9%">Qty</th>
        <th width="11%">Rate</th><th width="7%">Disc.</th><th width="13%">Taxable</th>
        <th width="7%">GST</th><th width="12%">Tax</th><th width="15%">Amount</th>
      </tr></thead><tbody>{''.join(rows) if rows else '<tr><td colspan="9">No invoice items</td></tr>'}</tbody></table>
      <table class="summary-wrap" width="100%"><tr><td class="summary-cell" align="right">
        <table class="totals" width="47%" align="right">
          <tr><td>Subtotal</td><td class="right">{_money(invoice.get('subtotal'), currency)}</td></tr>
          <tr><td>Discount</td><td class="right">{_money(invoice.get('discount_total'), currency)}</td></tr>
          <tr><td>Taxable value</td><td class="right">{_money(invoice.get('taxable_total'), currency)}</td></tr>
          {''.join(tax_rows)}
          <tr class="grand"><td>GRAND TOTAL</td><td class="right">{_money(invoice.get('grand_total'), currency)}</td></tr>
          <tr><td>Amount received</td><td class="right">{_money(received, currency)}</td></tr>
          <tr><td><b>Balance due</b></td><td class="right"><b>{_money(balance, currency)}</b></td></tr>
        </table>
      </td></tr></table>
      <div class="section-title payment-title">PAYMENT TRANSACTIONS</div>
      <table class="payments"><thead><tr><th width="22%">Date</th><th>Payment method / Reference</th><th width="24%">Amount</th></tr></thead>
        <tbody>{receipts_html}</tbody></table>
      {notes_html}
      <table class="footer" width="100%">
        <tr><td class="sign">For <b>{business_name}</b><br><br><br><span class="sign-line">____________________________<br>Authorized Signatory</span></td></tr>
        <tr><td class="thanks">Thank you for your business.</td></tr>
      </table>
    </body></html>"""
