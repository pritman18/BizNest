from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..database import SessionLocal
from ..models import Account, Product, ProductCategory, StockMovement


class InventoryError(Exception):
    """A validation or business-rule error in inventory operations."""


def _post_inventory_journal(session, **kwargs):
    from .accounting_service import AccountingError, post_journal_in_session
    try:
        return post_journal_in_session(session, **kwargs)
    except AccountingError as error:
        raise InventoryError(f"Accounting posting failed: {error}") from error


def _decimal(value, field_name: str) -> Decimal:
    try:
        result = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        raise InventoryError(f"Enter a valid value for {field_name}.")
    if not result.is_finite() or result < 0:
        raise InventoryError(f"{field_name.capitalize()} cannot be negative.")
    return result


def list_categories() -> list[dict]:
    with SessionLocal() as session:
        rows = session.scalars(select(ProductCategory).order_by(ProductCategory.name)).all()
        return [{"id": row.id, "name": row.name, "description": row.description} for row in rows]


def add_category(name: str, description: str = "") -> None:
    clean_name = name.strip()
    if not clean_name:
        raise InventoryError("Category name is required.")
    with SessionLocal() as session:
        exists = session.scalar(
            select(ProductCategory.id).where(func.lower(ProductCategory.name) == clean_name.lower())
        )
        if exists:
            raise InventoryError("A category with that name already exists.")
        session.add(ProductCategory(name=clean_name, description=description.strip()))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise InventoryError("Could not create the category. Check that its name is unique.")


def rename_category(category_id: int, name: str) -> None:
    clean_name = name.strip()
    if not clean_name:
        raise InventoryError("Category name is required.")
    with SessionLocal() as session:
        category = session.get(ProductCategory, category_id)
        if category is None:
            raise InventoryError("Category not found.")
        duplicate = session.scalar(
            select(ProductCategory.id).where(
                func.lower(ProductCategory.name) == clean_name.lower(),
                ProductCategory.id != category_id,
            )
        )
        if duplicate:
            raise InventoryError("A category with that name already exists.")
        category.name = clean_name
        session.commit()


def delete_category(category_id: int) -> None:
    with SessionLocal() as session:
        category = session.get(ProductCategory, category_id)
        if category is None:
            return
        # Products are retained; they simply become uncategorized.
        for product in category.products:
            product.category_id = None
        session.delete(category)
        session.commit()


def list_products(search: str = "") -> list[dict]:
    with SessionLocal() as session:
        statement = select(Product).order_by(Product.name.asc())
        term = search.strip()
        if term:
            pattern = f"%{term}%"
            statement = statement.where(
                or_(Product.name.ilike(pattern), Product.sku.ilike(pattern), Product.barcode.ilike(pattern))
            )
        rows = session.scalars(statement).all()
        return [
            {
                "id": p.id,
                "sku": p.sku,
                "name": p.name,
                "category_id": p.category_id,
                "category": p.category.name if p.category else "Uncategorized",
                "unit": p.unit,
                "purchase_price": p.purchase_price,
                "selling_price": p.selling_price,
                "stock_qty": p.stock_qty,
                "low_stock_level": p.low_stock_level,
                "barcode": p.barcode,
                "description": p.description,
            }
            for p in rows
        ]


def save_product(values: dict, product_id: int | None = None) -> int:
    sku = str(values.get("sku", "")).strip()
    name = str(values.get("name", "")).strip()
    if not sku:
        raise InventoryError("SKU is required.")
    if not name:
        raise InventoryError("Product name is required.")

    purchase_price = _decimal(values.get("purchase_price"), "purchase price")
    selling_price = _decimal(values.get("selling_price"), "selling price")
    low_stock_level = _decimal(values.get("low_stock_level"), "low-stock level")
    opening_stock = _decimal(values.get("opening_stock"), "opening stock") if not product_id else Decimal("0")

    with SessionLocal() as session:
        product = session.get(Product, product_id) if product_id else Product()
        if product_id and product is None:
            raise InventoryError("The selected product no longer exists.")
        old_stock_value = (
            Decimal(str(product.stock_qty or 0)) * Decimal(str(product.purchase_price or 0))
            if product_id else Decimal("0")
        )

        product.sku = sku
        product.name = name
        product.category_id = values.get("category_id") or None
        product.unit = str(values.get("unit", "pcs")).strip() or "pcs"
        product.purchase_price = purchase_price
        product.selling_price = selling_price
        product.low_stock_level = low_stock_level
        product.barcode = str(values.get("barcode", "")).strip()
        product.description = str(values.get("description", "")).strip()

        if not product_id:
            product.stock_qty = opening_stock
            session.add(product)
            session.flush()
            if opening_stock > 0:
                session.add(
                    StockMovement(
                        product_id=product.id,
                        movement_type="OPENING",
                        quantity=opening_stock,
                        stock_before=Decimal("0"),
                        stock_after=opening_stock,
                        note="Opening stock entered while creating product",
                    )
                )
                from .accounting_service import money as accounting_money
                if session.scalar(select(Account.id).limit(1)) is not None:
                    opening_value = accounting_money(opening_stock * purchase_price)
                    if opening_value > 0:
                        _post_inventory_journal(
                            session, entry_date=date.today(),
                            voucher_type="STOCK_OPENING", source_key=f"product-opening-stock:{product.id}",
                            reference_number=product.sku,
                            narration=f"Opening stock for {product.name}",
                            lines=[
                                {"account_key": "inventory", "debit": opening_value},
                                {"account_key": "opening_equity", "credit": opening_value},
                            ],
                        )
        if product_id and session.scalar(select(Account.id).limit(1)) is not None:
            new_stock_value = Decimal(str(product.stock_qty or 0)) * Decimal(str(product.purchase_price or 0))
            delta = (new_stock_value - old_stock_value).quantize(Decimal("0.01"))
            if delta != 0:
                if delta > 0:
                    cost_lines = [
                        {"account_key": "inventory", "debit": delta},
                        {"account_key": "stock_adjustment_gain", "credit": delta},
                    ]
                else:
                    amount = -delta
                    cost_lines = [
                        {"account_key": "stock_adjustment_loss", "debit": amount},
                        {"account_key": "inventory", "credit": amount},
                    ]
                _post_inventory_journal(
                    session, entry_date=date.today(),
                    voucher_type="INVENTORY_REVALUATION", reference_number=product.sku,
                    narration=f"Inventory cost revaluation for {product.name}",
                    source_key=f"product-cost-edit:{product.id}:{uuid4().hex}", lines=cost_lines,
                )
        try:
            session.commit()
            return product.id
        except IntegrityError:
            session.rollback()
            raise InventoryError("That SKU is already in use. Please enter a unique SKU.")


