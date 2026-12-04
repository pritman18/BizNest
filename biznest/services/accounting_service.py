from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import func, select

from ..database import SessionLocal
from ..tenant_context import get_active_business_id
from ..models import (
    Account, AccountingSettings, Customer, CustomerLedgerEntry, JournalEntry,
    JournalLine, Product, Supplier, SupplierLedgerEntry,
)

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


# These balances are controlled by inventory or party sub-ledgers. Manual
# journal vouchers must not bypass those sub-ledgers.
MANUAL_JOURNAL_PROTECTED_KEYS = {
    "accounts_receivable", "accounts_payable",
    "customer_advances", "supplier_advances", "inventory",
}

# A compact but conventional chart of accounts suitable for an industry-neutral
# Indian small-business desktop accounting system.
DEFAULT_ACCOUNTS = [
    ("1000", "cash", "Cash in Hand", "ASSET", "Physical cash held by the business."),
    ("1010", "bank", "Bank / UPI Account", "ASSET", "Bank, UPI, card and electronic receipts/payments."),
    ("1100", "accounts_receivable", "Trade Receivables", "ASSET", "Amounts due from customers."),
    ("1110", "supplier_advances", "Supplier Advances", "ASSET", "Advances paid to suppliers."),
    ("1200", "inventory", "Inventory", "ASSET", "Value of stock on hand."),
    ("1300", "input_cgst", "Input CGST", "ASSET", "Eligible input CGST recorded on purchases."),
    ("1310", "input_sgst", "Input SGST", "ASSET", "Eligible input SGST recorded on purchases."),
    ("1320", "input_igst", "Input IGST", "ASSET", "Eligible input IGST recorded on purchases."),
    ("2000", "accounts_payable", "Trade Payables", "LIABILITY", "Amounts payable to suppliers."),
    ("2020", "expense_payables", "Accrued Expense Payables", "LIABILITY", "Unpaid operating expenses."),
    ("2010", "customer_advances", "Customer Advances", "LIABILITY", "Advances received from customers."),
    ("2100", "output_cgst", "Output CGST", "LIABILITY", "Output CGST on sales."),
    ("2110", "output_sgst", "Output SGST", "LIABILITY", "Output SGST on sales."),
    ("2120", "output_igst", "Output IGST", "LIABILITY", "Output IGST on sales."),
    ("3000", "opening_equity", "Opening Balance Equity", "EQUITY", "Balancing account for balances carried into BizNest Accounts."),
    ("3010", "owner_capital", "Owner's Capital", "EQUITY", "Capital introduced by the owner."),
    ("3020", "retained_earnings", "Retained Earnings", "EQUITY", "Accumulated retained profit or loss."),
    ("4000", "sales_revenue", "Sales Revenue", "INCOME", "Revenue from sales invoices, excluding GST."),
    ("4100", "other_income", "Other Income", "INCOME", "Income from other business activities."),
    ("4150", "stock_adjustment_gain", "Stock Adjustment Gain", "INCOME", "Value credited for positive manual stock adjustments."),
    ("4160", "round_off_gain", "Round Off Gain", "INCOME", "Positive invoice rounding adjustments."),
    ("5000", "cost_of_goods_sold", "Cost of Goods Sold", "EXPENSE", "Cost of inventory issued against sales."),
    ("5100", "stock_adjustment_loss", "Stock Adjustment Loss", "EXPENSE", "Value charged for negative manual stock adjustments."),
    ("6000", "general_expenses", "General Expenses", "EXPENSE", "General operating expenses."),
    ("6100", "bank_charges", "Bank Charges", "EXPENSE", "Bank and payment processing charges."),
    ("6110", "round_off_loss", "Round Off Loss", "EXPENSE", "Negative invoice rounding adjustments."),
]


class AccountingError(Exception):
    """Validation and business-rule errors for accounting operations."""


