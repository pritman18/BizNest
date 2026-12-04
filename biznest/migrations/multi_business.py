"""One-time, backup-first migration from BizNest 2.3 to tenant-aware storage."""
from __future__ import annotations
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import shutil
import sqlite3

from sqlalchemy import Engine, create_engine

SCHEMA_VERSION = 241
TENANT_TABLES = {
    "product_categories", "products", "stock_movements", "customers", "suppliers",
    "customer_ledger_entries", "supplier_ledger_entries", "purchase_bills",
    "purchase_bill_items", "purchase_payments", "sales_invoices", "sales_invoice_items",
    "sales_receipts", "accounting_settings", "accounts", "journal_entries", "journal_lines",
}

# Each child reference must resolve to a parent belonging to the same business.
TENANT_REFERENCES = {
    "products": [("category_id", "product_categories", True)],
    "stock_movements": [("product_id", "products", False)],
    "customer_ledger_entries": [("customer_id", "customers", False)],
    "supplier_ledger_entries": [("supplier_id", "suppliers", False)],
    "purchase_bills": [("supplier_id", "suppliers", False)],
    "purchase_bill_items": [("bill_id", "purchase_bills", False), ("product_id", "products", False)],
    "purchase_payments": [("bill_id", "purchase_bills", False)],
    "sales_invoices": [("customer_id", "customers", False)],
    "sales_invoice_items": [("invoice_id", "sales_invoices", False), ("product_id", "products", False)],
    "sales_receipts": [("invoice_id", "sales_invoices", False)],
    "journal_lines": [("entry_id", "journal_entries", False), ("account_id", "accounts", False)],
}


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}

def _ensure_sales_invoice_cancellation_columns(conn: sqlite3.Connection) -> None:
    """Add cancellation fields to existing sales invoice tables."""
    existing = _columns(conn, "sales_invoices")

    required = {
        "is_cancelled": "BOOLEAN NOT NULL DEFAULT 0",
        "cancelled_at": "DATE",
        "cancellation_reason": "TEXT",
    }

    for column, definition in required.items():
        if column not in existing:
            conn.execute(
                f'ALTER TABLE "sales_invoices" '
                f'ADD COLUMN "{column}" {definition}'
            )

    conn.commit()

def _install_tenant_triggers(conn: sqlite3.Connection) -> None:
    for table in sorted(TENANT_TABLES):
        registry_insert = f"trg_tenant_{table}_registry_insert"
        registry_update = f"trg_tenant_{table}_registry_update"
        conn.execute(f'''CREATE TRIGGER IF NOT EXISTS "{registry_insert}"
            BEFORE INSERT ON "{table}"
            WHEN NOT EXISTS (SELECT 1 FROM business_profile b WHERE b.id = NEW.business_id)
            BEGIN SELECT RAISE(ABORT, 'Unknown business_id'); END''')
        conn.execute(f'''CREATE TRIGGER IF NOT EXISTS "{registry_update}"
            BEFORE UPDATE OF business_id ON "{table}"
            WHEN OLD.business_id <> NEW.business_id
            BEGIN SELECT RAISE(ABORT, 'Business ownership is immutable'); END''')

    for child, refs in TENANT_REFERENCES.items():
        for column, parent, nullable in refs:
            predicate = f"NEW.{column} IS NOT NULL AND " if nullable else ""
            for action, event in (("INSERT", "INSERT"), ("UPDATE", f"UPDATE OF {column}, business_id")):
                name = f"trg_tenant_{child}_{column}_{action.lower()}"
                conn.execute(f'''CREATE TRIGGER IF NOT EXISTS "{name}"
                    BEFORE {event} ON "{child}"
                    WHEN {predicate}NOT EXISTS (
                        SELECT 1 FROM "{parent}" p
                        WHERE p.id = NEW."{column}" AND p.business_id = NEW.business_id
                    )
                    BEGIN
                        SELECT RAISE(ABORT, 'Cross-business reference blocked: {child}.{column}');
                    END''')

    # JournalLine.party_id is polymorphic and therefore needs explicit checks.
    for party_type, parent in (("CUSTOMER", "customers"), ("SUPPLIER", "suppliers")):
        for action, event in (("INSERT", "INSERT"), ("UPDATE", "UPDATE OF party_id, party_type, business_id")):
            name = f"trg_tenant_journal_lines_party_{party_type.lower()}_{action.lower()}"
            conn.execute(f'''CREATE TRIGGER IF NOT EXISTS "{name}"
                BEFORE {event} ON journal_lines
                WHEN NEW.party_type = '{party_type}' AND NEW.party_id IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM "{parent}" p
                    WHERE p.id = NEW.party_id AND p.business_id = NEW.business_id
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'Cross-business journal party reference blocked');
                END''')
    conn.commit()


