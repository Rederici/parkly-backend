import argparse
import json
import logging
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

INPUT_PATH = Path("data/raw/parkings.json")
OUTPUT_PATH = Path("data/processed/parkings.json")
REPORT_PATH = Path("data/processed/report.json")

DAY_TYPE_MAP = {
    "будни": "weekday",
    "выходные дни": "weekend",
    "праздничные дни": "holiday",
}
VEHICLE_TYPE_MAP = {
    "Легковой автомобиль": "car",
    "Мотоцикл": "motorcycle",
    "Грузовой автомобиль": "truck",
}
TARIFF_SCHEME_MAP = {
    "фиксированный тариф": "fixed",
    "дифференцированный тариф": "progressive",
}
ALL_DAY_RANGE = "круглосуточно"
TIME_RANGE_SEPARATOR = "-"
TIME_FORMAT = "%H:%M"
PARKING_TYPE_ON_STREET = "on_street"
SOURCE_MOS_OPEN_DATA = "mos_open_data"
PRICING_STATUS_TARIFF = "tariff"
PRICING_STATUS_UNKNOWN = "unknown"
CAR_VEHICLE_TYPE = "car"


def extract_coordinates(geometry: dict) -> tuple[float, float] | None:
    if not geometry or "coordinates" not in geometry:
        return None

    coords = geometry["coordinates"]
    if not coords:
        return None

    first_segment = coords[0]
    if not first_segment:
        return None

    return tuple(first_segment[0])


def is_parking_paid(tariffs: list) -> bool:
    if not tariffs:
        return False

    for tariff in tariffs:
        if tariff.get("VehicleTypeForThisTariff") == "Легковой автомобиль":
            hour_price = tariff.get("HourPrice") or 0
            if hour_price > 0:
                return True

    return False


def optional_number(value):
    return None if value in (None, "") else value


def parse_time_range(raw: str | None) -> tuple[str | None, str | None]:
    if not raw or raw.strip().lower() == ALL_DAY_RANGE:
        return None, None

    parts = raw.split(TIME_RANGE_SEPARATOR)
    if len(parts) != 2:
        raise ValueError(f"Некорректный диапазон времени: {raw}")

    start, end = (part.strip() for part in parts)
    datetime.strptime(start, TIME_FORMAT)
    datetime.strptime(end, TIME_FORMAT)
    return start, end


def normalize_tariff(raw: dict) -> dict | None:
    if raw.get("is_deleted"):
        return None

    day_type = DAY_TYPE_MAP.get(raw.get("TariffPeriod"))
    vehicle_type = VEHICLE_TYPE_MAP.get(raw.get("VehicleTypeForThisTariff"))
    scheme = TARIFF_SCHEME_MAP.get(raw.get("TariffType"))
    if not (day_type and vehicle_type and scheme):
        return None

    time_from, time_to = parse_time_range(raw.get("TimeRange"))

    return {
        "external_id": raw.get("global_id"),
        "day_type": day_type,
        "vehicle_type": vehicle_type,
        "scheme": scheme,
        "time_from": time_from,
        "time_to": time_to,
        "hour_price": optional_number(raw.get("HourPrice")),
        "first_minutes_number": optional_number(raw.get("FirstMinutesNumber")),
        "first_minutes_price": optional_number(raw.get("FirstMinutesPrice")),
        "first_hours_number": optional_number(raw.get("FirstHoursNumber")),
        "first_hours_price": optional_number(raw.get("FirstHoursPrice")),
        "following_hours_number": optional_number(raw.get("FollowingHoursNumber")),
        "following_hours_price": optional_number(raw.get("FollowingHoursPrice")),
        "rest_of_day_price": optional_number(raw.get("RestOfTheDayPrice")),
    }


def normalize_tariffs(raw_tariffs: list) -> list[dict]:
    result = []
    for raw in raw_tariffs:
        tariff = normalize_tariff(raw)
        if tariff is not None:
            result.append(tariff)
    return result


