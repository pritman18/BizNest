from sqlalchemy import select
from pathlib import Path
from ..config import data_dir

from ..database import SessionLocal
from ..models import BusinessProfile
from ..tenant_context import get_active_business_id, set_active_business_id


def list_businesses():
    with SessionLocal() as session:
        rows = session.scalars(select(BusinessProfile).order_by(BusinessProfile.business_name, BusinessProfile.id)).all()
        return [{"id": row.id, "business_name": row.business_name or f"Business {row.id}"} for row in rows]


def get_business(business_id=None):
    business_id = int(business_id or get_active_business_id())
    with SessionLocal() as session:
        return session.get(BusinessProfile, business_id)


def save_business(values: dict):
    business_id = get_active_business_id()
    with SessionLocal() as session:
        profile = session.get(BusinessProfile, business_id)
        if profile is None:
            profile = BusinessProfile(id=business_id)
            session.add(profile)
        for key, value in values.items():
            if hasattr(profile, key):
                setattr(profile, key, value.strip() if isinstance(value, str) else value)
        session.commit()
        session.refresh(profile)
        return profile


def create_business(values: dict):
    """Create an independent business tenant and initialize its own accounts."""
    name = str(values.get("business_name", "")).strip()
    if not name:
        raise ValueError("Business name is required.")
    with SessionLocal() as session:
        profile = BusinessProfile(
            business_name=name,
            owner_name=str(values.get("owner_name", "")).strip(),
            phone=str(values.get("phone", "")).strip(),
            email=str(values.get("email", "")).strip(),
            address=str(values.get("address", "")).strip(),
            gstin=str(values.get("gstin", "")).strip(),
            currency=str(values.get("currency", "INR")).strip().upper() or "INR",
        )
        session.add(profile)
        session.commit()
        session.refresh(profile)
        business_id = profile.id

    set_active_business_id(business_id)
    from .accounting_service import ensure_accounting_ready
    ensure_accounting_ready()
    return business_id


def switch_business(business_id: int):
    business_id = int(business_id)
    profile = get_business(business_id)
    if profile is None:
        raise ValueError("The selected business no longer exists.")
    set_active_business_id(business_id)
    return profile


def save_business_logo(source_path: str) -> str:
    """Copy and normalize the selected logo into this tenant's private app-data folder."""
    from PySide6.QtGui import QImage
    business_id = int(get_active_business_id())
    source = Path(source_path)
    if not source.is_file():
        raise ValueError("The selected logo file could not be found.")
    if source.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Logo files must be 10 MB or smaller.")
    image = QImage(str(source))
    if image.isNull():
        raise ValueError("Choose a valid PNG, JPG, or JPEG image.")
    if image.width() > 6000 or image.height() > 6000:
        raise ValueError("Logo dimensions must not exceed 6000 × 6000 pixels.")
    logo_dir = data_dir() / "business_logos"
    logo_dir.mkdir(parents=True, exist_ok=True)
    destination = logo_dir / f"business_{business_id}_logo.png"
    if not image.save(str(destination), "PNG"):
        raise OSError("BizNest could not save the logo image.")
    save_business({"logo_path": str(destination)})
    return str(destination)


def remove_business_logo() -> None:
    """Remove only the active tenant's logo file and clear its profile reference."""
    profile = get_business()
    old_path = Path(profile.logo_path) if profile and profile.logo_path else None
    save_business({"logo_path": ""})
    if old_path and old_path.name == f"business_{int(get_active_business_id())}_logo.png":
        try:
            old_path.unlink(missing_ok=True)
        except OSError:
            pass
