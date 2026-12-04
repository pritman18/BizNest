from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..database import SessionLocal
from ..models import (
    Account, Customer, CustomerLedgerEntry, JournalEntry, JournalLine,
    Product, PurchaseBill, SalesInvoice, SalesInvoiceItem, SalesReceipt, StockMovement,
)
from .accounting_service import AccountingError, payment_account_key, post_journal_in_session

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
THREE_DP = Decimal("0.001")


class SalesError(Exception):
    """Validation and business-rule errors for sales transactions."""


def _post_accounting_journal(session, **kwargs):
    try:
        return post_journal_in_session(session, **kwargs)
    except AccountingError as error:
        raise SalesError(f"Accounting posting failed: {error}") from error



def _decimal(value, label, *, minimum=None, maximum=None):
    try:
        number = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        raise SalesError(f"Enter a valid {label}.")
    if not number.is_finite():
        raise SalesError(f"Enter a valid {label}.")
    if minimum is not None and number < minimum:
        raise SalesError(f"{label.capitalize()} must be at least {minimum}.")
    if maximum is not None and number > maximum:
        raise SalesError(f"{label.capitalize()} cannot exceed {maximum}.")
    return number


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _parse_date(value, label):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise SalesError(f"Enter a valid {label}.")


def calculate_line(line, supply_type):
    from .preferences_service import get_preferences
    preferences = get_preferences()
    quantity = _decimal(line.get("quantity"), "quantity", minimum=Decimal("0.001"))
    if not preferences.get("allow_decimal_quantity", True) and quantity != quantity.to_integral_value():
        raise SalesError("Fractional quantities are disabled in General Settings.")
    unit_price = _decimal(line.get("unit_price"), "selling price", minimum=Decimal("0"))
    discount_percent = _decimal(line.get("discount_percent", 0), "discount percentage", minimum=Decimal("0"), maximum=Decimal("100"))
    gst_rate = _decimal(line.get("gst_rate", 0), "GST rate", minimum=Decimal("0"), maximum=Decimal("100"))
    entered_amount = quantity * unit_price
    # In tax-inclusive mode the entered unit price is the customer-facing gross
    # price. Extract the taxable base before applying any line discount.
    if preferences.get("sale_price_inclusive_tax", False):
        divisor = Decimal("1") + (gst_rate / Decimal("100"))
        base = money(entered_amount / divisor) if divisor else money(entered_amount)
    else:
        base = money(entered_amount)
    discount = money(base * discount_percent / Decimal("100"))
    taxable = money(base - discount)
    tax = money(taxable * gst_rate / Decimal("100"))
    cgst = sgst = igst = Decimal("0.00")
    if supply_type == "INTRA":
        cgst = money(tax / Decimal("2"))
        sgst = money(tax - cgst)
    elif supply_type == "INTER":
        igst = tax
    else:
        raise SalesError("Choose a valid GST supply type.")
    return {
        "quantity": quantity.quantize(THREE_DP),
        "unit_price": money(unit_price),
        "discount_percent": discount_percent,
        "discount_amount": discount,
        "taxable_amount": taxable,
        "gst_rate": gst_rate,
        "cgst_amount": cgst,
        "sgst_amount": sgst,
        "igst_amount": igst,
        "line_total": money(taxable + cgst + sgst + igst),
        "base_amount": base,
    }


def calculate_sales_totals(lines, supply_type):
    if not lines:
        raise SalesError("Add at least one product to the sales invoice.")
    computed = [calculate_line(line, supply_type) for line in lines]
    totals = {
        "subtotal": money(sum((x["base_amount"] for x in computed), Decimal("0"))),
        "discount_total": money(sum((x["discount_amount"] for x in computed), Decimal("0"))),
        "taxable_total": money(sum((x["taxable_amount"] for x in computed), Decimal("0"))),
        "cgst_total": money(sum((x["cgst_amount"] for x in computed), Decimal("0"))),
        "sgst_total": money(sum((x["sgst_amount"] for x in computed), Decimal("0"))),
        "igst_total": money(sum((x["igst_amount"] for x in computed), Decimal("0"))),
    }
    raw_total = money(
        totals["taxable_total"] + totals["cgst_total"] + totals["sgst_total"] + totals["igst_total"]
    )
    from .preferences_service import get_preferences
    round_enabled = bool(get_preferences().get("round_off_total", False))
    rounded_total = raw_total.quantize(Decimal("1"), rounding=ROUND_HALF_UP).quantize(CENT) if round_enabled else raw_total
    totals["round_off_amount"] = money(rounded_total - raw_total)
    totals["grand_total"] = rounded_total
    return computed, totals


