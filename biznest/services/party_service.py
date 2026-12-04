from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..database import SessionLocal
from ..models import (
    Customer, CustomerLedgerEntry, Supplier, SupplierLedgerEntry,
)


class PartyError(Exception):
    """Validation and business-rule errors for customer/supplier records."""


def _money(value, label="opening balance") -> Decimal:
    try:
        amount = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        raise PartyError(f"Enter a valid {label}.")
    if not amount.is_finite() or amount < 0:
        raise PartyError(f"{label.capitalize()} cannot be negative.")
    return amount.quantize(Decimal("0.01"))


def _clean(value):
    return str(value or "").strip()


def _opening_entry(session, model, foreign_key, party_id, amount, direction):
    entry = session.scalar(
        select(model).where(
            getattr(model, foreign_key) == party_id,
            model.entry_type == "OPENING",
        ).limit(1)
    )
    debit = amount if direction == "DEBIT" else Decimal("0.00")
    credit = amount if direction == "CREDIT" else Decimal("0.00")
    if entry is None and amount == 0:
        return
    if entry is None:
        entry = model(
            **{foreign_key: party_id},
            entry_type="OPENING",
            reference_number="OPENING",
            debit=debit,
            credit=credit,
            note="Opening balance entered in party profile",
        )
        session.add(entry)
    else:
        entry.debit = debit
        entry.credit = credit
        entry.note = "Opening balance entered/updated in party profile"


def _balance_maps(session, model, foreign_key):
    rows = session.execute(
        select(
            getattr(model, foreign_key),
            func.coalesce(func.sum(model.debit), 0),
            func.coalesce(func.sum(model.credit), 0),
        ).group_by(getattr(model, foreign_key))
    ).all()
    return {party_id: (Decimal(str(debit or 0)), Decimal(str(credit or 0)))
            for party_id, debit, credit in rows}


def _serialize_party(row, debit, credit, kind):
    # Customer net balance: debit - credit = receivable; negative = advance.
    # Supplier net balance: credit - debit = payable; negative = advance paid.
    balance = debit - credit if kind == "customer" else credit - debit
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "party_type": row.party_type,
        "contact_person": row.contact_person,
        "phone": row.phone,
        "alternate_phone": row.alternate_phone,
        "email": row.email,
        "gstin": row.gstin,
        "billing_address": row.billing_address,
        "shipping_address": row.shipping_address,
        "city": row.city,
        "state": row.state,
        "pincode": row.pincode,
        "opening_balance": row.opening_balance,
        "opening_balance_type": row.opening_balance_type,
        "notes": row.notes,
        "is_active": row.is_active,
        "balance": balance,
        "balance_label": (
            "Settled" if balance == 0 else
            (("Receivable" if balance > 0 else "Advance")
             if kind == "customer" else
             ("Payable" if balance > 0 else "Advance paid"))
        ),
    }


def _list_parties(kind, search=""):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    with SessionLocal() as session:
        statement = select(model).order_by(model.name.asc())
        term = _clean(search)
        if term:
            pattern = f"%{term}%"
            statement = statement.where(or_(
                model.code.ilike(pattern), model.name.ilike(pattern),
                model.contact_person.ilike(pattern), model.phone.ilike(pattern),
                model.alternate_phone.ilike(pattern), model.email.ilike(pattern),
                model.gstin.ilike(pattern), model.city.ilike(pattern),
            ))
        balances = _balance_maps(session, ledger, fk)
        result = []
        for row in session.scalars(statement).all():
            debit, credit = balances.get(row.id, (Decimal("0"), Decimal("0")))
            result.append(_serialize_party(row, debit, credit, kind))
        return result


def list_customers(search=""):
    return _list_parties("customer", search)


def list_suppliers(search=""):
    return _list_parties("supplier", search)


