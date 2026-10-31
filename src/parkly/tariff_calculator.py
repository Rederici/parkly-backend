from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import List


@dataclass
class Tariff:
    parking_id: int
    day_type: str
    start_time: time  # временной интервал
    end_time: time
    vehicle_type: str
    pricing_type: str  # тип тарифа: fixed, free, progressive

    base_rate: Decimal = Decimal("0")  # параметры цены
    first_hours_num: int = 0
    first_hours_price: Decimal = Decimal("0")
    following_hours_price: Decimal = Decimal("0")


def get_day_type(dt: datetime) -> str:  # определяет будний день или выходной
    return "weekend" if dt.weekday() >= 5 else "weekday"


def is_time_in_range(check_time: time, start: time, end: time) -> bool:  # попадает ли время в интервал
    if start < end:
        return start <= check_time < end  # стандартные тарифы например 8 - 20
    return check_time >= start or check_time < end  # 20 - 8


def find_applicable_tariff(  # находим один конкретный тариф, который действует в указанный момент времени
    tariffs: List[Tariff],  # для нужной парковки и типа машины
    parking_id: int,
    moment: datetime,
    vehicle_type: str,
) -> Tariff:
    day_type = get_day_type(moment)  # определяем тип дня
    current_time = moment.time()  # берём время

    for tariff in tariffs:
        if tariff.parking_id != parking_id:  # проверяем id
            continue
        if tariff.vehicle_type != vehicle_type:  # проверяем тип транспорта
            continue
        if tariff.day_type != day_type:  # проверяем тип дня
            continue
        if is_time_in_range(current_time, tariff.start_time, tariff.end_time):  # проверяем активен ли тариф по времени
            return tariff

    raise ValueError(  # если ничего не найдено
        f"Тариф не найден: parking_id={parking_id}, vehicle_type={vehicle_type}, moment={moment}"
    )


def get_tariff_end_datetime(current: datetime, tariff: Tariff) -> datetime:
    boundary = datetime.combine(current.date(), tariff.end_time)  # создаем предполагаемый момент окончания тарифа:
    # сегодняшняя дата + время конца тарифа
    if tariff.start_time < tariff.end_time:  # обычный интервал
        if boundary <= current:  # дополнительная проверка
            boundary += timedelta(days=1)
    else:  # тариф проходит через полночь
        if current.time() >= tariff.start_time:
            boundary += timedelta(
                days=1
            )  # для тарифа 20 - 8, если current = 21:30 2026-10-16, boundary 2026-10-16 8:00
            # не заходим: для тарифа 20 - 8, если current = 3:00 2026-10-17, boundary 2026-10-17 8:00

    return boundary


def calculate_segment_cost(tariff: Tariff, duration_minutes: int) -> Decimal:  # расчет стоимости отрезка парковки
    # принимает тариф и временной отрезок, который входит в тариф
    # возвращает сумму
    duration_hours = Decimal(duration_minutes) / Decimal(
        "60"
    )  # переводим минуты в часы, потому что стоимость указана рубль/час

    if tariff.pricing_type == "free":  # бесплатный тариф
        return Decimal("0.00")

    if tariff.pricing_type == "fixed":  # фиксированный тариф (каждый час одна и та же цена)
        return (duration_hours * tariff.base_rate).quantize(Decimal("0.01"))  # часы * ставка тарифа
        # quantize(Decimal("0.01") два знака после зяпятой
    if tariff.pricing_type == "progressive":  # прогрессивный (первые часы одна цена, потом другая)
        first_hours_limit = Decimal(str(tariff.first_hours_num))  # берем кол-во первых часов с первой ставкой
        first_part = min(duration_hours, first_hours_limit)  # определяем сколько времени оплачиваем по первой ставке
        remaining_part = max(
            Decimal("0"), duration_hours - first_hours_limit
        )  # вычисляем часы после лимита отрицательный остаток = 0

        cost = (
            first_part * tariff.first_hours_price + remaining_part * tariff.following_hours_price  # расчет
        )
        return cost.quantize(Decimal("0.01"))

    raise ValueError(f"Неизвестный pricing_type: {tariff.pricing_type}")  # если попало не free/fixed/progressvie


def calculate_parking_cost(  # расчет полной стоимости парковки, бьет парковку на отрезки по тарифам и суммирует стоимость
    parking_id: int,
    arrival_time: datetime,
    departure_time: datetime,
    vehicle_type: str,
    tariffs: List[Tariff],
) -> Decimal:
    if departure_time <= arrival_time:  # защита от неправильного интервала времени: выезд раньше въезда
        raise ValueError("departure_time должен быть больше arrival_time")

    total_cost = Decimal("0.00")  # инициализация: общая сумма
    current = arrival_time  # текущая точка от которой считаем

    while current < departure_time:  # считаем, пока не наступило время выезда
        tariff = find_applicable_tariff(
            tariffs, parking_id, current, vehicle_type
        )  # находим активный тариф для текущего момента
        tariff_end = get_tariff_end_datetime(current, tariff)  # узнаем когда он оканчивается
        segment_end = min(tariff_end, departure_time)  # конец отрезка либо конец тарифа, либо выезд

        duration_minutes = int(
            (segment_end - current).total_seconds() // 60
        )  # считаем длину отрезка и переводим в минуты
        total_cost += calculate_segment_cost(tariff, duration_minutes)  # высчитываем сумму отрезка

        current = segment_end  # передвигаем указатель времени к концу посчитанного отрезка

    return total_cost.quantize(Decimal("0.01"))


def build_demo_tariffs() -> List[Tariff]:  # Создаёт и возвращает список тарифных правил
    return [
        Tariff(  # Для парковки 1, в будние дни, для автомобиля, действует фиксированный тариф 40 рублей в час
            parking_id=1,
            day_type="weekday",
            start_time=time(0, 0),
            end_time=time(0, 0),
            vehicle_type="car",
            pricing_type="fixed",
            base_rate=Decimal("40"),
        ),
        Tariff(  # На парковке 1 по выходным автомобиль стоит бесплатно весь день
            parking_id=1,
            day_type="weekend",
            start_time=time(0, 0),
            end_time=time(0, 0),
            vehicle_type="car",
            pricing_type="free",
        ),
        Tariff(  # На парковке 2 в будние дни с 8 до 20 действует фиксированная ставка 600 руб/час
            parking_id=2,
            day_type="weekday",
            start_time=time(8, 0),
            end_time=time(20, 0),
            vehicle_type="car",
            pricing_type="fixed",
            base_rate=Decimal("600"),
        ),
        Tariff(
            parking_id=2,  # На парковке 2 в будни с 20 до 8 парковка бесплатна
            day_type="weekday",
            start_time=time(20, 0),
            end_time=time(8, 0),
            vehicle_type="car",
            pricing_type="free",
        ),
        Tariff(
            parking_id=2,  # На парковке 2 в выходные дни парковка бесплатна в любое время
            day_type="weekend",
            start_time=time(0, 0),
            end_time=time(0, 0),
            vehicle_type="car",
            pricing_type="free",
        ),
        Tariff(  # На парковке 3 по будням первые два часа стоят 120 руб/час, а каждый следующий час 240 руб/час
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
        Tariff(  # На парковке 3 по выходным парковка бесплатна весь день
            parking_id=3,
            day_type="weekend",
            start_time=time(0, 0),
            end_time=time(0, 0),
            vehicle_type="car",
            pricing_type="free",
        ),
    ]
