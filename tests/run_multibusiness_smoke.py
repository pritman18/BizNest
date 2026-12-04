"""Disposable, data-only tenant/isolation smoke test for BizNest 2.4.0."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import sys
from datetime import date


# Set LOCALAPPDATA before importing BizNest so its SQLite DB is disposable.
_TEMP = tempfile.TemporaryDirectory(prefix="biznest_24_smoke_")
os.environ["LOCALAPPDATA"] = str(Path(_TEMP.name) / "LocalAppData")
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from biznest.database import SessionLocal, initialize_database  # noqa: E402
from biznest.models import Account, Product, StockMovement  # noqa: E402
from biznest.tenant_context import get_active_business_id, set_active_business_id  # noqa: E402
from biznest.services.accounting_service import DEFAULT_ACCOUNTS, trial_balance  # noqa: E402
from biznest.services.business_service import create_business, get_business, save_business  # noqa: E402
from biznest.services.inventory_service import add_category, list_products, save_product  # noqa: E402
from biznest.services.party_service import list_customers, list_suppliers, save_customer, save_supplier  # noqa: E402
from biznest.services.purchase_service import create_purchase_bill, list_purchase_bills  # noqa: E402
from biznest.services.sales_service import create_sales_invoice, list_sales_invoices  # noqa: E402


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"PASS — {message}")


def main():
    initialize_database()
    first = get_business()
    check(first is not None and first.id == 1, "fresh database reserves first business profile")
    save_business({"business_name": "Smoke Test Business A", "currency": "INR"})

    add_category("General")
    product_a = save_product({
        "sku": "DUP-SKU", "name": "A Product", "unit": "pcs",
        "purchase_price": "100", "selling_price": "150",
        "low_stock_level": "0", "opening_stock": "0",
    })
    customer_a = save_customer({"name": "A Customer", "opening_balance": "0"})
    supplier_a = save_supplier({"name": "A Supplier", "opening_balance": "0"})

    business_b = create_business({"business_name": "Smoke Test Business B", "currency": "INR"})
    check(business_b == 2 and get_active_business_id() == 2, "second business is created and selected")
    with SessionLocal() as session:
        check(session.scalar(select(func.count(Account.id))) == len(DEFAULT_ACCOUNTS), "second business receives its own chart of accounts")
        check(session.scalar(select(func.count(Product.id))) == 0, "second business starts with no products")

    add_category("General")
    product_b = save_product({
        "sku": "DUP-SKU", "name": "B Product", "unit": "pcs",
        "purchase_price": "100", "selling_price": "150",
        "low_stock_level": "0", "opening_stock": "0",
    })
    customer_b = save_customer({"name": "B Customer", "opening_balance": "0"})
    supplier_b = save_supplier({"name": "B Supplier", "opening_balance": "0"})
    check(len(list_products()) == 1 and list_products()[0]["name"] == "B Product", "same SKU is allowed in separate businesses")
    check(list_customers()[0]["code"] == "CUS-00001", "customer codes are scoped per business")
    check(list_suppliers()[0]["code"] == "SUP-00001", "supplier codes are scoped per business")

    _, purchase_number = create_purchase_bill({
        "supplier_id": supplier_b, "bill_date": date(2026, 11, 28),
        "supply_type": "INTRA", "initial_payment": "0",
        "items": [{"product_id": product_b, "quantity": "10", "unit_cost": "100",
                   "discount_percent": "0", "gst_rate": "18"}],
    })
    _, sales_number = create_sales_invoice({
        "customer_id": customer_b, "invoice_date": date(2026, 11, 28),
        "supply_type": "INTRA", "initial_receipt": "0",
        "items": [{"product_id": product_b, "quantity": "2", "unit_price": "150",
                   "discount_percent": "0", "gst_rate": "18"}],
    })
    check(purchase_number == "PUR-000001", "purchase numbering starts independently")
    check(sales_number == "SAL-000001", "sales numbering starts independently")
    check(len(list_purchase_bills()) == 1 and len(list_sales_invoices()) == 1, "purchase/sales services remain tenant-scoped")
    trial_rows, debits, credits = trial_balance()
    check(debits == credits and debits > 0, "second business trial balance remains balanced")
    with SessionLocal() as session:
        product = session.get(Product, product_b)
        check(product.stock_qty == 8, "purchase and sales update only the active business inventory")

    set_active_business_id(1)
    check(len(list_products()) == 1 and list_products()[0]["name"] == "A Product", "switching back restores only business A data")
    with SessionLocal() as session:
        product_a_record = session.get(Product, product_a)
        check(product_a_record is not None and product_a_record.business_id == 1, "business A product retains its ownership")

    set_active_business_id(2)
    cross_reference_blocked = False
    try:
        with SessionLocal() as session:
            session.add(StockMovement(
                product_id=product_a, movement_type="IN", quantity=1,
                stock_before=0, stock_after=1, note="must be blocked",
            ))
            session.commit()
    except IntegrityError:
        cross_reference_blocked = True
    check(cross_reference_blocked, "database trigger blocks cross-business product references")

    set_active_business_id(1)
    check(list_customers()[0]["id"] == customer_a and list_suppliers()[0]["id"] == supplier_a,
          "original business customer/supplier records stay separate")
    print("\nALL MULTI-BUSINESS SMOKE TESTS PASSED")


if __name__ == "__main__":
    main()