def list_active_customers():
    with SessionLocal() as session:
        rows = session.scalars(
            select(Customer).where(Customer.is_active.is_(True)).order_by(Customer.name)
        ).all()
        return [{"id": x.id, "code": x.code, "name": x.name, "gstin": x.gstin,
                 "city": x.city, "state": x.state} for x in rows]


def list_sale_products(search=""):
    from .preferences_service import get_preferences
    preferences = get_preferences()
    search_mode = preferences.get("default_item_search", "Item Name")
    with SessionLocal() as session:
        statement = select(Product).where(Product.stock_qty > 0).order_by(Product.name)
        term = str(search or "").strip()
        if term:
            pattern = f"%{term}%"
            fields = {
                "SKU": Product.sku,
                "Barcode": Product.barcode,
                "Item Name": Product.name,
                "Item Tag": Product.name,
            }
            primary = fields.get(search_mode, Product.name)
            # Keep broad fallback matching so existing users do not lose search capability.
            statement = statement.where(or_(primary.ilike(pattern), Product.name.ilike(pattern), Product.sku.ilike(pattern), Product.barcode.ilike(pattern)))
        return [{"id": p.id, "sku": p.sku, "barcode": p.barcode, "name": p.name, "unit": p.unit,
                 "selling_price": p.selling_price, "stock_qty": p.stock_qty}
                for p in session.scalars(statement).all()]