def adjust_stock(product_id: int, quantity, direction: str, note: str = "") -> None:
    qty = _decimal(quantity, "quantity")
    if qty <= 0:
        raise InventoryError("Quantity must be greater than zero.")
    if direction not in {"IN", "OUT"}:
        raise InventoryError("Unsupported stock adjustment type.")

    with SessionLocal() as session:
        product = session.get(Product, product_id)
        if product is None:
            raise InventoryError("Product not found.")
        before = Decimal(str(product.stock_qty or 0))
        after = before + qty if direction == "IN" else before - qty
        if after < 0:
            raise InventoryError(f"Insufficient stock. Available quantity: {before} {product.unit}.")
        product.stock_qty = after
        session.add(
            StockMovement(
                product_id=product_id,
                movement_type=direction,
                quantity=qty,
                stock_before=before,
                stock_after=after,
                note=note.strip(),
            )
        )
        if session.scalar(select(Account.id).limit(1)) is not None:
            from .accounting_service import money as accounting_money
            # Value each adjustment at the product's current average purchase cost.
            before_value = accounting_money(before * Decimal(str(product.purchase_price or 0)))
            after_value = accounting_money(after * Decimal(str(product.purchase_price or 0)))
            value_delta = after_value - before_value
            if value_delta > 0:
                adjustment_lines = [
                    {"account_key": "inventory", "debit": value_delta},
                    {"account_key": "stock_adjustment_gain", "credit": value_delta},
                ]
            elif value_delta < 0:
                amount = -value_delta
                adjustment_lines = [
                    {"account_key": "stock_adjustment_loss", "debit": amount},
                    {"account_key": "inventory", "credit": amount},
                ]
            else:
                adjustment_lines = []
            if adjustment_lines:
                _post_inventory_journal(
                    session, entry_date=date.today(),
                    voucher_type="STOCK_ADJUSTMENT", reference_number=product.sku,
                    narration=note.strip() or f"Manual stock {direction.lower()} for {product.name}",
                    source_key=f"stock-adjustment:{product_id}:{uuid4().hex}", lines=adjustment_lines,
                )
        session.commit()


def delete_product(product_id: int) -> None:
    with SessionLocal() as session:
        product = session.get(Product, product_id)
        if product is None:
            return
        has_history = session.scalar(
            select(StockMovement.id).where(StockMovement.product_id == product_id).limit(1)
        )
        if has_history:
            raise InventoryError(
                "This product has stock movement history and cannot be deleted. "
                "Keep it for audit purposes; you can edit its details instead."
            )
        session.delete(product)
        session.commit()


def list_stock_movements(product_id: int | None = None, limit: int = 300) -> list[dict]:
    with SessionLocal() as session:
        statement = (
            select(StockMovement, Product)
            .join(Product, Product.id == StockMovement.product_id)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(limit)
        )
        if product_id is not None:
            statement = statement.where(StockMovement.product_id == product_id)
        rows = session.execute(statement).all()
        return [
            {
                "id": movement.id,
                "date": movement.created_at,
                "sku": product.sku,
                "product": product.name,
                "type": movement.movement_type,
                "quantity": movement.quantity,
                "before": movement.stock_before,
                "after": movement.stock_after,
                "note": movement.note,
            }
            for movement, product in rows
        ]


def inventory_summary() -> tuple[int, int, Decimal]:
    with SessionLocal() as session:
        total = session.scalar(select(func.count(Product.id))) or 0
        low_stock = session.scalar(
            select(func.count(Product.id)).where(
                or_(
                    Product.stock_qty <= 0,
                    and_(Product.low_stock_level > 0, Product.stock_qty <= Product.low_stock_level),
                )
            )
        ) or 0
        values = session.execute(select(Product.stock_qty, Product.purchase_price)).all()
        valuation = sum(
            (Decimal(str(qty or 0)) * Decimal(str(cost or 0)) for qty, cost in values),
            Decimal("0"),
        )
        return total, low_stock, valuation