def _get_party(kind, party_id):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    with SessionLocal() as session:
        row = session.get(model, party_id)
        if row is None:
            return None
        totals = session.execute(
            select(func.coalesce(func.sum(ledger.debit), 0),
                   func.coalesce(func.sum(ledger.credit), 0))
            .where(getattr(ledger, fk) == party_id)
        ).one()
        debit, credit = Decimal(str(totals[0] or 0)), Decimal(str(totals[1] or 0))
        return _serialize_party(row, debit, credit, kind)


def get_customer(customer_id):
    return _get_party("customer", customer_id)


def get_supplier(supplier_id):
    return _get_party("supplier", supplier_id)


def _save_party(kind, values, party_id=None):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    prefix = "CUS" if kind == "customer" else "SUP"
    default_direction = "RECEIVABLE" if kind == "customer" else "PAYABLE"

    name = _clean(values.get("name"))
    if not name:
        raise PartyError(f"{kind.capitalize()} name is required.")
    amount = _money(values.get("opening_balance"))
    balance_type = _clean(values.get("opening_balance_type")) or default_direction
    valid_types = {default_direction, "ADVANCE"}
    if balance_type not in valid_types:
        raise PartyError("Choose a valid opening-balance type.")

    fields = [
        "party_type", "contact_person", "phone", "alternate_phone", "email",
        "gstin", "billing_address", "shipping_address", "city", "state",
        "pincode", "notes",
    ]
    with SessionLocal() as session:
        row = session.get(model, party_id) if party_id is not None else None
        if party_id is not None and row is None:
            raise PartyError(f"Selected {kind} no longer exists.")
        is_new = row is None
        old_opening_amount = Decimal("0.00") if is_new else Decimal(str(row.opening_balance or 0))
        old_opening_type = default_direction if is_new else (row.opening_balance_type or default_direction)
        if row is None:
            next_id = (session.scalar(select(func.count(model.id))) or 0) + 1
            row = model(code=f"{prefix}-{next_id:05d}", name=name)
            session.add(row)
            session.flush()
        row.name = name
        row.party_type = _clean(values.get("party_type")) or "Business"
        for field in fields[1:]:
            setattr(row, field, _clean(values.get(field)))
        row.opening_balance = amount
        row.opening_balance_type = balance_type
        try:
            if kind == "customer":
                direction = "DEBIT" if balance_type == "RECEIVABLE" else "CREDIT"
            else:
                direction = "CREDIT" if balance_type == "PAYABLE" else "DEBIT"
            _opening_entry(session, ledger, fk, row.id, amount, direction)
            # Once Accounts has been initialized, party opening-balance changes
            # must also update the general ledger in this same database transaction.
            from .accounting_service import AccountingError, post_party_opening_adjustment_in_session
            post_party_opening_adjustment_in_session(
                session, kind=kind, party_id=row.id, old_amount=old_opening_amount,
                old_type=old_opening_type, new_amount=amount, new_type=balance_type,
                party_code=row.code,
            )
            session.commit()
            return row.id
        except AccountingError as error:
            session.rollback()
            raise PartyError(f"Could not update the Accounts opening balance: {error}") from error
        except IntegrityError:
            session.rollback()
            raise PartyError(f"Could not save {kind}. Please check the record and try again.")


def save_customer(values, customer_id=None):
    return _save_party("customer", values, customer_id)


def save_supplier(values, supplier_id=None):
    return _save_party("supplier", values, supplier_id)


def _set_active(kind, party_id, active):
    model = Customer if kind == "customer" else Supplier
    with SessionLocal() as session:
        row = session.get(model, party_id)
        if row is None:
            raise PartyError(f"{kind.capitalize()} not found.")
        row.is_active = bool(active)
        session.commit()


def set_customer_active(customer_id, active):
    _set_active("customer", customer_id, active)


def set_supplier_active(supplier_id, active):
    _set_active("supplier", supplier_id, active)