def create_sales_invoice(values):
    customer_id = values.get("customer_id")
    supply_type = str(values.get("supply_type", "INTRA")).upper()
    invoice_date = _parse_date(values.get("invoice_date"), "invoice date")
    due_value = values.get("due_date")
    due_date = _parse_date(due_value, "due date") if due_value else None
    lines = values.get("items") or []
    computed, totals = calculate_sales_totals(lines, supply_type)
    initial_receipt = money(_decimal(values.get("initial_receipt", 0), "initial receipt", minimum=Decimal("0")))
    if initial_receipt > totals["grand_total"]:
        raise SalesError("Initial receipt cannot exceed the invoice total.")
    initial_receipt_method = str(values.get("initial_receipt_method") or "").strip()
    initial_receipt_account_key = None
    if initial_receipt > 0:
        try:
            initial_receipt_account_key = payment_account_key(initial_receipt_method)
        except AccountingError as error:
            raise SalesError(str(error)) from error

    with SessionLocal() as session:
        customer = session.get(Customer, customer_id)
        if customer is None:
            raise SalesError("Select a valid customer.")
        if not customer.is_active:
            raise SalesError("This customer is inactive. Reactivate the customer before creating an invoice.")

        products = {}
        required_quantities = {}
        for line in lines:
            product_id = line.get("product_id")
            product = session.get(Product, product_id)
            if product is None:
                raise SalesError("One of the selected products no longer exists. Refresh and try again.")
            products[product_id] = product
            qty = _decimal(line.get("quantity"), "quantity", minimum=Decimal("0.001"))
            discrete_units = {"pcs", "pc", "nos", "no", "number", "unit", "units", "box", "set", "pair", "dozen"}
            if str(product.unit or "pcs").strip().lower() in discrete_units and qty != qty.to_integral_value():
                raise SalesError(f"{product.name} is measured in {product.unit}; quantity must be a whole number.")
            if qty != qty.to_integral_value():
                from .preferences_service import get_preferences
                if not get_preferences().get("allow_decimal_quantity", True):
                    raise SalesError("Fractional quantities are disabled in General Settings.")
            required_quantities[product_id] = required_quantities.get(product_id, Decimal("0")) + qty

        for product_id, required in required_quantities.items():
            available = Decimal(str(products[product_id].stock_qty or 0))
            from .preferences_service import get_preferences
            if required > available and not get_preferences().get("allow_negative_stock", False):
                product = products[product_id]
                raise SalesError(
                    f"Insufficient stock for {product.name} ({product.sku}). "
                    f"Available: {available} {product.unit}; requested: {required} {product.unit}."
                )

        invoice = SalesInvoice(
            invoice_number="PENDING", customer_id=customer.id,
            customer_reference=str(values.get("customer_reference", "")).strip(),
            invoice_date=invoice_date, due_date=due_date, supply_type=supply_type,
            subtotal=totals["subtotal"], discount_total=totals["discount_total"],
            taxable_total=totals["taxable_total"], cgst_total=totals["cgst_total"],
            sgst_total=totals["sgst_total"], igst_total=totals["igst_total"],
            grand_total=totals["grand_total"], round_off_amount=totals.get("round_off_amount", ZERO), notes=str(values.get("notes", "")).strip(),
        )
        session.add(invoice)
        session.flush()
        invoice.invoice_number = f"SAL-{(session.scalar(select(func.count(SalesInvoice.id))) or 0):06d}"

        product_running = {}
        product_cost_change = {}
        for line, calc in zip(lines, computed):
            product = products[line["product_id"]]
            before = product_running.get(product.id, Decimal(str(product.stock_qty or 0)))
            after = before - calc["quantity"]
            product_running[product.id] = after
            unit_cost = Decimal(str(product.purchase_price or 0))
            before_value = money(before * unit_cost)
            after_value = money(after * unit_cost)
            product_cost_change[product.id] = product_cost_change.get(product.id, ZERO) + (before_value - after_value)
            session.add(SalesInvoiceItem(
                invoice_id=invoice.id, product_id=product.id,
                sku_snapshot=product.sku, product_name_snapshot=product.name,
                unit=product.unit, quantity=calc["quantity"], unit_price=calc["unit_price"],
                discount_percent=calc["discount_percent"], discount_amount=calc["discount_amount"],
                taxable_amount=calc["taxable_amount"], gst_rate=calc["gst_rate"],
                cgst_amount=calc["cgst_amount"], sgst_amount=calc["sgst_amount"],
                igst_amount=calc["igst_amount"], line_total=calc["line_total"],
            ))
            session.add(StockMovement(
                product_id=product.id, movement_type="SALE_OUT", quantity=calc["quantity"],
                stock_before=before, stock_after=after,
                note=f"Sales invoice {invoice.invoice_number} to {customer.name}",
            ))

        for product_id, final_qty in product_running.items():
            products[product_id].stock_qty = final_qty

        session.add(CustomerLedgerEntry(
            customer_id=customer.id, entry_type="SALE", reference_number=invoice.invoice_number,
            debit=totals["grand_total"], credit=Decimal("0.00"),
            note=f"Sales invoice {invoice.invoice_number}",
        ))
        # Customer invoice and cost-of-goods journals are posted atomically
        # with the invoice, inventory and customer subledger entries.
        sales_lines = [
            {"account_key": "accounts_receivable", "debit": totals["grand_total"],
             "party_type": "CUSTOMER", "party_id": customer.id},
            {"account_key": "sales_revenue", "credit": totals["taxable_total"]},
            {"account_key": "output_cgst", "credit": totals["cgst_total"]},
            {"account_key": "output_sgst", "credit": totals["sgst_total"]},
            {"account_key": "output_igst", "credit": totals["igst_total"]},
        ]
        round_off = money(totals.get("round_off_amount", ZERO))
        if round_off > ZERO:
            sales_lines.append({"account_key": "round_off_gain", "credit": round_off})
        elif round_off < ZERO:
            sales_lines.append({"account_key": "round_off_loss", "debit": abs(round_off)})
        _post_accounting_journal(
            session, entry_date=invoice_date, voucher_type="SALE", source_key=f"sales-invoice:{invoice.id}",
            reference_number=invoice.invoice_number, narration=f"Sales invoice {invoice.invoice_number} — {customer.name}",
            lines=sales_lines,
        )
        cogs_total = money(sum(product_cost_change.values(), ZERO))
        if cogs_total > 0:
            _post_accounting_journal(
                session, entry_date=invoice_date, voucher_type="COST_OF_GOODS_SOLD",
                source_key=f"sales-cogs:{invoice.id}", reference_number=invoice.invoice_number,
                narration=f"Cost of goods sold for {invoice.invoice_number}",
                lines=[
                    {"account_key": "cost_of_goods_sold", "debit": cogs_total},
                    {"account_key": "inventory", "credit": cogs_total},
                ],
            )
        if initial_receipt > 0:
            receipt = SalesReceipt(
                invoice_id=invoice.id, receipt_date=invoice_date, amount=initial_receipt,
                method=initial_receipt_method,
                reference_number=str(values.get("initial_receipt_reference", "")).strip(),
                note="Receipt recorded with sales invoice",
            )
            session.add(receipt)
            session.flush()
            session.add(CustomerLedgerEntry(
                customer_id=customer.id, entry_type="SALE_RECEIPT",
                reference_number=f"{invoice.invoice_number}-REC-001",
                debit=Decimal("0.00"), credit=initial_receipt,
                note=f"Receipt against sales invoice {invoice.invoice_number}",
            ))
            _post_accounting_journal(
                session, entry_date=invoice_date, voucher_type="SALES_RECEIPT",
                source_key=f"sales-receipt:{receipt.id}", reference_number=receipt.reference_number or f"{invoice.invoice_number}-REC-001",
                narration=f"Receipt against sales invoice {invoice.invoice_number}",
                lines=[
                    {"account_key": initial_receipt_account_key, "debit": initial_receipt},
                    {"account_key": "accounts_receivable", "credit": initial_receipt,
                     "party_type": "CUSTOMER", "party_id": customer.id},
                ],
            )
        try:
            session.commit()
            return invoice.id, invoice.invoice_number
        except IntegrityError:
            session.rollback()
            raise SalesError("Could not save the sales invoice due to a database constraint. Please retry.")


