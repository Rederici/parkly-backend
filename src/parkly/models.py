from datetime import time
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, Double, ForeignKey, Index, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .core.database.models import Base

__all__ = ["Base", "Parking", "ParkingTariff"]


class Parking(Base):
    """One catalog record per source and global_id. parking_id is the provider's local ID."""

    __tablename__ = "parkings"
    __table_args__ = (
        UniqueConstraint("source", "global_id", name="uq_parkings_source_global_id"),
        CheckConstraint("lon BETWEEN -180 AND 180", name="ck_parkings_lon"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_parkings_lat"),
        CheckConstraint("capacity >= 0", name="ck_parkings_capacity"),
        CheckConstraint("capacity_disabled >= 0 AND capacity_disabled <= capacity", name="ck_parkings_disabled"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str]
    global_id: Mapped[int] = mapped_column(BigInteger)
    parking_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str | None]
    address: Mapped[str | None]
    district: Mapped[str | None]
    adm_area: Mapped[str | None]
    zone_number: Mapped[str | None]
    parking_type: Mapped[str]
    capacity: Mapped[int | None]
    capacity_disabled: Mapped[int | None]
    lon: Mapped[float] = mapped_column(Double)
    lat: Mapped[float] = mapped_column(Double)
    geometry: Mapped[dict | None] = mapped_column(JSONB)
    is_paid: Mapped[bool]
    pricing_status: Mapped[str]


class ParkingTariff(Base):
    """Both times are NULL for all-day rules. Overnight intervals are allowed."""

    __tablename__ = "parking_tariffs"
    __table_args__ = (
        Index("ix_tariff_lookup", "parking_id", "day_type", "vehicle_type"),
        CheckConstraint("day_type IN ('weekday','weekend','holiday')", name="ck_tariffs_day"),
        CheckConstraint("vehicle_type IN ('car','motorcycle','truck')", name="ck_tariffs_vehicle"),
        CheckConstraint("scheme IN ('fixed','progressive','free')", name="ck_tariffs_scheme"),
        CheckConstraint("(time_from IS NULL) = (time_to IS NULL)", name="ck_tariffs_times"),
        CheckConstraint(
            "least(hour_price, first_minutes_price, first_hours_price, following_hours_price, rest_of_day_price) >= 0",
            name="ck_tariffs_prices",
        ),
        CheckConstraint(
            "least(first_minutes_number, first_hours_number, following_hours_number) >= 0",
            name="ck_tariffs_counts",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    parking_id: Mapped[int] = mapped_column(ForeignKey("parkings.id", ondelete="CASCADE"))
    external_id: Mapped[int | None] = mapped_column(BigInteger)
    day_type: Mapped[str]
    vehicle_type: Mapped[str]
    scheme: Mapped[str]
    time_from: Mapped[time | None]
    time_to: Mapped[time | None]
    hour_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    first_minutes_number: Mapped[int | None]
    first_minutes_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    first_hours_number: Mapped[int | None]
    first_hours_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    following_hours_number: Mapped[int | None]
    following_hours_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    rest_of_day_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
