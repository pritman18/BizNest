import json

from sqlalchemy import select

from ..database import SessionLocal
from ..models import BusinessPreferences
from ..tenant_context import get_active_business_id


DEFAULT_PREFERENCES = {
    "default_unit": "pcs",
    "inventory_valuation": "Weighted Average",
    "inventory_identifier": "SKU",
    "allow_negative_stock": False,
    "manage_multi_unit": False,
    "enable_manufacturing": False,
    "allow_decimal_quantity": True,
    "allow_sale_price_change": True,
    "round_off_total": True,
    "billing_engine": "Standard Billing",
    "barcode_quick_billing": False,
    "show_item_images": True,
    "sale_price_inclusive_tax": False,
    "credit_limit_warning": True,
    "default_document_type": "GST Invoice",
    "default_item_search": "Item Name",
    "default_sale_linking": "Cash Account",
    "default_receipt_account": "Cash Account",
    "show_last_purchase_price": True,
    "show_last_five_sale_prices": False,
    "print_page_size": "A4",
    "print_invoice_copies": 1,
}


def get_preferences():
    business_id = int(get_active_business_id())
    with SessionLocal() as session:
        row = session.scalar(
            select(BusinessPreferences).where(BusinessPreferences.business_id == business_id)
        )
        result = dict(DEFAULT_PREFERENCES)
        if row:
            try:
                stored = json.loads(row.settings_json or "{}")
                if isinstance(stored, dict):
                    result.update({k: v for k, v in stored.items() if k in DEFAULT_PREFERENCES})
            except (TypeError, json.JSONDecodeError):
                pass
        return result


def save_preferences(values):
    business_id = int(get_active_business_id())
    cleaned = dict(DEFAULT_PREFERENCES)
    for key in cleaned:
        if key in values:
            cleaned[key] = values[key]
    with SessionLocal() as session:
        row = session.scalar(
            select(BusinessPreferences).where(BusinessPreferences.business_id == business_id)
        )
        if row is None:
            row = BusinessPreferences(business_id=business_id, settings_json="{}")
            session.add(row)
        row.settings_json = json.dumps(cleaned, ensure_ascii=False, sort_keys=True)
        session.commit()
    return cleaned