def _invoice_paid_amount(session, invoice_id):
    value = session.scalar(
        select(func.coalesce(func.sum(SalesReceipt.amount), 0)).where(SalesReceipt.invoice_id == invoice_id)
    ) or 0
    return money(value)


def list_sales_invoices(search=""):
    with SessionLocal() as session:
        statement = (
            select(SalesInvoice, Customer)
            .join(Customer, Customer.id == SalesInvoice.customer_id)
            .order_by(SalesInvoice.invoice_date.desc(), SalesInvoice.id.desc())
        )
        term = str(search or "").strip()
        if term:
            pattern = f"%{term}%"
            statement = statement.where(or_(
                SalesInvoice.invoice_number.ilike(pattern),
                SalesInvoice.customer_reference.ilike(pattern),
                Customer.name.ilike(pattern), Customer.code.ilike(pattern),
            ))
        rows = session.execute(statement).all()
        result = []
        for invoice, customer in rows:
            received = _invoice_paid_amount(session, invoice.id)
            balance = money(Decimal(str(invoice.grand_total)) - received)
            is_cancelled = bool(invoice.is_cancelled)
            balance = ZERO if is_cancelled else balance
            status = "Cancelled" if is_cancelled else ("Paid" if balance == 0 else ("Part paid" if received > 0 else "Unpaid"))
            result.append({
                "id": invoice.id, "invoice_number": invoice.invoice_number,
                "customer": customer.name, "customer_code": customer.code,
                "customer_reference": invoice.customer_reference,
                "invoice_date": invoice.invoice_date, "grand_total": invoice.grand_total,
                "received_total": received, "balance": balance, "status": status,
            })
        return result


