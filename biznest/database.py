from contextlib import closing
from datetime import datetime
import sqlite3
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker, with_loader_criteria
from .config import DATABASE_PATH


class Base(DeclarativeBase):
    pass


engine = create_engine(
    f"sqlite:///{DATABASE_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


def configure_tenant_events():
    """Enforce active-business filtering and ownership for all ORM sessions."""
    from .models import TenantMixin
    from .tenant_context import get_active_business_id

    if getattr(configure_tenant_events, "_configured", False):
        return

    @event.listens_for(Session, "do_orm_execute")
    def _apply_business_scope(execute_state):
        if not execute_state.is_select or execute_state.is_column_load or execute_state.is_relationship_load:
            return
        business_id = get_active_business_id()
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantMixin,
                lambda entity: entity.business_id == business_id,
                include_aliases=True,
            )
        )

    @event.listens_for(Session, "before_flush")
    def _enforce_business_ownership(session, flush_context, instances):
        business_id = get_active_business_id()
        for obj in session.new:
            if isinstance(obj, TenantMixin):
                value = getattr(obj, "business_id", None)
                if value is None:
                    obj.business_id = business_id
                elif int(value) != business_id:
                    raise ValueError("A record cannot be created for a different active business.")
        for obj in session.dirty:
            if isinstance(obj, TenantMixin):
                value = getattr(obj, "business_id", None)
                if value is None or int(value) != business_id:
                    raise ValueError("A record cannot be moved between businesses by editing its ownership.")

    configure_tenant_events._configured = True


def initialize_database():
    from . import models  # noqa: F401
    from .migrations.multi_business import ensure_multi_business_schema

    ensure_multi_business_schema(engine, Base.metadata)
    Base.metadata.create_all(bind=engine)
    # Additive invoice round-off migration; preserve a timestamped DB backup first.
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        columns = {row[1] for row in conn.execute('PRAGMA table_info("sales_invoices")')}
        if columns and "round_off_amount" not in columns:
            backup_dir = DATABASE_PATH.parent / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup_path = backup_dir / f"biznest_pre_roundoff_{stamp}.db"
            with closing(sqlite3.connect(backup_path)) as backup_conn:
                conn.backup(backup_conn)
            conn.execute("ALTER TABLE sales_invoices ADD COLUMN round_off_amount NUMERIC(14,2) NOT NULL DEFAULT 0")
            conn.commit()
    # Additive, non-destructive branding migration for existing installations.
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        columns = {row[1] for row in conn.execute('PRAGMA table_info("business_profile")')}
        if "logo_path" not in columns:
            backup_dir = DATABASE_PATH.parent / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup_path = backup_dir / f"biznest_pre_branding_{stamp}.db"
            with closing(sqlite3.connect(backup_path)) as backup_conn:
                conn.backup(backup_conn)
            conn.execute("ALTER TABLE business_profile ADD COLUMN logo_path VARCHAR(500) DEFAULT ''")
            conn.commit()
    configure_tenant_events()

    # Reserve tenant 1 before seeding accounts on a clean installation.
    from .models import BusinessProfile
    with SessionLocal() as session:
        if session.get(BusinessProfile, 1) is None:
            session.add(BusinessProfile(id=1, business_name=""))
            session.commit()

    # Make sure persisted active-company state points to an existing business.
    from .tenant_context import get_active_business_id, set_active_business_id
    from .services.business_service import list_businesses
    businesses = list_businesses()
    if businesses and get_active_business_id() not in {item["id"] for item in businesses}:
        set_active_business_id(businesses[0]["id"])

    from .services.accounting_service import ensure_accounting_ready
    ensure_accounting_ready()
