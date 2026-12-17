import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from scripts.import_parking_dataset import (
    ParkingRecord,
    parking_values,
    replace_tariffs,
    upsert_parkings,
)
from parkly.core.database.manager import DBManager
from parkly.core.database.models import Base
from parkly.parking.models import Parking, ParkingSource, ParkingTariff, VehicleType

TEST_DB_URL = os.getenv("PARKLY_TEST_DB_URL")
pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="PARKLY_TEST_DB_URL не задан")


def make_record(global_id=111, name="Парковка A"):
    return ParkingRecord.model_validate(
        {
            "global_id": global_id,
            "name": name,
            "lon": 37.6,
            "lat": 55.7,
            "pricing_status": "tariff",
            "tariffs": [
                {
                    "day_type": "weekday",
                    "vehicle_type": "car",
                    "scheme": "fixed",
                    "hour_price": 40,
                },
                {
                    "day_type": "weekday",
                    "vehicle_type": "motorcycle",
                    "scheme": "fixed",
                    "hour_price": 0,
                },
            ],
        }
    )


@pytest_asyncio.fixture
async def manager():
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

    instance = DBManager(TEST_DB_URL)
    yield instance
    await instance.aclose()

    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.mark.asyncio
async def test_upsert_idempotent(manager):
    record = make_record()
    async with manager.session() as session:
        first = await upsert_parkings(session, [record])
    async with manager.session() as session:
        second = await upsert_parkings(session, [make_record(name="Парковка B")])

    key = (ParkingSource.mos_open_data, 111)
    assert first[key] == second[key]

    async with manager.session() as session:
        count = await session.scalar(select(func.count()).select_from(Parking))
        name = await session.scalar(select(Parking.name))
    assert count == 1
    assert name == "Парковка B"


@pytest.mark.asyncio
async def test_replace_tariffs_no_duplicates(manager):
    record = make_record()
    async with manager.session() as session:
        mapping = await upsert_parkings(session, [record])
        await replace_tariffs(session, [record], mapping, (VehicleType.car,))
    async with manager.session() as session:
        await replace_tariffs(session, [record], mapping, (VehicleType.car,))

    async with manager.session() as session:
        count = await session.scalar(select(func.count()).select_from(ParkingTariff))
    assert count == 1


@pytest.mark.asyncio
async def test_cascade_delete(manager):
    record = make_record()
    async with manager.session() as session:
        mapping = await upsert_parkings(session, [record])
        await replace_tariffs(session, [record], mapping, (VehicleType.car,))
    async with manager.session() as session:
        await session.execute(delete(Parking))

    async with manager.session() as session:
        count = await session.scalar(select(func.count()).select_from(ParkingTariff))
    assert count == 0


@pytest.mark.asyncio
async def test_unique_natural_key(manager):
    record = make_record()
    async with manager.session() as session:
        await upsert_parkings(session, [record])

    with pytest.raises(IntegrityError):
        async with manager.session() as session:
            await session.execute(pg_insert(Parking).values(parking_values(record)))