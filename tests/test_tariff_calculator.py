from datetime import datetime, time
from decimal import Decimal

import pytest

from parkly.tariff_calculator import Tariff, calculate_parking_cost

tariffs = [
    Tariff(
        parking_id=1,
        day_type="weekday",
        start_time=time(0, 0),
        end_time=time(0, 0),
        vehicle_type="car",
        pricing_type="fixed",
        base_rate=Decimal("40"),
    ),
    Tariff(
        parking_id=1,
        day_type="weekend",
        start_time=time(0, 0),
        end_time=time(0, 0),
        vehicle_type="car",
        pricing_type="free",
    ),
    Tariff(
        parking_id=2,
        day_type="weekday",
        start_time=time(8, 0),
        end_time=time(20, 0),
        vehicle_type="car",
        pricing_type="fixed",
        base_rate=Decimal("600"),
    ),
    Tariff(
        parking_id=2,
        day_type="weekday",
        start_time=time(20, 0),
        end_time=time(8, 0),
        vehicle_type="car",
        pricing_type="free",
    ),
    Tariff(
        parking_id=2,
        day_type="weekend",
        start_time=time(0, 0),
        end_time=time(0, 0),
        vehicle_type="car",
        pricing_type="free",
    ),
    Tariff(
        parking_id=3,
        day_type="weekday",
        start_time=time(0, 0),
        end_time=time(0, 0),
        vehicle_type="car",
        pricing_type="progressive",
        first_hours_num=2,
        first_hours_price=Decimal("120"),
        following_hours_price=Decimal("240"),
    ),
    Tariff(
        parking_id=3,
        day_type="weekend",
        start_time=time(0, 0),
        end_time=time(0, 0),
        vehicle_type="car",
        pricing_type="free",
    ),
]


# FIXED
def test_fixed_weekday_two_hours():  # Будний день, парковка 1 - 2 часа по 40 руб/час
    cost = calculate_parking_cost(
        parking_id=1,
        arrival_time=datetime(2026, 10, 12, 14, 0),
        departure_time=datetime(2026, 10, 12, 16, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("80.00")  # правильный ответ


def test_fixed_weekday_one_and_half_hours():  # Будний день, парковка 1 - 1.5 часа по 40 руб/час
    cost = calculate_parking_cost(
        parking_id=1,
        arrival_time=datetime(2026, 10, 13, 9, 0),
        departure_time=datetime(2026, 10, 13, 10, 30),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("60.00")


def test_fixed_daytime_before_night_free():  # Будний день, парковка 2 - дневной тариф с 8 до 20 600 руб/час

    cost = calculate_parking_cost(
        parking_id=2,
        arrival_time=datetime(2026, 10, 16, 18, 0),
        departure_time=datetime(2026, 10, 16, 20, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("1200.00")


# FREE


def test_free_weekend_full_interval():  # Выходной день, парковка 1 - парковка бесплатная весь день
    cost = calculate_parking_cost(
        parking_id=1,
        arrival_time=datetime(2026, 10, 11, 10, 0),
        departure_time=datetime(2026, 10, 11, 15, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("0.00")


def test_free_night_only():  # Будний день, парковка 2 - ночной интервал 20 – 8 бесплатный
    cost = calculate_parking_cost(
        parking_id=2,
        arrival_time=datetime(2026, 10, 16, 21, 0),
        departure_time=datetime(2026, 10, 16, 23, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("0.00")


def test_free_weekend_for_progressive_parking():
    cost = (
        calculate_parking_cost(  # Выходной день, парковка 3 - даже при progressive-тарифе в будни, парковка бесплатная
            parking_id=3,
            arrival_time=datetime(2026, 10, 11, 12, 0),
            departure_time=datetime(2026, 10, 11, 18, 0),
            vehicle_type="car",
            tariffs=tariffs,
        )
    )
    assert cost == Decimal("0.00")


# Progressive


def test_progressive_exact_first_two_hours():
    cost = calculate_parking_cost(  # Будний день, парковка 3 - первые 2 часа по 120 руб/час
        parking_id=3,
        arrival_time=datetime(2026, 10, 13, 10, 0),
        departure_time=datetime(2026, 10, 13, 12, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("240.00")


def test_progressive_four_hours():
    cost = calculate_parking_cost(  # Будний день, парковка 3 - первые 2 часа по 120 руб, следующие 2 часа по 240 руб
        parking_id=3,
        arrival_time=datetime(2026, 10, 13, 10, 0),
        departure_time=datetime(2026, 10, 13, 14, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("720.00")


def test_progressive_three_hours():
    cost = calculate_parking_cost(  # Будний день, парковка 3 - первые 2 часа по 120 руб, третий час по 240 руб
        parking_id=3,
        arrival_time=datetime(2026, 10, 14, 9, 0),
        departure_time=datetime(2026, 10, 14, 12, 0),
        vehicle_type="car",
        tariffs=tariffs,
    )
    assert cost == Decimal("480.00")


def test_error_when_departure_before_arrival():  # Проверяем ошибку время выезда не может быть раньше времени въезда
    with pytest.raises(ValueError, match="departure_time должен быть больше arrival_time"):
        calculate_parking_cost(
            parking_id=1,
            arrival_time=datetime(2026, 10, 12, 16, 0),
            departure_time=datetime(2026, 10, 12, 14, 0),
            vehicle_type="car",
            tariffs=tariffs,
        )


def test_error_when_departure_equals_arrival():  # Проверяем ошибку время выезда должно быть строго позже времени въезда
    with pytest.raises(ValueError, match="departure_time должен быть больше arrival_time"):
        calculate_parking_cost(
            parking_id=1,
            arrival_time=datetime(2026, 10, 12, 14, 0),
            departure_time=datetime(2026, 10, 12, 14, 0),
            vehicle_type="car",
            tariffs=tariffs,
        )


def test_error_when_tariff_not_found():  # Проверяем ошибку, если для указанной парковки нет подходящего тарифного правила
    with pytest.raises(ValueError, match="Тариф не найден"):
        calculate_parking_cost(
            parking_id=999,
            arrival_time=datetime(2026, 10, 12, 14, 0),
            departure_time=datetime(2026, 10, 12, 16, 0),
            vehicle_type="car",
            tariffs=tariffs,
        )