def get_sales_invoice(invoice_id):
    with SessionLocal() as session:
        invoice = session.get(SalesInvoice, invoice_id)
        if invoice is None:
            return None
        customer = session.get(Customer, invoice.customer_id)
        items = session.scalars(
            select(SalesInvoiceItem).where(SalesInvoiceItem.invoice_id == invoice_id).order_by(SalesInvoiceItem.id)
        ).all()
        receipts = session.scalars(
            select(SalesReceipt).where(SalesReceipt.invoice_id == invoice_id)
            .order_by(SalesReceipt.receipt_date, SalesReceipt.id)
        ).all()
        received = money(sum((Decimal(str(x.amount)) for x in receipts), Decimal("0")))
        return {
            "id": invoice.id, "invoice_number": invoice.invoice_number,
            "customer_id": invoice.customer_id,
            "customer": customer.name if customer else "Unknown customer",
            "customer_code": customer.code if customer else "",
            "customer_phone": customer.phone if customer else "",
            "customer_email": customer.email if customer else "",
            "customer_gstin": customer.gstin if customer else "",
            "customer_address": customer.billing_address if customer else "",
            "customer_city": customer.city if customer else "",
            "customer_state": customer.state if customer else "",
            "customer_pincode": customer.pincode if customer else "",
            "customer_reference": invoice.customer_reference,
            "invoice_date": invoice.invoice_date, "due_date": invoice.due_date,
            "supply_type": invoice.supply_type, "subtotal": invoice.subtotal,
            "discount_total": invoice.discount_total, "taxable_total": invoice.taxable_total,
            "cgst_total": invoice.cgst_total, "sgst_total": invoice.sgst_total,
            "igst_total": invoice.igst_total, "grand_total": invoice.grand_total,
            "is_cancelled": invoice.is_cancelled,
            "received_total": received,
            "balance": money(Decimal(str(invoice.grand_total)) - received),
            "notes": invoice.notes,
            "items": [{
                "sku": x.sku_snapshot, "product": x.product_name_snapshot,
                "unit": x.unit, "quantity": x.quantity, "unit_price": x.unit_price,
                "discount_percent": x.discount_percent, "gst_rate": x.gst_rate,
                "taxable_amount": x.taxable_amount, "cgst_amount": x.cgst_amount,
                "sgst_amount": x.sgst_amount, "igst_amount": x.igst_amount,
                "line_total": x.line_total,
            } for x in items],
            "receipts": [{
                "date": x.receipt_date, "amount": x.amount, "method": x.method,
                "reference_number": x.reference_number, "note": x.note,
            } for x in receipts],
        }


def record_sales_receipt(invoice_id, values):
    amount = money(_decimal(values.get("amount"), "receipt amount", minimum=Decimal("0.01")))
    receipt_date = _parse_date(values.get("receipt_date"), "receipt date")
    method = str(values.get("method") or "").strip()
    if not method:
        from .preferences_service import get_preferences
        default_account = str(get_preferences().get("default_receipt_account", "Cash Account"))
        method = {"Cash Account": "Cash", "Bank / UPI Account": "Bank transfer"}.get(default_account, "Cash")
    try:
        method_account_key = payment_account_key(method)
    except AccountingError as error:
        raise SalesError(str(error)) from error
    with SessionLocal() as session:
        invoice = session.get(SalesInvoice, invoice_id)
        if invoice is None:
            raise SalesError("Sales invoice not found.")

        if invoice.is_cancelled:
            raise SalesError("Cannot record a receipt for a cancelled invoice.")
        
        received = _invoice_paid_amount(session, invoice.id)
        outstanding = money(Decimal(str(invoice.grand_total)) - received)
        if amount > outstanding:
            raise SalesError(f"Receipt exceeds the outstanding balance of ₹{outstanding:,.2f}.")
        count = session.scalar(
            select(func.count(SalesReceipt.id)).where(SalesReceipt.invoice_id == invoice_id)
        ) or 0
        reference = str(values.get("reference_number", "")).strip()
        receipt = SalesReceipt(
            invoice_id=invoice.id, receipt_date=receipt_date, amount=amount,
            method=method, reference_number=reference,
            note=str(values.get("note", "")).strip(),
        )
        session.add(receipt)
        session.add(CustomerLedgerEntry(
            customer_id=invoice.customer_id, entry_type="SALE_RECEIPT",
            reference_number=reference or f"{invoice.invoice_number}-REC-{count + 1:03d}",
            debit=Decimal("0.00"), credit=amount,
            note=f"Receipt against sales invoice {invoice.invoice_number}",
        ))
        session.flush()
        _post_accounting_journal(
            session, entry_date=receipt_date, voucher_type="SALES_RECEIPT",
            source_key=f"sales-receipt:{receipt.id}",
            reference_number=reference or f"{invoice.invoice_number}-REC-{count + 1:03d}",
            narration=f"Receipt against sales invoice {invoice.invoice_number}",
            lines=[
                {"account_key": method_account_key, "debit": amount},
                {"account_key": "accounts_receivable", "credit": amount,
                 "party_type": "CUSTOMER", "party_id": invoice.customer_id},
            ],
        )
        session.commit()
        return money(outstanding - amount)

