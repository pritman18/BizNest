from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from ..database import SessionLocal
from ..models import Account, BusinessExpense, ExpensePayment, JournalEntry, JournalLine
from ..tenant_context import get_active_business_id
from .accounting_service import AccountingError, money, payment_account_key, post_journal_in_session


class ExpenseError(Exception):
    pass


def list_expense_categories():
    with SessionLocal() as session:
        return [
            {"id": a.id, "code": a.code, "name": a.name}
            for a in session.scalars(
                select(Account).where(Account.is_active.is_(True), Account.account_type == "EXPENSE")
                .order_by(Account.code)
            ).all()
        ]


def list_expenses(start_date=None, end_date=None):
    with SessionLocal() as session:
        stmt = select(BusinessExpense).order_by(BusinessExpense.expense_date.desc(), BusinessExpense.id.desc())
        if start_date:
            stmt = stmt.where(BusinessExpense.expense_date >= start_date)
        if end_date:
            stmt = stmt.where(BusinessExpense.expense_date <= end_date)
        rows = session.scalars(stmt).all()
        result = []
        for x in rows:
            paid_amount = money(session.scalar(
                select(func.coalesce(func.sum(ExpensePayment.amount), 0))
                .where(ExpensePayment.expense_id == x.id)
            ) or 0)
            if x.payment_status == "PAID" and paid_amount == 0:
                paid_amount = money(x.total_amount)  # legacy full-paid expense before payment history existed
            result.append({
            "id": x.id, "number": x.expense_number, "date": x.expense_date,
            "category": x.category_account.name, "payee": x.payee,
            "description": x.description, "reference": x.reference_number,
            "taxable": money(x.taxable_amount), "gst": money(x.cgst_amount + x.sgst_amount + x.igst_amount),
            "total": money(x.total_amount), "paid": paid_amount,
            "outstanding": money(money(x.total_amount) - paid_amount),
            "status": x.payment_status,
            "method": x.payment_method, "voucher": x.journal_entry.voucher_number,
        })
        return result


def expense_summary(start_date=None, end_date=None):
    rows = list_expenses(start_date, end_date)
    return {"count": len(rows), "total": money(sum((x["total"] for x in rows), Decimal("0"))),
            "paid": money(sum((x["paid"] for x in rows), Decimal("0"))),
            "unpaid": money(sum((x["outstanding"] for x in rows), Decimal("0")))}


