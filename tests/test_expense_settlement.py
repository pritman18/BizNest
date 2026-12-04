import unittest
from datetime import date
from decimal import Decimal
from tempfile import NamedTemporaryFile

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from biznest.database import Base, configure_tenant_events
from biznest.models import Account, BusinessExpense, BusinessProfile, JournalEntry, JournalLine
import biznest.services.expense_service as expense_service
import biznest.tenant_context as tenant_context


class ExpenseSettlementTests(unittest.TestCase):
    def setUp(self):
        configure_tenant_events()
        self.temp = NamedTemporaryFile(suffix=".db")
        self.engine = create_engine(f"sqlite:///{self.temp.name}", future=True)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)
        self.original_session_local = expense_service.SessionLocal
        self.original_business_id = tenant_context._ACTIVE_BUSINESS_ID
        expense_service.SessionLocal = self.Session
        tenant_context._ACTIVE_BUSINESS_ID = 1
        with self.Session() as session:
            session.add(BusinessProfile(id=1, business_name="Settlement QA"))
            for code, key, name, account_type in [
                ("1000", "cash", "Cash in Hand", "ASSET"),
                ("1010", "bank", "Bank / UPI Account", "ASSET"),
                ("2020", "expense_payables", "Accrued Expense Payables", "LIABILITY"),
                ("6000", "general_expenses", "General Expenses", "EXPENSE"),
            ]:
                session.add(Account(code=code, system_key=key, name=name, account_type=account_type, is_active=True))
            session.commit()

    def tearDown(self):
        expense_service.SessionLocal = self.original_session_local
        tenant_context._ACTIVE_BUSINESS_ID = self.original_business_id
        self.engine.dispose()
        self.temp.close()

    def test_unpaid_expense_settlement_posts_once_and_updates_status(self):
        with self.Session() as session:
            category_id = session.scalar(select(Account.id).where(Account.system_key == "general_expenses"))
        expense_service.create_expense(
            expense_date=date(2026, 11, 30), category_account_id=category_id,
            payee="QA Vendor", description="Unpaid test bill", reference_number="QA-SET-001",
            taxable_amount=1000, payment_status="UNPAID",
        )
        with self.Session() as session:
            expense_id = session.scalar(select(BusinessExpense.id))
        before = expense_service.get_expense_details(expense_id)
        self.assertEqual(before["status"], "UNPAID")
        settlement_voucher = expense_service.settle_expense(
            expense_id=expense_id, payment_date=date(2026, 12, 1), payment_method="UPI"
        )
        after = expense_service.get_expense_details(expense_id)
        self.assertEqual(after["status"], "PAID")
        self.assertEqual(after["settlement_voucher"], settlement_voucher)
        self.assertEqual(after["voucher"], before["voucher"])
        with self.assertRaises(expense_service.ExpenseError):
            expense_service.settle_expense(
                expense_id=expense_id, payment_date=date(2026, 12, 1), payment_method="UPI"
            )
        with self.Session() as session:
            entries = session.scalars(select(JournalEntry).order_by(JournalEntry.id)).all()
            self.assertEqual(len(entries), 2)
            lines = session.scalars(
                select(JournalLine).where(JournalLine.entry_id == entries[1].id).order_by(JournalLine.line_number)
            ).all()
            self.assertEqual([(line.debit, line.credit) for line in lines], [
                (Decimal("1000.00"), Decimal("0.00")),
                (Decimal("0.00"), Decimal("1000.00")),
            ])


    def test_partial_payments_keep_outstanding_until_fully_paid(self):
        with self.Session() as session:
            category_id = session.scalar(select(Account.id).where(Account.system_key == "general_expenses"))
        expense_service.create_expense(
            expense_date=date(2026, 11, 30), category_account_id=category_id,
            payee="QA Vendor", description="Part-paid test bill", reference_number="QA-PART-001",
            taxable_amount=1000, payment_status="UNPAID",
        )
        with self.Session() as session:
            expense_id = session.scalar(select(BusinessExpense.id))
        first = expense_service.settle_expense(
            expense_id=expense_id, payment_date=date(2026, 12, 1),
            payment_method="UPI", amount=400,
        )
        middle = expense_service.get_expense_details(expense_id)
        self.assertEqual(middle["status"], "PARTIAL")
        self.assertEqual(middle["paid"], Decimal("400.00"))
        self.assertEqual(middle["outstanding"], Decimal("600.00"))
        second = expense_service.settle_expense(
            expense_id=expense_id, payment_date=date(2026, 12, 2),
            payment_method="Cash", amount=600,
        )
        final = expense_service.get_expense_details(expense_id)
        self.assertEqual(final["status"], "PAID")
        self.assertEqual(final["paid"], Decimal("1000.00"))
        self.assertEqual(final["outstanding"], Decimal("0.00"))
        self.assertNotEqual(first, second)
        self.assertEqual(len(final["payments"]), 2)


if __name__ == "__main__":
    unittest.main()