def _integrity_check(conn: sqlite3.Connection) -> None:
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed: {integrity}")
    foreign_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_errors:
        raise RuntimeError(f"Foreign-key validation failed: {foreign_errors[:5]}")


def ensure_multi_business_schema(engine: Engine, metadata) -> Path | None:
    """Create a new schema or migrate a 2.3 database with a verified backup.

    Returns the backup path for a legacy migration, otherwise None.
    """
    db_path = Path(engine.url.database)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if not db_path.exists() or db_path.stat().st_size == 0:
        metadata.create_all(engine)
        with sqlite3.connect(db_path) as conn:
            _install_tenant_triggers(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()
        return None

    with closing(sqlite3.connect(db_path)) as source_check:
        names = _table_names(source_check)
        if not names:
            metadata.create_all(engine)
            with sqlite3.connect(db_path) as conn:
                _install_tenant_triggers(conn)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                conn.commit()
            return None
        if "business_profile" not in names:
            raise RuntimeError(
                "The database does not contain a BizNest business profile table. "
                "No migration was performed; restore a supported BizNest 2.3 database backup."
            )
        missing_tenant_tables = TENANT_TABLES - names
        if missing_tenant_tables:
            # Fail closed rather than allowing create_all() to leave some legacy
            # tables without tenant columns and accidentally expose shared data.
            missing = ", ".join(sorted(missing_tenant_tables))
            raise RuntimeError(
                "This database is older than the supported BizNest 2.3 schema or is incomplete. "
                f"Missing tables: {missing}. No migration was performed. Open the database with "
                "the matching BizNest version, make a backup, and update to BizNest 2.3 first."
            )
        has_tenant_columns = all("business_id" in _columns(source_check, table) for table in TENANT_TABLES)
        if has_tenant_columns:
            metadata.create_all(engine)
            with sqlite3.connect(db_path) as conn:
                _ensure_sales_invoice_cancellation_columns(conn)
                _install_tenant_triggers(conn)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                conn.commit()
                _integrity_check(conn)
            return None

    # Close the legacy inspection connection before migrating.
    # SQLite's connection context manager does not automatically close it.
        

    # A complete 2.3 database is migrated into a brand-new SQLite file. The
    # original is copied to a timestamped backup and never edited in place.


    # A complete 2.3 database is migrated into a brand-new SQLite file. The
    # original is copied to a timestamped backup and never edited in place.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"biznest_pre_multibusiness_{timestamp}.db"
    temp_path = db_path.with_name(db_path.stem + ".multibusiness_tmp.db")
    if temp_path.exists():
        temp_path.unlink()

    shutil.copy2(db_path, backup_path)
    with sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True) as backup_check:
        _integrity_check(backup_check)
    try:
        destination_engine = create_engine(f"sqlite:///{temp_path.as_posix()}", future=True)
        metadata.create_all(destination_engine)
        destination_engine.dispose()

        source = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        destination = sqlite3.connect(temp_path, uri=True)
        try:
            destination.execute("PRAGMA foreign_keys = OFF")
            destination.execute("ATTACH DATABASE ? AS legacy", (f"file:{db_path.as_posix()}?mode=ro",))
            for table in metadata.sorted_tables:
                name = table.name
                if name not in _table_names(source):
                    continue
                old_columns = _columns(source, name)
                target_columns = [column.name for column in table.columns
                                  if column.name in old_columns or column.name == "business_id"]
                select_exprs = ["1" if column == "business_id" and column not in old_columns
                                else f'"{column}"' for column in target_columns]
                columns_sql = ", ".join(f'"{column}"' for column in target_columns)
                select_sql = ", ".join(select_exprs)
                destination.execute(
                    f'INSERT INTO "{name}" ({columns_sql}) SELECT {select_sql} FROM legacy."{name}"'
                )
            destination.commit()
            destination.execute("PRAGMA foreign_keys = ON")
            _install_tenant_triggers(destination)
            destination.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            destination.commit()
            _integrity_check(destination)

            # Preserve table-by-table row counts exactly through the migration.
            for table in metadata.sorted_tables:
                name = table.name
                if name in _table_names(source):
                    old_count = source.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                    new_count = destination.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                    if old_count != new_count:
                        raise RuntimeError(
                            f"Migration row-count mismatch for {name}: {old_count} -> {new_count}"
                        )
        finally:
            source.close()
            destination.close()

        # Atomic replacement after all checks. Keep the backup even on success.
        engine.dispose()
        os.replace(temp_path, db_path)
        return backup_path
    except Exception:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        raise


def _install_triggers_for_file(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        _install_tenant_triggers(conn)
        _integrity_check(conn)