def _delete_party(kind, party_id):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    with SessionLocal() as session:
        row = session.get(model, party_id)
        if row is None:
            return
        has_history = session.scalar(
            select(ledger.id).where(getattr(ledger, fk) == party_id).limit(1)
        )
        if has_history:
            raise PartyError(
                f"This {kind} has ledger history and cannot be deleted. "
                "Deactivate the record to retain its account trail."
            )
        session.delete(row)
        session.commit()


def delete_customer(customer_id):
    _delete_party("customer", customer_id)


def delete_supplier(supplier_id):
    _delete_party("supplier", supplier_id)


def _record_entry(kind, party_id, entry_type, debit, credit, reference_number="", note=""):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    debit_value = _money(debit, "debit")
    credit_value = _money(credit, "credit")
    if debit_value == 0 and credit_value == 0:
        raise PartyError("A ledger entry must contain a debit or credit amount.")
    if debit_value > 0 and credit_value > 0:
        raise PartyError("Enter either a debit or a credit for one ledger entry, not both.")
    clean_type = _clean(entry_type)
    if not clean_type:
        raise PartyError("Ledger entry type is required.")
    with SessionLocal() as session:
        if session.get(model, party_id) is None:
            raise PartyError(f"{kind.capitalize()} not found.")
        entry = ledger(
            **{fk: party_id}, entry_type=clean_type.upper(),
            reference_number=_clean(reference_number), debit=debit_value,
            credit=credit_value, note=_clean(note),
        )
        session.add(entry)
        session.commit()
        return entry.id


def record_customer_ledger_entry(customer_id, entry_type, debit=0, credit=0,
                                 reference_number="", note=""):
    return _record_entry("customer", customer_id, entry_type, debit, credit,
                         reference_number, note)


def record_supplier_ledger_entry(supplier_id, entry_type, debit=0, credit=0,
                                 reference_number="", note=""):
    return _record_entry("supplier", supplier_id, entry_type, debit, credit,
                         reference_number, note)


def _history(kind, party_id):
    model = Customer if kind == "customer" else Supplier
    ledger = CustomerLedgerEntry if kind == "customer" else SupplierLedgerEntry
    fk = "customer_id" if kind == "customer" else "supplier_id"
    with SessionLocal() as session:
        if session.get(model, party_id) is None:
            raise PartyError(f"{kind.capitalize()} not found.")
        entries = session.scalars(
            select(ledger).where(getattr(ledger, fk) == party_id)
            .order_by(ledger.created_at.asc(), ledger.id.asc())
        ).all()
        running = Decimal("0.00")
        result = []
        for entry in entries:
            debit = Decimal(str(entry.debit or 0))
            credit = Decimal(str(entry.credit or 0))
            running += (debit - credit) if kind == "customer" else (credit - debit)
            result.append({
                "id": entry.id,
                "date": entry.created_at,
                "entry_type": entry.entry_type,
                "reference_number": entry.reference_number,
                "debit": debit,
                "credit": credit,
                "balance": running,
                "note": entry.note,
            })
        return list(reversed(result))


def customer_history(customer_id):
    return _history("customer", customer_id)


def supplier_history(supplier_id):
    return _history("supplier", supplier_id)


def customer_summary():
    rows = list_customers()
    active = sum(1 for row in rows if row["is_active"])
    receivable = sum((max(Decimal("0"), Decimal(str(row["balance"]))) for row in rows), Decimal("0"))
    advances = sum((max(Decimal("0"), -Decimal(str(row["balance"]))) for row in rows), Decimal("0"))
    return active, receivable, advances


def supplier_summary():
    rows = list_suppliers()
    active = sum(1 for row in rows if row["is_active"])
    payable = sum((max(Decimal("0"), Decimal(str(row["balance"]))) for row in rows), Decimal("0"))
    advances = sum((max(Decimal("0"), -Decimal(str(row["balance"]))) for row in rows), Decimal("0"))
    return active, payable, advances
