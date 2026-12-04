from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class TenantMixin:
    """Adds mandatory company ownership to every operational record."""
    business_id: Mapped[int] = mapped_column(ForeignKey("business_profile.id", ondelete="RESTRICT"), nullable=False, index=True)


class BusinessProfile(Base):
    __tablename__ = "business_profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_name: Mapped[str] = mapped_column(String(160), default="")
    owner_name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    address: Mapped[str] = mapped_column(String(500), default="")
    gstin: Mapped[str] = mapped_column(String(20), default="")
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    logo_path: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class ProductCategory(TenantMixin, Base):
    __tablename__ = "product_categories"
    __table_args__ = (UniqueConstraint("business_id", "name", name="uq_product_categories_business_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="")
    products: Mapped[list["Product"]] = relationship(back_populates="category")


class Product(TenantMixin, Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("business_id", "sku", name="uq_products_business_sku"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True
    )
    unit: Mapped[str] = mapped_column(String(24), default="pcs")
    purchase_price: Mapped[object] = mapped_column(Numeric(14, 4), default=0)
    selling_price: Mapped[object] = mapped_column(Numeric(12, 2), default=0)
    stock_qty: Mapped[object] = mapped_column(Numeric(14, 3), default=0)
    low_stock_level: Mapped[object] = mapped_column(Numeric(14, 3), default=0)
    barcode: Mapped[str] = mapped_column(String(100), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())

    category: Mapped[ProductCategory | None] = relationship(back_populates="products")


class StockMovement(TenantMixin, Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[object] = mapped_column(Numeric(14, 3), nullable=False)
    stock_before: Mapped[object] = mapped_column(Numeric(14, 3), nullable=False)
    stock_after: Mapped[object] = mapped_column(Numeric(14, 3), nullable=False)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now(), index=True)


class Customer(TenantMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_customers_business_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    party_type: Mapped[str] = mapped_column(String(24), default="Business")
    contact_person: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(40), default="", index=True)
    alternate_phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    gstin: Mapped[str] = mapped_column(String(20), default="", index=True)
    billing_address: Mapped[str] = mapped_column(Text, default="")
    shipping_address: Mapped[str] = mapped_column(Text, default="")
    city: Mapped[str] = mapped_column(String(100), default="", index=True)
    state: Mapped[str] = mapped_column(String(100), default="")
    pincode: Mapped[str] = mapped_column(String(12), default="")
    opening_balance: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    opening_balance_type: Mapped[str] = mapped_column(String(20), default="RECEIVABLE")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[object | None] = mapped_column(DateTime, onupdate=func.now())

    ledger_entries: Mapped[list["CustomerLedgerEntry"]] = relationship(
        back_populates="customer", order_by="CustomerLedgerEntry.id", passive_deletes=True
    )


class Supplier(TenantMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_suppliers_business_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    party_type: Mapped[str] = mapped_column(String(24), default="Business")
    contact_person: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(40), default="", index=True)
    alternate_phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    gstin: Mapped[str] = mapped_column(String(20), default="", index=True)
    billing_address: Mapped[str] = mapped_column(Text, default="")
    shipping_address: Mapped[str] = mapped_column(Text, default="")
    city: Mapped[str] = mapped_column(String(100), default="", index=True)
    state: Mapped[str] = mapped_column(String(100), default="")
    pincode: Mapped[str] = mapped_column(String(12), default="")
    opening_balance: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    opening_balance_type: Mapped[str] = mapped_column(String(20), default="PAYABLE")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[object | None] = mapped_column(DateTime, onupdate=func.now())

    ledger_entries: Mapped[list["SupplierLedgerEntry"]] = relationship(
        back_populates="supplier", order_by="SupplierLedgerEntry.id", passive_deletes=True
    )


class CustomerLedgerEntry(TenantMixin, Base):
    __tablename__ = "customer_ledger_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_number: Mapped[str] = mapped_column(String(80), default="")
    debit: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    credit: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now(), index=True)

    customer: Mapped[Customer] = relationship(back_populates="ledger_entries")


class SupplierLedgerEntry(TenantMixin, Base):
    __tablename__ = "supplier_ledger_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_number: Mapped[str] = mapped_column(String(80), default="")
    debit: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    credit: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now(), index=True)

    supplier: Mapped[Supplier] = relationship(back_populates="ledger_entries")


class PurchaseBill(TenantMixin, Base):
    __tablename__ = "purchase_bills"
    __table_args__ = (UniqueConstraint("business_id", "bill_number", name="uq_purchase_bills_business_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bill_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True)
    supplier_invoice_number: Mapped[str] = mapped_column(String(80), default="")
    bill_date: Mapped[object] = mapped_column(Date, nullable=False)
    due_date: Mapped[object | None] = mapped_column(Date, nullable=True)
    supply_type: Mapped[str] = mapped_column(String(16), default="INTRA")
    subtotal: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    discount_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    taxable_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    cgst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    sgst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    igst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    grand_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class PurchaseBillItem(TenantMixin, Base):
    __tablename__ = "purchase_bill_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("purchase_bills.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    sku_snapshot: Mapped[str] = mapped_column(String(60), default="")
    product_name_snapshot: Mapped[str] = mapped_column(String(180), default="")
    unit: Mapped[str] = mapped_column(String(24), default="pcs")
    quantity: Mapped[object] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    discount_percent: Mapped[object] = mapped_column(Numeric(7, 3), default=0)
    discount_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    taxable_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    gst_rate: Mapped[object] = mapped_column(Numeric(7, 3), default=0)
    cgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    sgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    igst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    line_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)


class PurchasePayment(TenantMixin, Base):
    __tablename__ = "purchase_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("purchase_bills.id", ondelete="RESTRICT"), nullable=False, index=True)
    payment_date: Mapped[object] = mapped_column(Date, nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(32), default="Cash")
    reference_number: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class SalesInvoice(TenantMixin, Base):
    __tablename__ = "sales_invoices"
    __table_args__ = (UniqueConstraint("business_id", "invoice_number", name="uq_sales_invoices_business_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True)
    customer_reference: Mapped[str] = mapped_column(String(80), default="")
    invoice_date: Mapped[object] = mapped_column(Date, nullable=False)
    due_date: Mapped[object | None] = mapped_column(Date, nullable=True)
    supply_type: Mapped[str] = mapped_column(String(16), default="INTRA")
    subtotal: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    discount_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    taxable_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    cgst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    sgst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    igst_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    grand_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    round_off_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())
    is_cancelled: Mapped[bool] = mapped_column(
    Boolean, default=False, server_default="0", nullable=False
)
    cancelled_at: Mapped[object | None] = mapped_column(Date, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

class SalesInvoiceItem(TenantMixin, Base):
    __tablename__ = "sales_invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("sales_invoices.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    sku_snapshot: Mapped[str] = mapped_column(String(60), default="")
    product_name_snapshot: Mapped[str] = mapped_column(String(180), default="")
    unit: Mapped[str] = mapped_column(String(24), default="pcs")
    quantity: Mapped[object] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    discount_percent: Mapped[object] = mapped_column(Numeric(7, 3), default=0)
    discount_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    taxable_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    gst_rate: Mapped[object] = mapped_column(Numeric(7, 3), default=0)
    cgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    sgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    igst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    line_total: Mapped[object] = mapped_column(Numeric(14, 2), default=0)


class SalesReceipt(TenantMixin, Base):
    __tablename__ = "sales_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("sales_invoices.id", ondelete="RESTRICT"), nullable=False, index=True)
    receipt_date: Mapped[object] = mapped_column(Date, nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(32), default="Cash")
    reference_number: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())



class AccountingSettings(TenantMixin, Base):
    __tablename__ = "accounting_settings"
    __table_args__ = (UniqueConstraint("business_id", name="uq_accounting_settings_business"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cutover_date: Mapped[object] = mapped_column(Date, nullable=False)
    opening_migration_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class Account(TenantMixin, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_accounts_business_code"),
        UniqueConstraint("business_id", "system_key", name="uq_accounts_business_system_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    system_key: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    account_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class JournalEntry(TenantMixin, Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("business_id", "voucher_number", name="uq_journal_entries_business_voucher"),
        UniqueConstraint("business_id", "source_key", name="uq_journal_entries_business_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    voucher_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source_key: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    voucher_type: Mapped[str] = mapped_column(String(24), nullable=False, default="JOURNAL")
    entry_date: Mapped[object] = mapped_column(Date, nullable=False, index=True)
    reference_number: Mapped[str] = mapped_column(String(100), default="")
    narration: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan", order_by="JournalLine.line_number"
    )


class JournalLine(TenantMixin, Base):
    __tablename__ = "journal_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    debit: Mapped[object] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    credit: Mapped[object] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    party_type: Mapped[str] = mapped_column(String(16), default="")
    party_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    note: Mapped[str] = mapped_column(String(300), default="")

    entry: Mapped[JournalEntry] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship()


class BusinessExpense(TenantMixin, Base):
    __tablename__ = "business_expenses"
    __table_args__ = (UniqueConstraint("business_id", "expense_number", name="uq_business_expenses_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expense_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    expense_date: Mapped[object] = mapped_column(Date, nullable=False, index=True)
    category_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    payee: Mapped[str] = mapped_column(String(180), default="")
    description: Mapped[str] = mapped_column(String(500), default="")
    reference_number: Mapped[str] = mapped_column(String(100), default="")
    taxable_amount: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    gst_rate: Mapped[object] = mapped_column(Numeric(5, 2), default=0)
    gst_type: Mapped[str] = mapped_column(String(12), default="NONE")
    cgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    sgst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    igst_amount: Mapped[object] = mapped_column(Numeric(14, 2), default=0)
    total_amount: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    payment_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PAID")
    payment_method: Mapped[str] = mapped_column(String(32), default="")
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())

    category_account: Mapped["Account"] = relationship()
    journal_entry: Mapped["JournalEntry"] = relationship()


class ExpensePayment(TenantMixin, Base):
    __tablename__ = "expense_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expense_id: Mapped[int] = mapped_column(ForeignKey("business_expenses.id", ondelete="RESTRICT"), nullable=False, index=True)
    payment_date: Mapped[object] = mapped_column(Date, nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(32), default="Cash")
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, server_default=func.now())


class BusinessPreferences(Base):
    """Persisted configuration for one business workspace."""
    __tablename__ = "business_preferences"
    __table_args__ = (UniqueConstraint("business_id", name="uq_business_preferences_business"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("business_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[object] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
