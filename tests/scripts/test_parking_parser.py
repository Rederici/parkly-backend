import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from scripts.parse_parking_dataset import (
    extract_coordinates,
    is_parking_paid,
    normalize_feature,
    normalize_tariff,
    normalize_tariffs,
    parse_time_range,
)


def make_tariff(vehicle_type, hour_price=0, **overrides):
    tariff = {
        "global_id": 14955577,
        "is_deleted": 0,
        "TariffType": "фиксированный тариф",
        "TariffPeriod": "будни",
        "TimeRange": "круглосуточно",
        "FirstMinutesNumber": None,
        "FirstMinutesPrice": None,
        "FirstHoursNumber": None,
        "FirstHoursPrice": None,
        "FollowingHoursNumber": None,
        "FollowingHoursPrice": None,
        "RestOfTheDayPrice": None,
        "HourPrice": hour_price,
        "VehicleTypeForThisTariff": vehicle_type,
    }
    tariff.update(overrides)
    return tariff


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
                    make_tariff("Легковой автомобиль", 40),
                    make_tariff("Мотоцикл", 0),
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
                "Tariffs": [make_tariff("Легковой автомобиль", 0)],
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


@pytest.fixture
def sample_feature_motorcycle_only():
    return {
        "type": "Feature",
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [[[37.6, 55.7]]],
        },
        "properties": {
            "attributes": {
                "global_id": 2755999999,
                "ID": 99999,
                "ParkingName": "Парковка без легковых тарифов",
                "Address": "Тестовая улица, дом 1",
                "ParkingZoneNumber": "0000",
                "CarCapacity": 5,
                "Tariffs": [make_tariff("Мотоцикл", 0)],
            }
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


def test_normalize_feature_new_fields(sample_feature_with_coords):
    result = normalize_feature(sample_feature_with_coords)

    assert result["source"] == "mos_open_data"
    assert result["parking_type"] == "on_street"
    assert result["pricing_status"] == "tariff"
    assert result["geometry"]["type"] == "MultiLineString"
    assert len(result["tariffs"]) == 2
    assert result["tariffs"][0]["vehicle_type"] == "car"
    assert result["tariffs"][0]["hour_price"] == 40


def test_normalize_feature_free_parking(sample_feature_free):
    result = normalize_feature(sample_feature_free)

    assert result is not None
    assert result["is_paid"] is False
    assert result["pricing_status"] == "tariff"


def test_normalize_feature_no_car_tariffs(sample_feature_motorcycle_only):
    result = normalize_feature(sample_feature_motorcycle_only)

    assert result is not None
    assert result["pricing_status"] == "unknown"
    assert len(result["tariffs"]) == 1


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


def test_normalize_tariff_fixed_all_day():
    result = normalize_tariff(make_tariff("Легковой автомобиль", 40))

    assert result["external_id"] == 14955577
    assert result["day_type"] == "weekday"
    assert result["vehicle_type"] == "car"
    assert result["scheme"] == "fixed"
    assert result["time_from"] is None
    assert result["time_to"] is None
    assert result["hour_price"] == 40


def test_normalize_tariff_progressive_interval():
    result = normalize_tariff(
        make_tariff(
            "Легковой автомобиль",
            None,
            TariffType="дифференцированный тариф",
            TimeRange="08:00-21:00",
            FirstMinutesNumber=30,
            FirstMinutesPrice=50,
            RestOfTheDayPrice=150,
        )
    )

    assert result["scheme"] == "progressive"
    assert result["time_from"] == "08:00"
    assert result["time_to"] == "21:00"
    assert result["hour_price"] is None
    assert result["first_minutes_number"] == 30
    assert result["first_minutes_price"] == 50
    assert result["rest_of_day_price"] == 150


def test_normalize_tariff_skips_deleted():
    assert normalize_tariff(make_tariff("Легковой автомобиль", 40, is_deleted=1)) is None


def test_normalize_tariff_skips_unknown_period():
    assert normalize_tariff(make_tariff("Легковой автомобиль", 40, TariffPeriod="неизвестно")) is None


def test_normalize_tariffs_filters_invalid():
    raw_tariffs = [
        make_tariff("Легковой автомобиль", 40),
        make_tariff("Легковой автомобиль", 40, is_deleted=1),
        make_tariff("Легковой автомобиль", 40, TariffType="неизвестная схема"),
    ]

    assert len(normalize_tariffs(raw_tariffs)) == 1


def test_parse_time_range_all_day():
    assert parse_time_range("круглосуточно") == (None, None)
    assert parse_time_range(None) == (None, None)


def test_parse_time_range_interval():
    assert parse_time_range("08:00-21:00") == ("08:00", "21:00")


def test_parse_time_range_invalid():
    with pytest.raises(ValueError):
        parse_time_range("08:00-21:00-23:00")