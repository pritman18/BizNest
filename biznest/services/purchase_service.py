from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..database import SessionLocal
from ..models import (
    Product, StockMovement, Supplier, SupplierLedgerEntry,
    PurchaseBill, PurchaseBillItem, PurchasePayment,
)
from .accounting_service import AccountingError, payment_account_key, post_journal_in_session

CENT = Decimal("0.01")
COST_PRECISION = Decimal("0.0001")
THREE_DP = Decimal("0.001")


class PurchaseError(Exception):
    """Validation and business-rule errors for purchase transactions."""


def _post_accounting_journal(session, **kwargs):
    try:
        return post_journal_in_session(session, **kwargs)
    except AccountingError as error:
        raise PurchaseError(f"Accounting posting failed: {error}") from error



def _decimal(value, label, *, minimum=None, maximum=None):
    try:
        number = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        raise PurchaseError(f"Enter a valid {label}.")
    if not number.is_finite():
        raise PurchaseError(f"Enter a valid {label}.")
    if minimum is not None and number < minimum:
        raise PurchaseError(f"{label.capitalize()} must be at least {minimum}.")
    if maximum is not None and number > maximum:
        raise PurchaseError(f"{label.capitalize()} cannot exceed {maximum}.")
    return number


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _parse_date(value, label):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise PurchaseError(f"Enter a valid {label}.")


def calculate_line(line, supply_type):
    quantity = _decimal(line.get("quantity"), "quantity", minimum=Decimal("0.001"))
    unit_cost = _decimal(line.get("unit_cost"), "unit cost", minimum=Decimal("0"))
    discount_percent = _decimal(line.get("discount_percent", 0), "discount percentage", minimum=Decimal("0"), maximum=Decimal("100"))
    gst_rate = _decimal(line.get("gst_rate", 0), "GST rate", minimum=Decimal("0"), maximum=Decimal("100"))
    base = money(quantity * unit_cost)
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
        raise PurchaseError("Choose a valid supply type.")
    return {
        "quantity": quantity.quantize(THREE_DP),
        "unit_cost": money(unit_cost),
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


def calculate_purchase_totals(lines, supply_type):
    if not lines:
        raise PurchaseError("Add at least one product to the purchase bill.")
    computed = [calculate_line(line, supply_type) for line in lines]
    totals = {
        "subtotal": money(sum((x["base_amount"] for x in computed), Decimal("0"))),
        "discount_total": money(sum((x["discount_amount"] for x in computed), Decimal("0"))),
        "taxable_total": money(sum((x["taxable_amount"] for x in computed), Decimal("0"))),
        "cgst_total": money(sum((x["cgst_amount"] for x in computed), Decimal("0"))),
        "sgst_total": money(sum((x["sgst_amount"] for x in computed), Decimal("0"))),
        "igst_total": money(sum((x["igst_amount"] for x in computed), Decimal("0"))),
    }
    totals["grand_total"] = money(
        totals["taxable_total"] + totals["cgst_total"] + totals["sgst_total"] + totals["igst_total"]
    )
    return computed, totals


def list_active_suppliers():
    with SessionLocal() as session:
        rows = session.scalars(select(Supplier).where(Supplier.is_active.is_(True)).order_by(Supplier.name)).all()
        return [{"id": row.id, "code": row.code, "name": row.name, "gstin": row.gstin,
                 "city": row.city, "state": row.state} for row in rows]


def list_purchase_products(search=""):
    with SessionLocal() as session:
        statement = select(Product).order_by(Product.name)
        term = str(search or "").strip()
        if term:
            pattern = f"%{term}%"
            statement = statement.where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern), Product.barcode.ilike(pattern)))
        return [{"id": p.id, "sku": p.sku, "name": p.name, "unit": p.unit,
                 "purchase_price": p.purchase_price, "stock_qty": p.stock_qty}
                for p in session.scalars(statement).all()]