def cancel_sales_invoice(invoice_id, reason):
    """Cancel an unpaid sales invoice and reverse its stock and accounting effects."""
    reason = str(reason or "").strip()

    if not reason:
        raise SalesError("Enter a reason for cancelling this invoice.")

    if len(reason) > 500:
        raise SalesError("Cancellation reason cannot exceed 500 characters.")

    cancellation_date = date.today()

    with SessionLocal() as session:
        invoice = session.get(SalesInvoice, invoice_id)

        if invoice is None:
            raise SalesError("Sales invoice not found.")

        if invoice.is_cancelled:
            raise SalesError("This sales invoice has already been cancelled.")

        receipt_count = session.scalar(
            select(func.count(SalesReceipt.id)).where(
                SalesReceipt.invoice_id == invoice.id
            )
        ) or 0

        if receipt_count > 0:
            raise SalesError(
                "This invoice has recorded receipts. "
                "Process a refund or credit note before cancellation."
            )

        customer = session.get(Customer, invoice.customer_id)

        if customer is None:
            raise SalesError("The invoice customer could not be found.")

        items = session.scalars(
            select(SalesInvoiceItem).where(
                SalesInvoiceItem.invoice_id == invoice.id
            )
        ).all()

        if not items:
            raise SalesError("Cannot cancel an invoice without invoice items.")

        # Aggregate quantities in case the same product appears on multiple lines.
        quantities = {}

        for item in items:
            quantities[item.product_id] = (
                quantities.get(item.product_id, Decimal("0"))
                + Decimal(str(item.quantity))
            )

        # Restore inventory and record each reversal movement.
        for product_id, quantity in quantities.items():
            product = session.get(Product, product_id)

            if product is None:
                raise SalesError(
                    f"Product ID {product_id} could not be found. "
                    "No cancellation was committed."
                )

            stock_before = Decimal(str(product.stock_qty or 0))
            stock_after = (stock_before + quantity).quantize(THREE_DP)

            product.stock_qty = stock_after

            session.add(StockMovement(
                product_id=product.id,
                movement_type="SALE_CANCEL_IN",
                quantity=quantity,
                stock_before=stock_before,
                stock_after=stock_after,
                note=f"Cancellation of sales invoice {invoice.invoice_number}",
            ))

        # Reverse the original customer ledger debit.
        invoice_total = money(invoice.grand_total)

        session.add(CustomerLedgerEntry(
            customer_id=customer.id,
            entry_type="SALE_CANCEL",
            reference_number=f"{invoice.invoice_number}-CANCEL",
            debit=ZERO,
            credit=invoice_total,
            note=f"Cancellation of sales invoice {invoice.invoice_number}",
        ))

        # Reverse the original journals without modifying their history.
        journal_specs = [
            (
                f"sales-invoice:{invoice.id}",
                "sale",
                "SALE_REVERSAL",
            ),
            (
                f"sales-cogs:{invoice.id}",
                "cogs",
                "COGS_REVERSAL",
            ),
        ]

        for original_key, suffix, voucher_type in journal_specs:
            original_entry = session.scalar(
                select(JournalEntry).where(
                    JournalEntry.source_key == original_key
                )
            )

            # Older invoices may not have journal entries.
            if original_entry is None:
                continue

            original_lines = session.scalars(
                select(JournalLine)
                .where(JournalLine.entry_id == original_entry.id)
                .order_by(JournalLine.line_number)
            ).all()

            if not original_lines:
                raise SalesError(
                    f"The original {suffix} journal for "
                    f"{invoice.invoice_number} has no lines. "
                    "Cancellation was stopped."
                )

            reversal_lines = []

            for original_line in original_lines:
                account = session.get(Account, original_line.account_id)

                if account is None:
                    raise SalesError(
                        "An original journal account could not be found. "
                        "Cancellation was stopped."
                    )

                reversal_lines.append({
                    "account_key": account.system_key,
                    "debit": original_line.credit,
                    "credit": original_line.debit,
                    "party_type": original_line.party_type,
                    "party_id": original_line.party_id,
                    "note": f"Cancellation reversal: {invoice.invoice_number}",
                })

            _post_accounting_journal(
                session,
                entry_date=cancellation_date,
                voucher_type=voucher_type,
                source_key=f"sales-invoice-cancel:{invoice.id}:{suffix}",
                reference_number=invoice.invoice_number,
                narration=(
                    f"Cancellation reversal for "
                    f"{invoice.invoice_number}"
                ),
                lines=reversal_lines,
            )

        # Preserve the original invoice and record its cancellation details.
        invoice.is_cancelled = True
        invoice.cancelled_at = cancellation_date
        invoice.cancellation_reason = reason

        session.commit()

        return invoice.invoice_number