def money(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _account_map(session):
    return {a.system_key: a for a in session.scalars(select(Account)).all()}


def seed_chart_of_accounts(session=None):
    owns_session = session is None
    session = session or SessionLocal()
    try:
        existing = {a.system_key for a in session.scalars(select(Account)).all()}
        for code, key, name, account_type, description in DEFAULT_ACCOUNTS:
            if key not in existing:
                session.add(Account(
                    code=code, system_key=key, name=name, account_type=account_type,
                    description=description, is_system=True, is_active=True,
                ))
        session.flush()
        business_id = get_active_business_id()
        if session.get(AccountingSettings, business_id) is None:
            session.add(AccountingSettings(id=business_id, cutover_date=date.today()))
            session.flush()
        if owns_session:
            session.commit()
    except Exception:
        if owns_session:
            session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


def post_journal_in_session(session, *, entry_date, voucher_type, narration, lines,
                            reference_number="", source_key=None):
    """Create a balanced, immutable journal within the caller's transaction."""
    if source_key:
        existing = session.scalar(select(JournalEntry).where(JournalEntry.source_key == source_key))
        if existing is not None:
            return existing.id

    accounts = _account_map(session)
    normalized = []
    total_debit = ZERO
    total_credit = ZERO
    for raw in lines:
        debit = money(raw.get("debit", 0))
        credit = money(raw.get("credit", 0))
        if debit < 0 or credit < 0 or (debit > 0 and credit > 0):
            raise AccountingError("Each journal line must contain either a positive debit or a positive credit, not both.")
        if debit == 0 and credit == 0:
            continue
        key = raw.get("account_key")
        account = accounts.get(key)
        if account is None:
            raise AccountingError(f"Accounting account '{key}' is not configured.")
        normalized.append({
            "account_id": account.id, "debit": debit, "credit": credit,
            "party_type": str(raw.get("party_type", "") or "").upper(),
            "party_id": raw.get("party_id"), "note": str(raw.get("note", "") or "")[:300],
        })
        total_debit += debit
        total_credit += credit

    if len(normalized) < 2 or total_debit <= 0:
        raise AccountingError("A journal must contain at least two non-zero lines.")
    if total_debit != total_credit:
        raise AccountingError(
            f"Journal is not balanced. Debit ₹{total_debit:,.2f}; credit ₹{total_credit:,.2f}."
        )

    entry = JournalEntry(
        voucher_number=f"JV-{(session.scalar(select(func.count(JournalEntry.id))) or 0) + 1:07d}", source_key=source_key,
        voucher_type=str(voucher_type).upper(), entry_date=entry_date,
        reference_number=str(reference_number or "").strip(),
        narration=str(narration or "").strip()[:500],
    )
    session.add(entry)
    session.flush()
    for number, line in enumerate(normalized, start=1):
        session.add(JournalLine(entry_id=entry.id, line_number=number, **line))
    session.flush()
    return entry.id


PAYMENT_METHOD_ACCOUNT_KEYS = {
    "cash": "cash",
    "bank transfer": "bank",
    "upi": "bank",
    "cheque": "bank",
    "card": "bank",
    "other": "bank",
}


def payment_account_key(method):
    """Return the ledger account key for a supported, explicitly selected method.

    Unknown or blank methods are rejected rather than silently treated as bank.
    """
    normalized = " ".join(str(method or "").strip().lower().split())
    account_key = PAYMENT_METHOD_ACCOUNT_KEYS.get(normalized)
    if account_key is None:
        raise AccountingError(
            "Select a valid payment method: Cash, Bank transfer, UPI, Cheque, Card or Other."
        )
    return account_key


def _party_totals(session, ledger_model, fk_name, party_id):
    fk = getattr(ledger_model, fk_name)
    debit, credit = session.execute(
        select(func.coalesce(func.sum(ledger_model.debit), 0),
               func.coalesce(func.sum(ledger_model.credit), 0))
        .where(fk == party_id)
    ).one()
    return Decimal(str(debit or 0)), Decimal(str(credit or 0))


def ensure_accounting_ready():
    """Seed accounts and carry current customer, supplier and stock balances
    into a one-time opening-position journal. Historical invoices and bills
    remain in their original modules; only post-cutover activity is journaled.
    """
    with SessionLocal() as session:
        seed_chart_of_accounts(session)
        accounts = _account_map(session)
        settings = session.get(AccountingSettings, get_active_business_id())
        if settings.opening_migration_completed:
            session.commit()
            return
        cutover = settings.cutover_date

        for customer in session.scalars(select(Customer).order_by(Customer.id)).all():
            source_key = f"opening-position:customer:{customer.id}"
            if session.scalar(select(JournalEntry.id).where(JournalEntry.source_key == source_key)):
                continue
            debit, credit = _party_totals(session, CustomerLedgerEntry, "customer_id", customer.id)
            balance = money(debit - credit)
            if balance > 0:
                lines = [
                    {"account_key": "accounts_receivable", "debit": balance, "party_type": "CUSTOMER", "party_id": customer.id},
                    {"account_key": "opening_equity", "credit": balance},
                ]
            elif balance < 0:
                amount = -balance
                lines = [
                    {"account_key": "opening_equity", "debit": amount},
                    {"account_key": "customer_advances", "credit": amount, "party_type": "CUSTOMER", "party_id": customer.id},
                ]
            else:
                continue
            post_journal_in_session(
                session, entry_date=cutover, voucher_type="OPENING", source_key=source_key,
                reference_number=customer.code,
                narration=f"Customer opening position carried into Accounts — {customer.name}", lines=lines,
            )

        for supplier in session.scalars(select(Supplier).order_by(Supplier.id)).all():
            source_key = f"opening-position:supplier:{supplier.id}"
            if session.scalar(select(JournalEntry.id).where(JournalEntry.source_key == source_key)):
                continue
            debit, credit = _party_totals(session, SupplierLedgerEntry, "supplier_id", supplier.id)
            balance = money(credit - debit)
            if balance > 0:
                lines = [
                    {"account_key": "opening_equity", "debit": balance},
                    {"account_key": "accounts_payable", "credit": balance, "party_type": "SUPPLIER", "party_id": supplier.id},
                ]
            elif balance < 0:
                amount = -balance
                lines = [
                    {"account_key": "supplier_advances", "debit": amount, "party_type": "SUPPLIER", "party_id": supplier.id},
                    {"account_key": "opening_equity", "credit": amount},
                ]
            else:
                continue
            post_journal_in_session(
                session, entry_date=cutover, voucher_type="OPENING", source_key=source_key,
                reference_number=supplier.code,
                narration=f"Supplier opening position carried into Accounts — {supplier.name}", lines=lines,
            )

        if not session.scalar(select(JournalEntry.id).where(JournalEntry.source_key == "opening-position:inventory")):
            stock_rows = session.execute(select(Product.stock_qty, Product.purchase_price)).all()
            stock_value = money(sum(
                (Decimal(str(qty or 0)) * Decimal(str(cost or 0)) for qty, cost in stock_rows),
                Decimal("0"),
            ))
            if stock_value > 0:
                post_journal_in_session(
                    session, entry_date=cutover, voucher_type="OPENING",
                    source_key="opening-position:inventory", reference_number="STOCK-CUTOVER",
                    narration="Inventory value carried forward when Accounts was enabled",
                    lines=[
                        {"account_key": "inventory", "debit": stock_value},
                        {"account_key": "opening_equity", "credit": stock_value},
                    ],
                )
        settings.opening_migration_completed = True
        session.commit()


def _opening_customer_state(amount, balance_type):
    signed = money(amount) if balance_type == "RECEIVABLE" else -money(amount)
    if signed > 0:
        return [
            {"account_key": "accounts_receivable", "debit": signed},
            {"account_key": "opening_equity", "credit": signed},
        ]
    if signed < 0:
        amount = -signed
        return [
            {"account_key": "opening_equity", "debit": amount},
            {"account_key": "customer_advances", "credit": amount},
        ]
    return []


def _opening_supplier_state(amount, balance_type):
    signed = money(amount) if balance_type == "PAYABLE" else -money(amount)
    if signed > 0:
        return [
            {"account_key": "opening_equity", "debit": signed},
            {"account_key": "accounts_payable", "credit": signed},
        ]
    if signed < 0:
        amount = -signed
        return [
            {"account_key": "supplier_advances", "debit": amount},
            {"account_key": "opening_equity", "credit": amount},
        ]
    return []


def post_party_opening_adjustment_in_session(session, *, kind, party_id, old_amount, old_type, new_amount, new_type, party_code=""):
    if session.scalar(select(Account.id).limit(1)) is None:
        return None
    if money(old_amount) == money(new_amount) and old_type == new_type:
        return None
    if kind == "customer":
        old_lines = _opening_customer_state(old_amount, old_type)
        new_lines = _opening_customer_state(new_amount, new_type)
    else:
        old_lines = _opening_supplier_state(old_amount, old_type)
        new_lines = _opening_supplier_state(new_amount, new_type)
    # Reverse old opening-position lines, then apply the new opening position.
    lines = []
    for line in old_lines:
        lines.append({
            "account_key": line["account_key"],
            "debit": line.get("credit", 0), "credit": line.get("debit", 0),
            "party_type": "CUSTOMER" if kind == "customer" else "SUPPLIER",
            "party_id": party_id,
        })
    for line in new_lines:
        copy = dict(line)
        copy["party_type"] = "CUSTOMER" if kind == "customer" else "SUPPLIER"
        copy["party_id"] = party_id
        lines.append(copy)
    if not lines:
        return None
    return post_journal_in_session(
        session, entry_date=date.today(), voucher_type="OPENING_ADJUSTMENT",
        reference_number=party_code,
        source_key=f"party-opening-adjustment:{kind}:{party_id}:{uuid4().hex}",
        narration=f"Opening balance change for {kind} {party_code}", lines=lines,
    )


def record_manual_journal(entry_date, narration, lines, reference_number=""):
    if not str(narration or "").strip():
        raise AccountingError("Journal narration is required.")
    for line in lines:
        key = str(line.get("account_key", ""))
        if key in MANUAL_JOURNAL_PROTECTED_KEYS and (
            money(line.get("debit", 0)) > 0 or money(line.get("credit", 0)) > 0
        ):
            raise AccountingError(
                "This account is controlled by another BizNest module. "
                "Use Inventory, Customers or Suppliers to change its balance."
            )
    with SessionLocal() as session:
        entry_id = post_journal_in_session(
            session, entry_date=entry_date, voucher_type="MANUAL", narration=narration,
            reference_number=reference_number,
            source_key=f"manual:{uuid4().hex}", lines=lines,
        )
        session.commit()
        return entry_id


def list_accounts():
    with SessionLocal() as session:
        accounts = session.scalars(select(Account).order_by(Account.code)).all()
        rows = []
        for account in accounts:
            debit, credit = session.execute(
                select(func.coalesce(func.sum(JournalLine.debit), 0),
                       func.coalesce(func.sum(JournalLine.credit), 0))
                .where(JournalLine.account_id == account.id)
            ).one()
            net = Decimal(str(debit or 0)) - Decimal(str(credit or 0))
            rows.append({
                "id": account.id, "code": account.code, "system_key": account.system_key,
                "name": account.name, "account_type": account.account_type,
                "debit_balance": money(max(net, ZERO)),
                "credit_balance": money(max(-net, ZERO)),
                "balance": money(abs(net)),
                "balance_side": "DR" if net >= 0 else "CR",
                "is_active": account.is_active,
            })
        return rows


def list_account_choices():
    with SessionLocal() as session:
        return [{"id": a.id, "code": a.code, "name": a.name, "account_type": a.account_type,
                 "system_key": a.system_key}
                for a in session.scalars(select(Account).where(Account.is_active.is_(True)).order_by(Account.code)).all()]


def list_manual_journal_account_choices():
    """Return accounts that can safely be used in a manual journal voucher.

    AR/AP, party advances and Inventory are controlled by their respective
    sub-ledgers and must be changed through those workflows.
    """
    with SessionLocal() as session:
        return [
            {"id": a.id, "code": a.code, "name": a.name, "account_type": a.account_type,
             "system_key": a.system_key}
            for a in session.scalars(
                select(Account).where(Account.is_active.is_(True)).order_by(Account.code)
            ).all()
            if a.system_key not in MANUAL_JOURNAL_PROTECTED_KEYS
        ]


def trial_balance(as_of_date=None):
    with SessionLocal() as session:
        accounts = session.scalars(select(Account).where(Account.is_active.is_(True)).order_by(Account.code)).all()
        rows = []
        total_debit = ZERO
        total_credit = ZERO
        for account in accounts:
            stmt = select(
                func.coalesce(func.sum(JournalLine.debit), 0),
                func.coalesce(func.sum(JournalLine.credit), 0),
            ).join(JournalEntry, JournalEntry.id == JournalLine.entry_id).where(
                JournalLine.account_id == account.id
            )
            if as_of_date:
                stmt = stmt.where(JournalEntry.entry_date <= as_of_date)
            debit, credit = session.execute(stmt).one()
            net = Decimal(str(debit or 0)) - Decimal(str(credit or 0))
            debit_balance = money(net) if net > 0 else ZERO
            credit_balance = money(-net) if net < 0 else ZERO
            total_debit += debit_balance
            total_credit += credit_balance
            rows.append({
                "code": account.code, "name": account.name,
                "account_type": account.account_type,
                "debit": debit_balance, "credit": credit_balance,
            })
        return rows, money(total_debit), money(total_credit)


def general_ledger(account_id, start_date=None, end_date=None):
    with SessionLocal() as session:
        account = session.get(Account, account_id)
        if account is None:
            raise AccountingError("Select a valid account.")
        stmt = select(JournalLine, JournalEntry).join(
            JournalEntry, JournalEntry.id == JournalLine.entry_id
        ).where(JournalLine.account_id == account_id).order_by(
            JournalEntry.entry_date, JournalEntry.id, JournalLine.line_number
        )
        rows = session.execute(stmt).all()
        running = ZERO
        result = []
        for line, entry in rows:
            if start_date and entry.entry_date < start_date:
                running += Decimal(str(line.debit or 0)) - Decimal(str(line.credit or 0))
                continue
            if end_date and entry.entry_date > end_date:
                continue
            running += Decimal(str(line.debit or 0)) - Decimal(str(line.credit or 0))
            result.append({
                "date": entry.entry_date, "voucher": entry.voucher_number,
                "type": entry.voucher_type, "reference": entry.reference_number,
                "narration": entry.narration, "debit": money(line.debit),
                "credit": money(line.credit), "balance": money(abs(running)),
                "balance_side": "DR" if running >= 0 else "CR",
            })
        return result


def journal_register(limit=500):
    with SessionLocal() as session:
        entries = session.scalars(select(JournalEntry).order_by(
            JournalEntry.entry_date.desc(), JournalEntry.id.desc()
        ).limit(limit)).all()
        result = []
        for entry in entries:
            debit, credit = session.execute(
                select(func.coalesce(func.sum(JournalLine.debit), 0),
                       func.coalesce(func.sum(JournalLine.credit), 0))
                .where(JournalLine.entry_id == entry.id)
            ).one()
            result.append({
                "id": entry.id, "date": entry.entry_date, "voucher": entry.voucher_number,
                "type": entry.voucher_type, "reference": entry.reference_number,
                "narration": entry.narration, "debit": money(debit), "credit": money(credit),
            })
        return result


def profit_and_loss(start_date=None, end_date=None):
    with SessionLocal() as session:
        accounts = session.scalars(select(Account).where(
            Account.account_type.in_(["INCOME", "EXPENSE"]), Account.is_active.is_(True)
        ).order_by(Account.code)).all()
        income_rows, expense_rows = [], []
        total_income = ZERO
        total_expenses = ZERO
        for account in accounts:
            stmt = select(
                func.coalesce(func.sum(JournalLine.debit), 0),
                func.coalesce(func.sum(JournalLine.credit), 0),
            ).join(JournalEntry, JournalEntry.id == JournalLine.entry_id).where(
                JournalLine.account_id == account.id
            )
            if start_date:
                stmt = stmt.where(JournalEntry.entry_date >= start_date)
            if end_date:
                stmt = stmt.where(JournalEntry.entry_date <= end_date)
            debit, credit = session.execute(stmt).one()
            if account.account_type == "INCOME":
                amount = money(Decimal(str(credit or 0)) - Decimal(str(debit or 0)))
                if amount:
                    income_rows.append({"code": account.code, "name": account.name, "amount": amount})
                    total_income += amount
            else:
                amount = money(Decimal(str(debit or 0)) - Decimal(str(credit or 0)))
                if amount:
                    expense_rows.append({"code": account.code, "name": account.name, "amount": amount})
                    total_expenses += amount
        return {
            "income_rows": income_rows, "expense_rows": expense_rows,
            "total_income": money(total_income), "total_expenses": money(total_expenses),
            "net_profit": money(total_income - total_expenses),
        }


def balance_sheet(as_of_date=None):
    rows, _, _ = trial_balance(as_of_date)
    with SessionLocal() as session:
        account_types = {a.code: a.account_type for a in session.scalars(select(Account)).all()}
    assets, liabilities, equity = [], [], []
    total_assets = total_liabilities = total_equity = ZERO
    for row in rows:
        account_type = account_types[row["code"]]
        if account_type == "ASSET":
            value = money(row["debit"] - row["credit"])
            if value:
                assets.append({"code": row["code"], "name": row["name"], "amount": value})
                total_assets += value
        elif account_type == "LIABILITY":
            value = money(row["credit"] - row["debit"])
            if value:
                liabilities.append({"code": row["code"], "name": row["name"], "amount": value})
                total_liabilities += value
        elif account_type == "EQUITY":
            value = money(row["credit"] - row["debit"])
            if value:
                equity.append({"code": row["code"], "name": row["name"], "amount": value})
                total_equity += value
    pnl = profit_and_loss(end_date=as_of_date)
    current_earnings = pnl["net_profit"]
    if current_earnings:
        equity.append({"code": "CURRENT", "name": "Current period profit / (loss)", "amount": current_earnings})
        total_equity += current_earnings
    return {
        "assets": assets, "liabilities": liabilities, "equity": equity,
        "total_assets": money(total_assets), "total_liabilities": money(total_liabilities),
        "total_equity": money(total_equity),
        "liabilities_and_equity": money(total_liabilities + total_equity),
        "difference": money(total_assets - total_liabilities - total_equity),
    }


def accounting_overview():
    rows, debit, credit = trial_balance()
    sheet = balance_sheet()
    pnl = profit_and_loss()
    return {
        "total_assets": sheet["total_assets"],
        "total_liabilities": sheet["total_liabilities"],
        "total_equity": sheet["total_equity"],
        "income": pnl["total_income"], "expenses": pnl["total_expenses"],
        "net_profit": pnl["net_profit"],
        "trial_debit": debit, "trial_credit": credit,
        "trial_difference": money(debit - credit),
    }