def create_purchase_bill(values):
    supplier_id = values.get("supplier_id")
    supply_type = str(values.get("supply_type", "INTRA")).upper()
    bill_date = _parse_date(values.get("bill_date"), "bill date")
    due_date_value = values.get("due_date")
    due_date = _parse_date(due_date_value, "due date") if due_date_value else None
    lines = values.get("items") or []
    computed, totals = calculate_purchase_totals(lines, supply_type)
    initial_payment = money(_decimal(values.get("initial_payment", 0), "initial payment", minimum=Decimal("0")))
    if initial_payment > totals["grand_total"]:
        raise PurchaseError("Initial payment cannot exceed the purchase bill total.")
    initial_payment_method = str(values.get("initial_payment_method") or "").strip()
    initial_payment_account_key = None
    if initial_payment > 0:
        try:
            initial_payment_account_key = payment_account_key(initial_payment_method)
        except AccountingError as error:
            raise PurchaseError(str(error)) from error

    with SessionLocal() as session:
        supplier = session.get(Supplier, supplier_id)
        if supplier is None:
            raise PurchaseError("Select a valid supplier.")
        if not supplier.is_active:
            raise PurchaseError("This supplier is inactive. Reactivate the supplier before creating a purchase.")
        products = {}
        for line in lines:
            product_id = line.get("product_id")
            product = session.get(Product, product_id)
            if product is None:
                raise PurchaseError("One of the selected products no longer exists. Refresh and try again.")
            products[product_id] = product

        bill = PurchaseBill(
            bill_number="PENDING", supplier_id=supplier.id,
            supplier_invoice_number=str(values.get("supplier_invoice_number", "")).strip(),
            bill_date=bill_date, due_date=due_date, supply_type=supply_type,
            subtotal=totals["subtotal"], discount_total=totals["discount_total"],
            taxable_total=totals["taxable_total"], cgst_total=totals["cgst_total"],
            sgst_total=totals["sgst_total"], igst_total=totals["igst_total"],
            grand_total=totals["grand_total"], notes=str(values.get("notes", "")).strip(),
        )
        session.add(bill)
        session.flush()
        bill.bill_number = f"PUR-{(session.scalar(select(func.count(PurchaseBill.id))) or 0):06d}"

        # Aggregate quantities by product so repeated product lines still yield
        # correct sequential before/after stock movement records.
        product_running = {}
        product_cost_inputs = {}
        for line, calc in zip(lines, computed):
            product = products[line["product_id"]]
            before = product_running.get(product.id, Decimal(str(product.stock_qty or 0)))
            after = before + calc["quantity"]
            product_running[product.id] = after
            session.add(PurchaseBillItem(
                bill_id=bill.id, product_id=product.id, sku_snapshot=product.sku,
                product_name_snapshot=product.name, unit=product.unit,
                quantity=calc["quantity"], unit_cost=calc["unit_cost"],
                discount_percent=calc["discount_percent"], discount_amount=calc["discount_amount"],
                taxable_amount=calc["taxable_amount"], gst_rate=calc["gst_rate"],
                cgst_amount=calc["cgst_amount"], sgst_amount=calc["sgst_amount"],
                igst_amount=calc["igst_amount"], line_total=calc["line_total"],
            ))
            session.add(StockMovement(
                product_id=product.id, movement_type="PURCHASE_IN", quantity=calc["quantity"],
                stock_before=before, stock_after=after,
                note=f"Purchase {bill.bill_number} from {supplier.name}",
            ))
            # Weighted-average inventory cost uses discounted pre-GST line cost.
            effective_unit_cost = calc["taxable_amount"] / calc["quantity"]
            prior = product_cost_inputs.get(product.id)
            if prior is None:
                prior_qty = Decimal(str(product.stock_qty or 0))
                prior_cost = Decimal(str(product.purchase_price or 0))
                prior_value = prior_qty * prior_cost
            else:
                prior_qty, prior_value = prior
            product_cost_inputs[product.id] = (prior_qty + calc["quantity"], prior_value + calc["taxable_amount"])

        for product_id, (total_qty, total_cost_value) in product_cost_inputs.items():
            product = products[product_id]
            product.stock_qty = product_running[product_id]
            product.purchase_price = (total_cost_value / total_qty).quantize(COST_PRECISION, rounding=ROUND_HALF_UP) if total_qty > 0 else product.purchase_price

        session.add(SupplierLedgerEntry(
            supplier_id=supplier.id, entry_type="PURCHASE", reference_number=bill.bill_number,
            debit=Decimal("0.00"), credit=totals["grand_total"],
            note=f"Purchase bill {bill.bill_number}",
        ))
        # Post the supplier bill to the general ledger in the same transaction.
        purchase_lines = [
            {"account_key": "inventory", "debit": totals["taxable_total"]},
            {"account_key": "input_cgst", "debit": totals["cgst_total"]},
            {"account_key": "input_sgst", "debit": totals["sgst_total"]},
            {"account_key": "input_igst", "debit": totals["igst_total"]},
            {"account_key": "accounts_payable", "credit": totals["grand_total"],
             "party_type": "SUPPLIER", "party_id": supplier.id},
        ]
        _post_accounting_journal(
            session, entry_date=bill_date, voucher_type="PURCHASE", source_key=f"purchase-bill:{bill.id}",
            reference_number=bill.bill_number, narration=f"Purchase bill {bill.bill_number} — {supplier.name}",
            lines=purchase_lines,
        )
        if initial_payment > 0:
            payment = PurchasePayment(
                bill_id=bill.id, payment_date=bill_date, amount=initial_payment,
                method=initial_payment_method,
                reference_number=str(values.get("initial_payment_reference", "")).strip(),
                note="Payment recorded with purchase bill",
            )
            session.add(payment)
            session.flush()
            session.add(SupplierLedgerEntry(
                supplier_id=supplier.id, entry_type="PURCHASE_PAYMENT",
                reference_number=f"{bill.bill_number}-PAY-001",
                debit=initial_payment, credit=Decimal("0.00"),
                note=f"Payment against purchase {bill.bill_number}",
            ))
            _post_accounting_journal(
                session, entry_date=bill_date, voucher_type="PURCHASE_PAYMENT",
                source_key=f"purchase-payment:{payment.id}", reference_number=payment.reference_number or f"{bill.bill_number}-PAY-001",
                narration=f"Payment against purchase {bill.bill_number}",
                lines=[
                    {"account_key": "accounts_payable", "debit": initial_payment,
                     "party_type": "SUPPLIER", "party_id": supplier.id},
                    {"account_key": initial_payment_account_key, "credit": initial_payment},
                ],
            )
        try:
            session.commit()
            return bill.id, bill.bill_number
        except IntegrityError:
            session.rollback()
            raise PurchaseError("Could not save the purchase bill due to a database constraint. Please retry.")


