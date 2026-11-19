import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.parse_parking_dataset import (
    extract_coordinates,
    is_parking_paid,
    normalize_feature,
)


@pytest.fixture
def sample_feature_with_coords():
    return {
        "type": "Feature",
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [[[37.825735, 55.757824], [37.826719, 55.757689]]],
        },
        "properties": {
            "attributes": {
                "global_id": 2755298624,
                "ID": 59895,
                "ParkingName": "Парковка №4046 (157)",
                "Address": "Напольный проезд, дом 10",
                "District": "район Новогиреево",
                "AdmArea": "Восточный административный округ",
                "ParkingZoneNumber": "4046",
                "CarCapacity": 12,
                "CarCapacityDisabled": 0,
                "Tariffs": [
                    {
                        "VehicleTypeForThisTariff": "Легковой автомобиль",
                        "HourPrice": 40,
                    },
                    {
                        "VehicleTypeForThisTariff": "Мотоцикл",
                        "HourPrice": 0,
                    },
                ],
            }
        },
    }


@pytest.fixture
def sample_feature_free():
    return {
        "type": "Feature",
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [[[37.590939, 55.695437]]],
        },
        "properties": {
            "attributes": {
                "global_id": 2755298661,
                "ID": 60104,
                "ParkingName": "Парковка №4034 (45)",
                "Address": "улица Грузинский Вал, дом 14",
                "CarCapacity": 18,
                "ParkingZoneNumber": "4034",
                "Tariffs": [
                    {"VehicleTypeForThisTariff": "Легковой автомобиль", "HourPrice": 0},
                ],
            }
        },
    }


@pytest.fixture
def sample_feature_no_coords():
    return {
        "type": "Feature",
        "geometry": None,
        "properties": {
            "attributes": {
                "global_id": 999999,
                "ParkingName": "Парковка без координат",
            },
        },
    }


def test_normalize_feature_with_coords(sample_feature_with_coords):
    result = normalize_feature(sample_feature_with_coords)

    assert result is not None
    assert result["global_id"] == 2755298624
    assert result["name"] == "Парковка №4046 (157)"
    assert result["address"] == "Напольный проезд, дом 10"
    assert result["lon"] == 37.825735
    assert result["lat"] == 55.757824
    assert result["capacity"] == 12
    assert result["zone_number"] == "4046"
    assert result["is_paid"] is True


def test_normalize_feature_free_parking(sample_feature_free):
    result = normalize_feature(sample_feature_free)

    assert result is not None
    assert result["is_paid"] is False


def test_normalize_feature_no_coords(sample_feature_no_coords):
    result = normalize_feature(sample_feature_no_coords)

    assert result is None


def test_extract_coordinates_valid():
    geometry = {
        "type": "MultiLineString",
        "coordinates": [[[37.5, 55.5], [37.6, 55.6]]],
    }
    result = extract_coordinates(geometry)
    assert result == (37.5, 55.5)


def test_extract_coordinates_empty():
    assert extract_coordinates(None) is None
    assert extract_coordinates({}) is None
    assert extract_coordinates({"coordinates": []}) is None


def test_is_parking_paid_with_paid_tariff():
    tariffs = [
        {
            "VehicleTypeForThisTariff": "Легковой автомобиль",
            "HourPrice": 60,
        }
    ]
    assert is_parking_paid(tariffs) is True


def test_is_parking_paid_free():
    tariffs = [
        {
            "VehicleTypeForThisTariff": "Легковой автомобиль",
            "HourPrice": 0,
        }
    ]
    assert is_parking_paid(tariffs) is False


def test_is_parking_paid_empty():
    assert is_parking_paid([]) is False


def test_is_parking_paid_with_null_hour_price():
    tariffs = [
        {
            "VehicleTypeForThisTariff": "Легковой автомобиль",
            "HourPrice": None,
        }
    ]
    assert is_parking_paid(tariffs) is False


def test_is_parking_paid_mixed_null_and_paid():
    tariffs = [
        {"VehicleTypeForThisTariff": "Легковой автомобиль", "HourPrice": None},
        {"VehicleTypeForThisTariff": "Легковой автомобиль", "HourPrice": 60},
    ]
    assert is_parking_paid(tariffs) is True