def create_expense(*, expense_date, category_account_id, payee, description, reference_number,
                   taxable_amount, gst_rate=0, gst_type="NONE", payment_status="PAID",
                   payment_method="", notes=""):
    taxable = money(taxable_amount)
    rate = Decimal(str(gst_rate or 0))
    if taxable <= 0:
        raise ExpenseError("Enter an expense amount greater than zero.")
    if rate < 0 or rate > 100:
        raise ExpenseError("GST rate must be between 0 and 100%.")
    status = str(payment_status).upper()
    if status not in {"PAID", "UNPAID"}:
        raise ExpenseError("Choose Paid or Unpaid.")
    if status == "PAID":
        payment_key = payment_account_key(payment_method)
    else:
        payment_key = "expense_payables"
        payment_method = "Credit"

    gst_type = str(gst_type or "NONE").upper()
    gst_total = money(taxable * rate / Decimal("100"))
    cgst = sgst = igst = money(0)
    if rate and gst_type == "INTRA":
        cgst = money(gst_total / 2)
        sgst = money(gst_total - cgst)
    elif rate and gst_type == "INTER":
        igst = gst_total
    elif rate and gst_type != "NONE":
        raise ExpenseError("Select a valid GST type.")
    elif rate:
        raise ExpenseError("Choose Intra-state or Inter-state GST when a GST rate is entered.")
    total = money(taxable + gst_total)

    with SessionLocal() as session:
        category = session.get(Account, int(category_account_id))
        if category is None or category.account_type != "EXPENSE" or not category.is_active:
            raise ExpenseError("Select an active expense category.")
        count = session.scalar(select(func.count(BusinessExpense.id))) or 0
        number = f"EXP-{count + 1:06d}"
        lines = [
            {"account_key": "__category__", "debit": taxable},
        ]
        # Resolve the selected category and input-tax accounts directly; journal service validates balance.
        journal_lines = [{"account_id": category.id, "debit": taxable, "credit": 0}]
        accounts = {a.system_key: a for a in session.scalars(select(Account)).all()}
        for key, amount in (("input_cgst", cgst), ("input_sgst", sgst), ("input_igst", igst)):
            if amount:
                account = accounts.get(key)
                if account is None:
                    raise ExpenseError(f"Accounting account {key} is not configured.")
                journal_lines.append({"account_id": account.id, "debit": amount, "credit": 0})
        credit_account = accounts.get(payment_key)
        if credit_account is None:
            raise ExpenseError(f"Payment account {payment_key} is not configured.")
        journal_lines.append({"account_id": credit_account.id, "debit": 0, "credit": total})
        debit_total = sum((x["debit"] for x in journal_lines), Decimal("0"))
        if money(debit_total) != total:
            raise ExpenseError("Expense journal does not balance. Please review GST settings.")
        voucher_no = f"EXPENSE:{get_active_business_id()}:{number}"
        # post_journal_in_session accepts account keys; use temporary generic keys by adding the
        # selected account's system key to the normalized lines.
        post_lines = [{"account_key": category.system_key, "debit": taxable, "note": description}]
        for key, amount in (("input_cgst", cgst), ("input_sgst", sgst), ("input_igst", igst)):
            if amount:
                post_lines.append({"account_key": key, "debit": amount})
        post_lines.append({"account_key": payment_key, "credit": total})
        entry_id = post_journal_in_session(
            session, entry_date=expense_date, voucher_type="EXPENSE",
            narration=(description or f"Expense {number}")[:500],
            reference_number=reference_number or number,
            source_key=voucher_no, lines=post_lines,
        )
        entry = session.get(JournalEntry, entry_id)
        record = BusinessExpense(
            expense_number=number, expense_date=expense_date,
            category_account_id=category.id, payee=(payee or "").strip(),
            description=(description or "").strip(), reference_number=(reference_number or "").strip(),
            taxable_amount=taxable, gst_rate=rate, gst_type=gst_type,
            cgst_amount=cgst, sgst_amount=sgst, igst_amount=igst,
            total_amount=total, payment_status=status, payment_method=payment_method,
            journal_entry_id=entry.id, notes=(notes or "").strip(),
        )
        session.add(record)
        session.commit()
        return number


def get_expense_details(expense_id):
    """Return one expense and its optional settlement voucher for the active business."""
    with SessionLocal() as session:
        expense = session.get(BusinessExpense, int(expense_id))
        if expense is None:
            raise ExpenseError("The selected expense could not be found in the active business.")
        payments = session.scalars(
            select(ExpensePayment).where(ExpensePayment.expense_id == expense.id)
            .order_by(ExpensePayment.payment_date, ExpensePayment.id)
        ).all()
        paid = money(sum((money(p.amount) for p in payments), Decimal("0")))
        if expense.payment_status == "PAID" and paid == 0:
            paid = money(expense.total_amount)  # legacy full-paid expense before payment history existed
        return {
            "id": expense.id,
            "number": expense.expense_number,
            "date": expense.expense_date,
            "category": expense.category_account.name,
            "category_code": expense.category_account.code,
            "payee": expense.payee,
            "description": expense.description,
            "reference": expense.reference_number,
            "taxable": money(expense.taxable_amount),
            "gst": money(expense.cgst_amount + expense.sgst_amount + expense.igst_amount),
            "total": money(expense.total_amount),
            "gst_rate": money(expense.gst_rate),
            "gst_type": expense.gst_type,
            "status": expense.payment_status,
            "method": expense.payment_method,
            "voucher": expense.journal_entry.voucher_number,
            "settlement_voucher": ", ".join(
                session.get(JournalEntry, p.journal_entry_id).voucher_number for p in payments
            ),
            "paid": paid,
            "outstanding": money(money(expense.total_amount) - paid),
            "payments": [
                {"date": p.payment_date, "amount": money(p.amount), "method": p.method,
                 "voucher": session.get(JournalEntry, p.journal_entry_id).voucher_number}
                for p in payments
            ],
            "notes": expense.notes,
        }