def _bill_paid_amount(session, bill_id):
    return money(session.scalar(select(func.coalesce(func.sum(PurchasePayment.amount), 0)).where(PurchasePayment.bill_id == bill_id)) or 0)


def list_purchase_bills(search=""):
    with SessionLocal() as session:
        statement = select(PurchaseBill, Supplier).join(Supplier, Supplier.id == PurchaseBill.supplier_id).order_by(PurchaseBill.bill_date.desc(), PurchaseBill.id.desc())
        term = str(search or "").strip()
        if term:
            pattern = f"%{term}%"
            statement = statement.where(or_(PurchaseBill.bill_number.ilike(pattern), PurchaseBill.supplier_invoice_number.ilike(pattern), Supplier.name.ilike(pattern), Supplier.code.ilike(pattern)))
        rows = session.execute(statement).all()
        result = []
        for bill, supplier in rows:
            paid = _bill_paid_amount(session, bill.id)
            balance = money(Decimal(str(bill.grand_total)) - paid)
            status = "Paid" if balance == 0 else ("Part paid" if paid > 0 else "Unpaid")
            result.append({"id": bill.id, "bill_number": bill.bill_number, "supplier": supplier.name,
                           "supplier_code": supplier.code, "supplier_invoice_number": bill.supplier_invoice_number,
                           "bill_date": bill.bill_date, "grand_total": bill.grand_total,
                           "paid_total": paid, "balance": balance, "status": status})
        return result