def sales_summary():
    rows = [row for row in list_sales_invoices() if row.get("status") != "Cancelled"]
    return (
        len(rows),
        money(sum((Decimal(str(x["grand_total"])) for x in rows), Decimal("0"))),
        money(sum((Decimal(str(x["balance"])) for x in rows), Decimal("0"))),
    )


def find_product_by_barcode(barcode):
    """Return an active-stock product matching an exact barcode or SKU."""
    value = str(barcode or "").strip()
    if not value:
        return None
    with SessionLocal() as session:
        product = session.scalar(select(Product).where(
            (Product.barcode == value) | (Product.sku == value)
        ))
        if product is None:
            return None
        return {"id": product.id, "sku": product.sku, "barcode": product.barcode,
                "name": product.name, "unit": product.unit,
                "selling_price": product.selling_price, "purchase_price": product.purchase_price,
                "stock_qty": product.stock_qty}


def product_price_history(product_id, limit=5):
    """Return recent sale prices and purchase costs for one product."""
    from ..models import PurchaseBillItem
    safe_limit = max(1, min(int(limit), 20))
    with SessionLocal() as session:
        product = session.get(Product, int(product_id))
        if product is None:
            raise SalesError("Product not found.")
        sales = session.execute(
            select(SalesInvoice.invoice_number, SalesInvoice.invoice_date,
                   SalesInvoiceItem.unit_price, SalesInvoiceItem.quantity)
            .join(SalesInvoiceItem, SalesInvoiceItem.invoice_id == SalesInvoice.id)
            .where(SalesInvoiceItem.product_id == product.id, SalesInvoice.is_cancelled.is_(False))
            .order_by(SalesInvoice.invoice_date.desc(), SalesInvoice.id.desc())
            .limit(safe_limit)
        ).all()
        purchases = session.execute(
            select(PurchaseBill.bill_number, PurchaseBill.bill_date,
                   PurchaseBillItem.unit_cost, PurchaseBillItem.quantity)
            .join(PurchaseBillItem, PurchaseBillItem.bill_id == PurchaseBill.id)
            .where(PurchaseBillItem.product_id == product.id)
            .order_by(PurchaseBill.bill_date.desc(), PurchaseBill.id.desc())
            .limit(safe_limit)
        ).all()
        return {
            "product_id": product.id,
            "last_purchase_price": purchases[0].unit_cost if purchases else product.purchase_price,
            "recent_purchase_prices": [
                {"reference": x.bill_number, "date": x.bill_date, "unit_price": x.unit_cost, "quantity": x.quantity}
                for x in purchases
            ],
            "recent_sale_prices": [
                {"reference": x.invoice_number, "date": x.invoice_date, "unit_price": x.unit_price, "quantity": x.quantity}
                for x in sales
            ],
        }