def settle_expense(*, expense_id, payment_date, payment_method, amount=None):
    """Record a full or partial payment against an unpaid/part-paid expense."""
    try:
        payment_key = payment_account_key(payment_method)
    except AccountingError as error:
        raise ExpenseError(str(error)) from error

    with SessionLocal() as session:
        expense = session.get(BusinessExpense, int(expense_id))
        if expense is None:
            raise ExpenseError("The selected expense could not be found in the active business.")
        if expense.payment_status not in {"UNPAID", "PARTIAL"}:
            raise ExpenseError("This expense is already fully paid or is not eligible for settlement.")
        if payment_date < expense.expense_date:
            raise ExpenseError("Payment date cannot be earlier than the original expense date.")

        paid_so_far = money(session.scalar(
            select(func.coalesce(func.sum(ExpensePayment.amount), 0))
            .where(ExpensePayment.expense_id == expense.id)
        ) or 0)
        # Backward compatibility: a legacy UNPAID expense has no payment rows.
        outstanding = money(Decimal(str(expense.total_amount)) - paid_so_far)
        payment_amount = money(outstanding if amount is None else amount)
        if payment_amount <= 0:
            raise ExpenseError("Payment amount must be greater than zero.")
        if payment_amount > outstanding:
            raise ExpenseError(f"Payment exceeds the outstanding expense balance of ₹{outstanding:,.2f}.")

        payment_no = (session.scalar(
            select(func.count(ExpensePayment.id)).where(ExpensePayment.expense_id == expense.id)
        ) or 0) + 1
        settlement_source = (
            f"EXPENSE_SETTLEMENT:{get_active_business_id()}:{expense.expense_number}:{payment_no:04d}"
        )
        existing = session.scalar(select(JournalEntry).where(JournalEntry.source_key == settlement_source))
        if existing is not None:
            return existing.voucher_number

        payable = session.scalar(select(Account).where(Account.system_key == "expense_payables"))
        payment_account = session.scalar(select(Account).where(Account.system_key == payment_key))
        if payable is None or payment_account is None:
            raise ExpenseError("The required payable or payment account is not configured.")

        entry_id = post_journal_in_session(
            session,
            entry_date=payment_date,
            voucher_type="EXPENSE_PAYMENT",
            narration=f"Payment {payment_no} of expense {expense.expense_number}"[:500],
            reference_number=expense.reference_number or expense.expense_number,
            source_key=settlement_source,
            lines=[
                {"account_key": "expense_payables", "debit": payment_amount, "note": expense.description},
                {"account_key": payment_key, "credit": payment_amount, "note": str(payment_method)},
            ],
        )
        entry = session.get(JournalEntry, entry_id)
        payment = ExpensePayment(
            expense_id=expense.id, payment_date=payment_date, amount=payment_amount,
            method=str(payment_method), journal_entry_id=entry.id,
        )
        session.add(payment)
        total_paid = money(paid_so_far + payment_amount)
        expense.payment_status = "PAID" if total_paid >= money(expense.total_amount) else "PARTIAL"
        expense.payment_method = str(payment_method)
        session.commit()
        return entry.voucher_number


def expense_category_summary(start_date=None, end_date=None):
    rows = list_expenses(start_date, end_date)
    totals = {}
    for row in rows:
        key = row["category"]
        item = totals.setdefault(key, {"category": key, "count": 0, "total": Decimal("0"),
                                       "paid": Decimal("0"), "outstanding": Decimal("0")})
        item["count"] += 1
        item["total"] += row["total"]
        item["paid"] += row["paid"]
        item["outstanding"] += row["outstanding"]
    return sorted(totals.values(), key=lambda x: x["category"].casefold())