def get_purchase_bill(bill_id):
    with SessionLocal() as session:
        bill = session.get(PurchaseBill, bill_id)
        if bill is None:
            return None
        supplier = session.get(Supplier, bill.supplier_id)
        items = session.scalars(select(PurchaseBillItem).where(PurchaseBillItem.bill_id == bill_id).order_by(PurchaseBillItem.id)).all()
        payments = session.scalars(select(PurchasePayment).where(PurchasePayment.bill_id == bill_id).order_by(PurchasePayment.payment_date, PurchasePayment.id)).all()
        paid = money(sum((Decimal(str(p.amount)) for p in payments), Decimal("0")))
        return {
            "id": bill.id, "bill_number": bill.bill_number, "supplier_id": bill.supplier_id,
            "supplier": supplier.name if supplier else "Unknown supplier",
            "supplier_code": supplier.code if supplier else "",
            "supplier_invoice_number": bill.supplier_invoice_number,
            "bill_date": bill.bill_date, "due_date": bill.due_date,
            "supply_type": bill.supply_type, "subtotal": bill.subtotal,
            "discount_total": bill.discount_total, "taxable_total": bill.taxable_total,
            "cgst_total": bill.cgst_total, "sgst_total": bill.sgst_total,
            "igst_total": bill.igst_total, "grand_total": bill.grand_total,
            "paid_total": paid, "balance": money(Decimal(str(bill.grand_total)) - paid),
            "notes": bill.notes,
            "items": [{"sku": x.sku_snapshot, "product": x.product_name_snapshot, "unit": x.unit,
                       "quantity": x.quantity, "unit_cost": x.unit_cost,
                       "discount_percent": x.discount_percent, "gst_rate": x.gst_rate,
                       "taxable_amount": x.taxable_amount, "cgst_amount": x.cgst_amount,
                       "sgst_amount": x.sgst_amount, "igst_amount": x.igst_amount,
                       "line_total": x.line_total} for x in items],
            "payments": [{"date": x.payment_date, "amount": x.amount, "method": x.method,
                          "reference_number": x.reference_number, "note": x.note} for x in payments],
        }


def record_purchase_payment(bill_id, values):
    amount = money(_decimal(values.get("amount"), "payment amount", minimum=Decimal("0.01")))
    payment_date = _parse_date(values.get("payment_date"), "payment date")
    method = str(values.get("method") or "").strip()
    try:
        method_account_key = payment_account_key(method)
    except AccountingError as error:
        raise PurchaseError(str(error)) from error
    with SessionLocal() as session:
        bill = session.get(PurchaseBill, bill_id)
        if bill is None:
            raise PurchaseError("Purchase bill not found.")
        paid = _bill_paid_amount(session, bill.id)
        outstanding = money(Decimal(str(bill.grand_total)) - paid)
        if amount > outstanding:
            raise PurchaseError(f"Payment exceeds the outstanding balance of ₹{outstanding:,.2f}.")
        count = session.scalar(select(func.count(PurchasePayment.id)).where(PurchasePayment.bill_id == bill_id)) or 0
        reference = str(values.get("reference_number", "")).strip()
        payment = PurchasePayment(
            bill_id=bill.id, payment_date=payment_date, amount=amount,
            method=method, reference_number=reference,
            note=str(values.get("note", "")).strip(),
        )
        session.add(payment)
        session.add(SupplierLedgerEntry(
            supplier_id=bill.supplier_id, entry_type="PURCHASE_PAYMENT",
            reference_number=reference or f"{bill.bill_number}-PAY-{count + 1:03d}",
            debit=amount, credit=Decimal("0.00"),
            note=f"Payment against purchase {bill.bill_number}",
        ))
        session.flush()
        _post_accounting_journal(
            session, entry_date=payment_date, voucher_type="PURCHASE_PAYMENT",
            source_key=f"purchase-payment:{payment.id}",
            reference_number=reference or f"{bill.bill_number}-PAY-{count + 1:03d}",
            narration=f"Payment against purchase {bill.bill_number}",
            lines=[
                {"account_key": "accounts_payable", "debit": amount,
                 "party_type": "SUPPLIER", "party_id": bill.supplier_id},
                {"account_key": method_account_key, "credit": amount},
            ],
        )
        session.commit()
        return money(outstanding - amount)


def purchase_summary():
    rows = list_purchase_bills()
    return (
        len(rows),
        money(sum((Decimal(str(x["grand_total"])) for x in rows), Decimal("0"))),
        money(sum((Decimal(str(x["balance"])) for x in rows), Decimal("0"))),
    )
