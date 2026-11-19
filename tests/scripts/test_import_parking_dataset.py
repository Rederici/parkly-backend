import json
import sys
from contextlib import asynccontextmanager
from datetime import time
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from scripts.import_parking_dataset import (
    ParkingRecord,
    build_upsert_stmt,
    load_records,
    parking_values,
    replace_tariffs,
    run_import,
    save_json_atomic,
    tariff_values,
)
from parkly.parking.models import ParkingSource, VehicleType


def make_raw(global_id=111, **overrides):
    raw = {
        "global_id": global_id,
        "parking_id": 59895,
        "name": "Парковка №4046 (157)",
        "address": "Напольный проезд, дом 10",
        "zone_number": "4046",
        "capacity": 12,
        "lon": 37.825735,
        "lat": 55.757824,
        "is_paid": True,
        "pricing_status": "tariff",
        "geometry": {"type": "MultiLineString", "coordinates": [[[37.8, 55.7]]]},
        "tariffs": [
            {
                "external_id": 1,
                "day_type": "weekday",
                "vehicle_type": "car",
                "scheme": "fixed",
                "time_from": "08:00",
                "time_to": "21:00",
                "hour_price": 40,
            },
            {
                "external_id": 2,
                "day_type": "weekday",
                "vehicle_type": "motorcycle",
                "scheme": "fixed",
                "hour_price": 0,
            },
        ],
    }
    raw.update(overrides)
    return raw


@pytest.fixture
def record():
    return ParkingRecord.model_validate(make_raw())


def test_load_records_valid(tmp_path):
    path = tmp_path / "in.json"
    path.write_text(json.dumps([make_raw(111), make_raw(222)]), encoding="utf-8")

    records, invalid = load_records(path)

    assert len(records) == 2
    assert invalid == []


def test_load_records_invalid_and_duplicates(tmp_path):
    path = tmp_path / "in.json"
    path.write_text(
        json.dumps([make_raw(111), make_raw(111), make_raw(333, lat=91)]),
        encoding="utf-8",
    )

    records, invalid = load_records(path)

    assert len(records) == 1
    assert len(invalid) == 2


def test_load_records_not_list(tmp_path):
    path = tmp_path / "in.json"
    path.write_text('{"a": 1}', encoding="utf-8")

    with pytest.raises(ValueError):
        load_records(path)


def test_parking_record_defaults_and_coercion():
    record = ParkingRecord.model_validate(make_raw(zone_number=4046))

    assert record.zone_number == "4046"
    assert record.source is ParkingSource.mos_open_data
    assert record.parking_type.value == "on_street"


@pytest.mark.parametrize("field,value", [("lat", 91), ("lon", -181), ("capacity", -1)])
def test_parking_record_rejects_bad_values(field, value):
    with pytest.raises(ValidationError):
        ParkingRecord.model_validate(make_raw(**{field: value}))


def test_tariff_record_rejects_bad_time(record):
    raw = make_raw()
    raw["tariffs"][0]["time_from"] = "8:00"
    with pytest.raises(ValidationError):
        ParkingRecord.model_validate(raw)


def test_tariff_record_rejects_negative_price():
    raw = make_raw()
    raw["tariffs"][0]["hour_price"] = -5
    with pytest.raises(ValidationError):
        ParkingRecord.model_validate(raw)


def test_parking_values_mapping(record):
    values = parking_values(record)

    assert values["external_id"] == 111
    assert values["registry_id"] == 59895
    assert values["geometry"]["type"] == "MultiLineString"
    assert values["pricing_status"].value == "tariff"


def test_tariff_values_conversion(record):
    values = tariff_values(42, record.tariffs[0])

    assert values["parking_id"] == 42
    assert values["time_from"] == time(8, 0)
    assert values["time_to"] == time(21, 0)
    assert values["hour_price"] == Decimal("40")


def test_tariff_values_all_day_null(record):
    values = tariff_values(42, record.tariffs[1])

    assert values["time_from"] is None
    assert values["time_to"] is None


def test_build_upsert_stmt_conflict_clause(record):
    sql = str(build_upsert_stmt([record]).compile(dialect=postgresql.dialect()))

    assert "ON CONFLICT ON CONSTRAINT uq_parkings_source_external_id DO UPDATE" in sql
    assert "RETURNING parkings.id, parkings.source, parkings.external_id" in sql


def test_save_json_atomic_write_and_replace(tmp_path):
    target = tmp_path / "report.json"
    save_json_atomic({"a": 1}, target)
    save_json_atomic({"a": 2}, target)

    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2}
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_json_atomic_failure_keeps_target(tmp_path):
    target = tmp_path / "report.json"
    save_json_atomic({"ok": True}, target)

    with patch("scripts.import_parking_dataset.json.dump", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            save_json_atomic({"bad": True}, target)

    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.asyncio
async def test_replace_tariffs_filters_vehicle_types(record):
    session = SimpleNamespace(execute=AsyncMock())
    mapping = {(record.source, record.global_id): 1}

    inserted = await replace_tariffs(session, [record], mapping, (VehicleType.car,))

    assert inserted == 1
    insert_call = session.execute.call_args_list[1]
    assert len(insert_call.args[1]) == 1
    assert insert_call.args[1][0]["vehicle_type"] is VehicleType.car


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


@asynccontextmanager
async def fake_session_cm(session):
    yield session


def make_manager(session):
    return SimpleNamespace(session=lambda: fake_session_cm(session), aclose=AsyncMock())


@pytest.mark.asyncio
async def test_run_import_counts_and_dispose():
    records = [
        ParkingRecord.model_validate(make_raw(111)),
        ParkingRecord.model_validate(make_raw(222)),
    ]
    src = ParkingSource.mos_open_data
    session = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                FakeResult([111]),
                FakeResult([(1, src, 111), (2, src, 222)]),
                FakeResult([]),
                FakeResult([]),
            ]
        )
    )
    manager = make_manager(session)
    settings = SimpleNamespace(postgres=SimpleNamespace(get_url=lambda sync=False: "url"))

    with (
        patch("scripts.import_parking_dataset.DBManager", return_value=manager),
        patch("scripts.import_parking_dataset.Settings") as settings_cls,
    ):
        settings_cls.load.return_value = settings
        report = await run_import(records, 500, (VehicleType.car,))

    assert report == {
        "parkings_inserted": 1,
        "parkings_updated": 1,
        "tariffs_inserted": 2,
    }
    manager.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_import_dispose_on_error():
    records = [ParkingRecord.model_validate(make_raw(111))]
    session = SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("db down")))
    manager = make_manager(session)
    settings = SimpleNamespace(postgres=SimpleNamespace(get_url=lambda sync=False: "url"))

    with (
        patch("scripts.import_parking_dataset.DBManager", return_value=manager),
        patch("scripts.import_parking_dataset.Settings") as settings_cls,
    ):
        settings_cls.load.return_value = settings
        with pytest.raises(RuntimeError):
            await run_import(records, 500, (VehicleType.car,))

    manager.aclose.assert_awaited_once()