import enum
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from parkly.core.database.models import Base

PRICE_PRECISION = 10
PRICE_SCALE = 2
NAME_MAX_LENGTH = 255
ADDRESS_MAX_LENGTH = 512
ZONE_MAX_LENGTH = 16
LAT_MIN, LAT_MAX = -90.0, 90.0
LON_MIN, LON_MAX = -180.0, 180.0


class ParkingSource(str, enum.Enum):
    mos_open_data = "mos_open_data"
    osm = "osm"


class ParkingType(str, enum.Enum):
    on_street = "on_street"
    off_street = "off_street"
    park_and_ride = "park_and_ride"


class PricingStatus(str, enum.Enum):
    tariff = "tariff"
    free = "free"
    unknown = "unknown"


class DayType(str, enum.Enum):
    weekday = "weekday"
    weekend = "weekend"
    holiday = "holiday"


class VehicleType(str, enum.Enum):
    car = "car"
    motorcycle = "motorcycle"
    truck = "truck"


class TariffScheme(str, enum.Enum):
    fixed = "fixed"
    progressive = "progressive"


def pg_enum(py_enum: type[enum.Enum], type_name: str) -> SAEnum:
    return SAEnum(
        py_enum,
        name=type_name,
        native_enum=True,
        values_callable=lambda source: [member.value for member in source],
    )


class Parking(Base):
    __tablename__ = "parkings"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_parkings_source_external_id"),
        CheckConstraint("capacity IS NULL OR capacity >= 0", name="ck_parkings_capacity"),
        CheckConstraint(
            "capacity_disabled IS NULL OR capacity_disabled >= 0",
            name="ck_parkings_capacity_disabled",
        ),
        CheckConstraint(f"lat BETWEEN {LAT_MIN} AND {LAT_MAX}", name="ck_parkings_lat"),
        CheckConstraint(f"lon BETWEEN {LON_MIN} AND {LON_MAX}", name="ck_parkings_lon"),
        Index("ix_parkings_lat_lon", "lat", "lon"),
        Index("ix_parkings_zone_number", "zone_number"),
        Index("ix_parkings_pricing_status", "pricing_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[ParkingSource] = mapped_column(
        pg_enum(ParkingSource, "parking_source"), nullable=False
    )
    external_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    registry_id: Mapped[int | None] = mapped_column(BigInteger)

    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH), nullable=False)
    address: Mapped[str | None] = mapped_column(String(ADDRESS_MAX_LENGTH))
    district: Mapped[str | None] = mapped_column(String(NAME_MAX_LENGTH))
    adm_area: Mapped[str | None] = mapped_column(String(NAME_MAX_LENGTH))
    zone_number: Mapped[str | None] = mapped_column(String(ZONE_MAX_LENGTH))

    parking_type: Mapped[ParkingType] = mapped_column(
        pg_enum(ParkingType, "parking_type"), nullable=False
    )
    capacity: Mapped[int | None] = mapped_column(Integer)
    capacity_disabled: Mapped[int | None] = mapped_column(Integer)

    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    geometry: Mapped[dict | None] = mapped_column(JSONB)

    pricing_status: Mapped[PricingStatus] = mapped_column(
        pg_enum(PricingStatus, "pricing_status"), nullable=False
    )
    is_paid: Mapped[bool | None] = mapped_column(Boolean)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    tariffs: Mapped[list["ParkingTariff"]] = relationship(
        back_populates="parking",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ParkingTariff(Base):
    __tablename__ = "parking_tariffs"
    __table_args__ = (
        Index("ix_parking_tariffs_lookup", "parking_id", "day_type", "vehicle_type"),
        CheckConstraint("hour_price IS NULL OR hour_price >= 0", name="ck_tariffs_hour_price"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    parking_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("parkings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_id: Mapped[int | None] = mapped_column(BigInteger)

    day_type: Mapped[DayType] = mapped_column(pg_enum(DayType, "day_type"), nullable=False)
    vehicle_type: Mapped[VehicleType] = mapped_column(
        pg_enum(VehicleType, "vehicle_type"), nullable=False
    )
    scheme: Mapped[TariffScheme] = mapped_column(
        pg_enum(TariffScheme, "tariff_scheme"), nullable=False
    )

    time_from: Mapped[time | None] = mapped_column(Time)
    time_to: Mapped[time | None] = mapped_column(Time)

    hour_price: Mapped[Decimal | None] = mapped_column(Numeric(PRICE_PRECISION, PRICE_SCALE))
    first_minutes_number: Mapped[int | None] = mapped_column(Integer)
    first_minutes_price: Mapped[Decimal | None] = mapped_column(
        Numeric(PRICE_PRECISION, PRICE_SCALE)
    )
    first_hours_number: Mapped[int | None] = mapped_column(Integer)
    first_hours_price: Mapped[Decimal | None] = mapped_column(
        Numeric(PRICE_PRECISION, PRICE_SCALE)
    )
    following_hours_number: Mapped[int | None] = mapped_column(Integer)
    following_hours_price: Mapped[Decimal | None] = mapped_column(
        Numeric(PRICE_PRECISION, PRICE_SCALE)
    )
    rest_of_day_price: Mapped[Decimal | None] = mapped_column(
        Numeric(PRICE_PRECISION, PRICE_SCALE)
    )

    parking: Mapped["Parking"] = relationship(back_populates="tariffs")