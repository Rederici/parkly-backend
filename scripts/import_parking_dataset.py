import argparse
import asyncio
import json
import logging
import os
import sys
import tempfile
from datetime import time
from decimal import Decimal
from itertools import batched
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from tqdm import tqdm

from parkly.core.database.manager import DBManager
from parkly.core.settings import Settings
from parkly.parking.models import (
    DayType,
    Parking,
    ParkingSource,
    ParkingTariff,
    ParkingType,
    PricingStatus,
    TariffScheme,
    VehicleType,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

INPUT_PATH = Path("data/processed/parkings.json")
REPORT_PATH = Path("data/processed/import_report.json")
PARKING_BATCH_SIZE = 500
TARIFF_BATCH_SIZE = 2000
DEFAULT_VEHICLE_TYPES = (VehicleType.car,)
TIME_PATTERN = r"^\d{2}:\d{2}$"

PARKING_UPDATE_COLUMNS = (
    "registry_id",
    "name",
    "address",
    "district",
    "adm_area",
    "zone_number",
    "parking_type",
    "capacity",
    "capacity_disabled",
    "lat",
    "lon",
    "geometry",
    "pricing_status",
    "is_paid",
)


class TariffRecord(BaseModel):
    external_id: int | None = None
    day_type: DayType
    vehicle_type: VehicleType
    scheme: TariffScheme
    time_from: str | None = Field(default=None, pattern=TIME_PATTERN)
    time_to: str | None = Field(default=None, pattern=TIME_PATTERN)
    hour_price: Decimal | None = Field(default=None, ge=0)
    first_minutes_number: int | None = Field(default=None, ge=0)
    first_minutes_price: Decimal | None = Field(default=None, ge=0)
    first_hours_number: int | None = Field(default=None, ge=0)
    first_hours_price: Decimal | None = Field(default=None, ge=0)
    following_hours_number: int | None = Field(default=None, ge=0)
    following_hours_price: Decimal | None = Field(default=None, ge=0)
    rest_of_day_price: Decimal | None = Field(default=None, ge=0)


class ParkingRecord(BaseModel):
    global_id: int
    parking_id: int | None = None
    name: str
    address: str | None = None
    district: str | None = None
    adm_area: str | None = None
    zone_number: str | None = None
    capacity: int | None = Field(default=None, ge=0)
    capacity_disabled: int | None = Field(default=None, ge=0)
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    is_paid: bool | None = None
    parking_type: ParkingType = ParkingType.on_street
    source: ParkingSource = ParkingSource.mos_open_data
    pricing_status: PricingStatus = PricingStatus.unknown
    geometry: dict | None = None
    tariffs: list[TariffRecord] = Field(default_factory=list)

    @field_validator("zone_number", mode="before")
    @classmethod
    def coerce_zone(cls, value: Any) -> str | None:
        return None if value is None else str(value)


def parking_values(record: ParkingRecord) -> dict[str, Any]:
    return {
        "source": record.source,
        "external_id": record.global_id,
        "registry_id": record.parking_id,
        "name": record.name,
        "address": record.address,
        "district": record.district,
        "adm_area": record.adm_area,
        "zone_number": record.zone_number,
        "parking_type": record.parking_type,
        "capacity": record.capacity,
        "capacity_disabled": record.capacity_disabled,
        "lat": record.lat,
        "lon": record.lon,
        "geometry": record.geometry,
        "pricing_status": record.pricing_status,
        "is_paid": record.is_paid,
    }


def tariff_values(parking_pk: int, tariff: TariffRecord) -> dict[str, Any]:
    return {
        "parking_id": parking_pk,
        "external_id": tariff.external_id,
        "day_type": tariff.day_type,
        "vehicle_type": tariff.vehicle_type,
        "scheme": tariff.scheme,
        "time_from": time.fromisoformat(tariff.time_from) if tariff.time_from else None,
        "time_to": time.fromisoformat(tariff.time_to) if tariff.time_to else None,
        "hour_price": tariff.hour_price,
        "first_minutes_number": tariff.first_minutes_number,
        "first_minutes_price": tariff.first_minutes_price,
        "first_hours_number": tariff.first_hours_number,
        "first_hours_price": tariff.first_hours_price,
        "following_hours_number": tariff.following_hours_number,
        "following_hours_price": tariff.following_hours_price,
        "rest_of_day_price": tariff.rest_of_day_price,
    }


def load_records(input_path: Path) -> tuple[list[ParkingRecord], list[dict]]:
    with input_path.open(encoding="utf-8") as source:
        raw_records = json.load(source)

    if not isinstance(raw_records, list):
        raise ValueError("Ожидается JSON-массив нормализованных парковок")

    records: list[ParkingRecord] = []
    invalid: list[dict] = []
    seen: set[tuple[str, int]] = set()

    for raw in raw_records:
        try:
            record = ParkingRecord.model_validate(raw)
        except ValidationError as exc:
            invalid.append({"global_id": raw.get("global_id"), "error": str(exc)})
            continue

        key = (record.source.value, record.global_id)
        if key in seen:
            invalid.append({"global_id": record.global_id, "error": "duplicate in file"})
            continue

        seen.add(key)
        records.append(record)

    return records, invalid


def build_upsert_stmt(batch: list[ParkingRecord]):
    stmt = pg_insert(Parking).values([parking_values(record) for record in batch])
    updates = {column: getattr(stmt.excluded, column) for column in PARKING_UPDATE_COLUMNS}
    updates["updated_at"] = func.now()
    return stmt.on_conflict_do_update(
        constraint="uq_parkings_source_external_id",
        set_=updates,
    ).returning(Parking.id, Parking.source, Parking.external_id)


async def fetch_existing_keys(
    session: AsyncSession, batch: list[ParkingRecord]
) -> set[tuple[ParkingSource, int]]:
    keys: set[tuple[ParkingSource, int]] = set()
    for source in {record.source for record in batch}:
        ids = [record.global_id for record in batch if record.source is source]
        result = await session.execute(
            select(Parking.external_id).where(
                Parking.source == source,
                Parking.external_id.in_(ids),
            )
        )
        keys.update((source, external_id) for external_id in result.scalars().all())
    return keys


async def upsert_parkings(
    session: AsyncSession, batch: list[ParkingRecord]
) -> dict[tuple[ParkingSource, int], int]:
    result = await session.execute(build_upsert_stmt(batch))
    return {(source, external_id): pk for pk, source, external_id in result.all()}


async def replace_tariffs(
    session: AsyncSession,
    batch: list[ParkingRecord],
    mapping: dict[tuple[ParkingSource, int], int],
    vehicle_types: tuple[VehicleType, ...],
) -> int:
    await session.execute(
        delete(ParkingTariff).where(ParkingTariff.parking_id.in_(list(mapping.values())))
    )

    values = [
        tariff_values(mapping[(record.source, record.global_id)], tariff)
        for record in batch
        for tariff in record.tariffs
        if tariff.vehicle_type in vehicle_types
    ]

    for chunk in batched(values, TARIFF_BATCH_SIZE):
        await session.execute(pg_insert(ParkingTariff), list(chunk))

    return len(values)


def save_json_atomic(data: dict, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=output_path.parent, suffix=".tmp")

    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp_file:
            json.dump(data, tmp_file, ensure_ascii=False, indent=2)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        Path(tmp_path).replace(output_path)
    except Exception:
        Path(tmp_path).unlink(missing_ok=True)
        raise


async def run_import(
    records: list[ParkingRecord],
    batch_size: int,
    vehicle_types: tuple[VehicleType, ...],
) -> dict:
    settings = Settings.load()
    manager = DBManager(settings.postgres.get_url())

    inserted = 0
    updated = 0
    tariffs_inserted = 0

    try:
        async with manager.session() as session:
            for batch in tqdm(list(batched(records, batch_size)), desc="Импорт парковок", unit=" батч"):
                existing = await fetch_existing_keys(session, batch)
                mapping = await upsert_parkings(session, batch)
                tariffs_inserted += await replace_tariffs(session, batch, mapping, vehicle_types)
                updated += len(existing)
                inserted += len(batch) - len(existing)
    finally:
        await manager.aclose()

    return {
        "parkings_inserted": inserted,
        "parkings_updated": updated,
        "tariffs_inserted": tariffs_inserted,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Импорт справочника парковок в БД")
    parser.add_argument("--input", type=Path, default=INPUT_PATH)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument("--batch-size", type=int, default=PARKING_BATCH_SIZE)
    parser.add_argument(
        "--all-vehicle-types",
        action="store_true",
        help="Импортировать тарифы всех видов транспорта, не только легковых",
    )
    parser.add_argument("--dry-run", action="store_true", help="Только валидация, без записи в БД")
    args = parser.parse_args()

    if args.batch_size < 1:
        parser.error("--batch-size должен быть положительным")
    if not args.input.exists():
        logger.error(f"Входной файл не найден: {args.input}")
        return 1

    vehicle_types = tuple(VehicleType) if args.all_vehicle_types else DEFAULT_VEHICLE_TYPES

    try:
        records, invalid = load_records(args.input)
        logger.info(f"Валидных записей: {len(records)}, отброшено: {len(invalid)}")

        report = {
            "total_input": len(records) + len(invalid),
            "validated": len(records),
            "skipped_invalid": len(invalid),
            "invalid_records": invalid,
            "vehicle_types": [item.value for item in vehicle_types],
            "dry_run": args.dry_run,
        }

        if not args.dry_run:
            report.update(asyncio.run(run_import(records, args.batch_size, vehicle_types)))

        save_json_atomic(report, args.report)
        logger.info("Импорт завершён")
        for key, value in report.items():
            if key != "invalid_records":
                logger.info(f"{key}: {value}")
        return 0

    except Exception as exc:
        logger.error(f"Ошибка при импорте: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())