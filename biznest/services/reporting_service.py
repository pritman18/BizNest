"""Read-only, active-business-scoped reporting queries for BizNest."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from ..database import SessionLocal
from ..tenant_context import get_active_business_id
from ..models import (
    Account, Customer, CustomerLedgerEntry, JournalEntry, JournalLine,
    Product, ProductCategory, PurchaseBill, PurchasePayment, SalesInvoice,
    SalesReceipt, StockMovement, Supplier, SupplierLedgerEntry,
)
from .accounting_service import balance_sheet, profit_and_loss, trial_balance

ZERO = Decimal("0.00")


def _d(value):
    return Decimal(str(value or 0))


def _money(value):
    return _d(value).quantize(Decimal("0.01"))


def _date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _range(query, field, start_date=None, end_date=None):
    start_date, end_date = _date(start_date), _date(end_date)
    if start_date:
        query = query.where(field >= start_date)
    if end_date:
        query = query.where(field <= end_date)
    return query


def _report(title, columns, rows, summary=None, note=""):
    return {
        "title": title,
        "columns": columns,
        "rows": rows,
        "summary": summary or [],
        "note": note,
    }


def _sales_register(start_date=None, end_date=None):
    business_id = get_active_business_id()
    with SessionLocal() as session:
        query = select(SalesInvoice, Customer).join(Customer, Customer.id == SalesInvoice.customer_id).where(SalesInvoice.business_id == business_id)
        query = _range(query, SalesInvoice.invoice_date, start_date, end_date)
        query = query.where(SalesInvoice.is_cancelled.is_(False)).order_by(
            SalesInvoice.invoice_date, SalesInvoice.invoice_number
        )
        results = []
        total, received_total, due_total, tax_total = ZERO, ZERO, ZERO, ZERO
        for invoice, customer in session.execute(query).all():
            received = _d(session.scalar(select(func.coalesce(func.sum(SalesReceipt.amount), 0)).where(
                SalesReceipt.invoice_id == invoice.id, SalesReceipt.business_id == business_id
            )))
            due = _money(_d(invoice.grand_total) - received)
            tax = _money(_d(invoice.cgst_total) + _d(invoice.sgst_total) + _d(invoice.igst_total))
            results.append([invoice.invoice_date, invoice.invoice_number, customer.name,
                            _money(invoice.taxable_total), tax, _money(invoice.grand_total),
                            _money(received), due, "Paid" if due <= 0 else ("Part paid" if received else "Unpaid")])
            total += _d(invoice.grand_total); received_total += received; due_total += due; tax_total += tax
    return _report("Sales Register", ["Date", "Invoice No.", "Customer", "Taxable value", "GST", "Invoice total", "Received", "Balance due", "Status"], results,
                   [("Invoices", len(results)), ("Invoice total", _money(total)), ("GST", _money(tax_total)),
                    ("Received", _money(received_total)), ("Balance due", _money(due_total))])


def _purchase_register(start_date=None, end_date=None):
    business_id = get_active_business_id()
    with SessionLocal() as session:
        query = select(PurchaseBill, Supplier).join(Supplier, Supplier.id == PurchaseBill.supplier_id).where(PurchaseBill.business_id == business_id)
        query = _range(query, PurchaseBill.bill_date, start_date, end_date)
        query = query.order_by(PurchaseBill.bill_date, PurchaseBill.bill_number)
        results = []
        total, paid_total, due_total, tax_total = ZERO, ZERO, ZERO, ZERO
        for bill, supplier in session.execute(query).all():
            paid = _d(session.scalar(select(func.coalesce(func.sum(PurchasePayment.amount), 0)).where(
                PurchasePayment.bill_id == bill.id, PurchasePayment.business_id == business_id
            )))
            due = _money(_d(bill.grand_total) - paid)
            tax = _money(_d(bill.cgst_total) + _d(bill.sgst_total) + _d(bill.igst_total))
            results.append([bill.bill_date, bill.bill_number, supplier.name,
                            _money(bill.taxable_total), tax, _money(bill.grand_total),
                            _money(paid), due, "Paid" if due <= 0 else ("Part paid" if paid else "Unpaid")])
            total += _d(bill.grand_total); paid_total += paid; due_total += due; tax_total += tax
    return _report("Purchase Register", ["Date", "Bill No.", "Supplier", "Taxable value", "GST", "Bill total", "Paid", "Balance due", "Status"], results,
                   [("Bills", len(results)), ("Bill total", _money(total)), ("GST", _money(tax_total)),
                    ("Paid", _money(paid_total)), ("Balance due", _money(due_total))])


def _stock_valuation():
    business_id = get_active_business_id()
    with SessionLocal() as session:
        query = select(Product, ProductCategory.name).outerjoin(ProductCategory, ProductCategory.id == Product.category_id).where(Product.business_id == business_id).order_by(Product.name)
        rows = []
        qty_total = value_total = retail_total = ZERO
        for product, category in session.execute(query).all():
            qty, cost = _d(product.stock_qty), _d(product.purchase_price)
            stock_cost, stock_retail = _money(qty * cost), _money(qty * _d(product.selling_price))
            rows.append([product.sku, product.name, category or "Uncategorized", product.unit,
                         qty, _money(cost), _money(product.selling_price), stock_cost, stock_retail,
                         "Low stock" if qty <= _d(product.low_stock_level) else "In stock"])
            qty_total += qty; value_total += stock_cost; retail_total += stock_retail
    return _report("Stock Valuation", ["SKU", "Product", "Category", "Unit", "Qty on hand", "Unit cost", "Selling price", "Stock cost value", "Retail value", "Stock status"], rows,
                   [("Products", len(rows)), ("Units on hand", qty_total), ("Stock cost value", _money(value_total)),
                    ("Potential retail value", _money(retail_total))],
                   "Current stock snapshot. Date filters do not apply to this report.")


def _stock_movements(start_date=None, end_date=None):
    business_id = get_active_business_id()
    with SessionLocal() as session:
        query = select(StockMovement, Product).join(Product, Product.id == StockMovement.product_id).where(StockMovement.business_id == business_id)
        start, end = _date(start_date), _date(end_date)
        if start:
            query = query.where(StockMovement.created_at >= datetime.combine(start, time.min))
        if end:
            query = query.where(StockMovement.created_at < datetime.combine(end + timedelta(days=1), time.min))
        query = query.order_by(StockMovement.created_at, StockMovement.id)
        pairs = session.execute(query).all()
        rows = [[m.created_at, p.sku, p.name, m.movement_type, _d(m.quantity),
                 _d(m.stock_before), _d(m.stock_after), m.note] for m, p in pairs]
    return _report("Stock Movement Register", ["Date / time", "SKU", "Product", "Movement", "Quantity", "Stock before", "Stock after", "Note"], rows,
                   [("Movements", len(rows))])


def _party_balances(kind):
    is_customer = kind == "customer"
    party_model = Customer if is_customer else Supplier
    ledger_model = CustomerLedgerEntry if is_customer else SupplierLedgerEntry
    fk = ledger_model.customer_id if is_customer else ledger_model.supplier_id
    business_id = get_active_business_id()
    with SessionLocal() as session:
        parties = session.scalars(select(party_model).where(party_model.business_id == business_id).order_by(party_model.name)).all()
        totals = session.execute(select(fk, func.coalesce(func.sum(ledger_model.debit), 0),
                                        func.coalesce(func.sum(ledger_model.credit), 0)).where(ledger_model.business_id == business_id).group_by(fk)).all()
        balance_map = {pid: (_d(debit) - _d(credit) if is_customer else _d(credit) - _d(debit))
                       for pid, debit, credit in totals}
        rows, positive_total, advance_total = [], ZERO, ZERO
        for party in parties:
            balance = _money(balance_map.get(party.id, ZERO))
            positive_total += max(balance, ZERO)
            advance_total += max(-balance, ZERO)
            label = ("Receivable" if balance > 0 else "Advance" if balance < 0 else "Settled") if is_customer else ("Payable" if balance > 0 else "Advance paid" if balance < 0 else "Settled")
            rows.append([party.code, party.name, party.phone, party.city, balance, label,
                         "Active" if party.is_active else "Inactive"])
    noun = "Customer" if is_customer else "Supplier"
    return _report(f"{noun} Outstanding", ["Party ID", noun, "Phone", "City", "Balance", "Balance type", "Status"], rows,
                   [(f"{noun}s", len(rows)), ("Receivable" if is_customer else "Payable", _money(positive_total)),
                    ("Advances" if is_customer else "Advances paid", _money(advance_total))],
                   "Balances are current ledger balances; date filters do not apply.")


def _profit_loss(start_date=None, end_date=None):
    data = profit_and_loss(_date(start_date), _date(end_date))
    rows = [["INCOME", "", ""]]
    rows += [[x["code"], x["name"], x["amount"]] for x in data["income_rows"]]
    rows += [["", "Total income", data["total_income"]], ["", "", ""], ["EXPENSES", "", ""]]
    rows += [[x["code"], x["name"], x["amount"]] for x in data["expense_rows"]]
    rows += [["", "Total expenses", data["total_expenses"]], ["", "Net profit / (loss)", data["net_profit"]]]
    return _report("Profit & Loss", ["Account code", "Account", "Amount"], rows,
                   [("Total income", data["total_income"]), ("Total expenses", data["total_expenses"]),
                    ("Net profit / (loss)", data["net_profit"])])


def _balance_sheet(end_date=None):
    data = balance_sheet(_date(end_date))
    rows = []
    for title, key in [("ASSETS", "assets"), ("LIABILITIES", "liabilities"), ("EQUITY", "equity")]:
        rows.append([title, "", ""])
        rows.extend([[x["code"], x["name"], x["amount"]] for x in data[key]])
    rows += [["", "Total assets", data["total_assets"]], ["", "Total liabilities", data["total_liabilities"]],
             ["", "Total equity", data["total_equity"]], ["", "Liabilities + equity", data["liabilities_and_equity"]],
             ["", "Difference (assets less liabilities/equity)", data["difference"]]]
    return _report("Balance Sheet", ["Account code", "Account", "Amount"], rows,
                   [("Total assets", data["total_assets"]), ("Liabilities + equity", data["liabilities_and_equity"]),
                    ("Difference", data["difference"])], "As-of date is applied using the selected end date.")


def _trial_balance(end_date=None):
    data, debit, credit = trial_balance(_date(end_date))
    rows = [[x["code"], x["name"], x["account_type"], x["debit"], x["credit"]] for x in data]
    rows.append(["", "TOTAL", "", debit, credit])
    return _report("Trial Balance", ["Account code", "Account", "Type", "Debit", "Credit"], rows,
                   [("Total debit", debit), ("Total credit", credit), ("Difference", _money(debit-credit))],
                   "As-of date is applied using the selected end date.")


def _gst_summary(start_date=None, end_date=None):
    start, end = _date(start_date), _date(end_date)
    business_id = get_active_business_id()
    with SessionLocal() as session:
        sales = select(func.coalesce(func.sum(SalesInvoice.taxable_total), 0),
                       func.coalesce(func.sum(SalesInvoice.cgst_total), 0),
                       func.coalesce(func.sum(SalesInvoice.sgst_total), 0),
                       func.coalesce(func.sum(SalesInvoice.igst_total), 0)).where(SalesInvoice.is_cancelled.is_(False), SalesInvoice.business_id == business_id)
        purchases = select(func.coalesce(func.sum(PurchaseBill.taxable_total), 0),
                           func.coalesce(func.sum(PurchaseBill.cgst_total), 0),
                           func.coalesce(func.sum(PurchaseBill.sgst_total), 0),
                           func.coalesce(func.sum(PurchaseBill.igst_total), 0)).where(PurchaseBill.business_id == business_id)
        sales = _range(sales, SalesInvoice.invoice_date, start, end)
        purchases = _range(purchases, PurchaseBill.bill_date, start, end)
        s = session.execute(sales).one(); p = session.execute(purchases).one()
    rows = [["Outward supplies (sales)", *[_money(x) for x in s]],
            ["Inward supplies (purchases)", *[_money(x) for x in p]],
            ["Net tax (output less input)", *[_money(_d(s[i])-_d(p[i])) for i in range(1,4)]]]
    return _report("GST Summary", ["Description", "Taxable value", "CGST", "SGST", "IGST"], rows,
                   [("Output GST", _money(_d(s[1])+_d(s[2])+_d(s[3]))),
                    ("Input GST", _money(_d(p[1])+_d(p[2])+_d(p[3]))),
                    ("Net GST", _money(sum((_d(s[i])-_d(p[i]) for i in range(1,4)), ZERO)))],
                   "Management summary only; verify figures against statutory records before filing GST returns.")


REPORTS = [
    ("Sales Register", "sales_register"),
    ("Purchase Register", "purchase_register"),
    ("Stock Valuation", "stock_valuation"),
    ("Stock Movement Register", "stock_movements"),
    ("Customer Outstanding", "customer_balances"),
    ("Supplier Outstanding", "supplier_balances"),
    ("Profit & Loss", "profit_loss"),
    ("Balance Sheet", "balance_sheet"),
    ("Trial Balance", "trial_balance"),
    ("GST Summary", "gst_summary"),
]


def generate_report(report_key: str, start_date=None, end_date=None):
    """Build a report using the current tenant context; all queries use scoped ORM models."""
    if report_key == "sales_register": return _sales_register(start_date, end_date)
    if report_key == "purchase_register": return _purchase_register(start_date, end_date)
    if report_key == "stock_valuation": return _stock_valuation()
    if report_key == "stock_movements": return _stock_movements(start_date, end_date)
    if report_key == "customer_balances": return _party_balances("customer")
    if report_key == "supplier_balances": return _party_balances("supplier")
    if report_key == "profit_loss": return _profit_loss(start_date, end_date)
    if report_key == "balance_sheet": return _balance_sheet(end_date)
    if report_key == "trial_balance": return _trial_balance(end_date)
    if report_key == "gst_summary": return _gst_summary(start_date, end_date)
    raise ValueError("Unknown report selected.")