def normalize_feature(feature: dict) -> dict | None:
    geometry = feature.get("geometry")
    properties = feature.get("properties", {})
    attributes = properties.get("attributes", {})

    coordinates = extract_coordinates(geometry)
    if not coordinates:
        return None

    raw_tariffs = attributes.get("Tariffs", [])
    tariffs = normalize_tariffs(raw_tariffs)
    has_car_tariffs = any(t["vehicle_type"] == CAR_VEHICLE_TYPE for t in tariffs)

    return {
        "global_id": attributes.get("global_id"),
        "parking_id": attributes.get("ID"),
        "name": attributes.get("ParkingName"),
        "address": attributes.get("Address"),
        "district": attributes.get("District"),
        "adm_area": attributes.get("AdmArea"),
        "zone_number": attributes.get("ParkingZoneNumber"),
        "capacity": attributes.get("CarCapacity"),
        "capacity_disabled": attributes.get("CarCapacityDisabled"),
        "lon": coordinates[0],
        "lat": coordinates[1],
        "is_paid": is_parking_paid(raw_tariffs),
        "parking_type": PARKING_TYPE_ON_STREET,
        "source": SOURCE_MOS_OPEN_DATA,
        "pricing_status": PRICING_STATUS_TARIFF if has_car_tariffs else PRICING_STATUS_UNKNOWN,
        "geometry": geometry,
        "tariffs": tariffs,
    }


def save_json_atomic(data: list | dict, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_fd, tmp_path = tempfile.mkstemp(dir=output_path.parent, suffix=".tmp")

    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp_file:
            json.dump(data, tmp_file, ensure_ascii=False, indent=2)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())

        Path(tmp_path).replace(output_path)
    except Exception:
        os.close(tmp_fd) if tmp_fd else None
        Path(tmp_path).unlink(missing_ok=True)
        raise


def parse_dataset(input_path: Path, output_path: Path) -> dict:
    logger.info(f"Чтение сырых данных: {input_path}")

    with open(input_path, encoding="utf-8") as f:
        geojson_data = json.load(f)

    features = geojson_data.get("features", [])
    total_count = len(features)
    logger.info(f"Всего записей в исходном файле: {total_count}")

    normalized = []
    skipped_no_coords = 0
    skipped_invalid = 0
    seen_ids = set()
    duplicates = 0

    for feature in features:
        try:
            normalized_record = normalize_feature(feature)

            if normalized_record is None:
                skipped_no_coords += 1
                continue

            global_id = normalized_record["global_id"]
            if global_id in seen_ids:
                duplicates += 1
                continue

            seen_ids.add(global_id)
            normalized.append(normalized_record)

        except Exception as e:
            skipped_invalid += 1
            logger.warning(f"Ошибка обработки записи {global_id}: {e}")

    save_json_atomic(normalized, output_path)

    report = {
        "total_input": total_count,
        "total_output": len(normalized),
        "skipped_no_coordinates": skipped_no_coords,
        "skipped_invalid": skipped_invalid,
        "duplicates_removed": duplicates,
        "unique_ids": len(seen_ids),
    }

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Парсер справочника парковок")
    parser.add_argument("--input", type=Path, default=INPUT_PATH, help="Путь к сырым данным")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH, help="Путь для нормализованных данных")
    parser.add_argument("--report", type=Path, default=REPORT_PATH, help="Путь для отчёта")

    args = parser.parse_args()

    if not args.input.exists():
        logger.error(f"Входной файл не найден: {args.input}")
        return 1

    try:
        report = parse_dataset(args.input, args.output)
        save_json_atomic(report, args.report)

        logger.info("Парсинг завершён")
        logger.info(f"Входных записей: {report['total_input']}")
        logger.info(f"Выходных записей: {report['total_output']}")
        logger.info(f"Отброшено без координат: {report['skipped_no_coordinates']}")
        logger.info(f"Отброшено дубликатов: {report['duplicates_removed']}")

        return 0

    except Exception as e:
        logger.error(f"Ошибка при парсинге: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())