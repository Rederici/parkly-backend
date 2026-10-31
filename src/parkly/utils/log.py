import sys
from datetime import UTC, datetime
from os import PathLike
from pathlib import Path

from loguru import logger


def _console_format(record):  # вспомогательная ф-ия, возвращает лог в заданном виде
    log_id = record["extra"].get("id", "-")  # достаем id, если задан, если нет -
    return (
        f"<green>{record['time'].strftime('%Y-%m-%d %H:%M:%S')}</green> | "  # время записи лога
        f"<level>{record['level'].name:<8}</level> | "  # уровень логирования DEBUG/INFO/WARNING/ERROR
        f"<cyan>{log_id:<6}</cyan> | "  # вывод id лога
        f"{record['message']}\n"  # вывод сообщения лога
        f"{record['exception'] or ''}"  # исключение если было, то будет дописано, если нет - пустая строка
    )


def setup_logging(dir: PathLike, level: str = "INFO"):
    log_path = Path(dir)
    log_path.mkdir(exist_ok=True, parents=True)
    filename = datetime.now(UTC).strftime("%y%m%d_%H%M%S")

    logger.remove()

    logger.add(
        sink=sys.stdout,
        level=level,
        format=_console_format,
        colorize=True,
    )

    logger.add(
        sink=str(log_path / f"{filename}.log"),
        level="DEBUG",
        format=_console_format,
        colorize=False,
        encoding="utf-8",
    )

    logger.add(
        sink=str(log_path / f"{filename}.jsonl"),
        level="DEBUG",
        serialize=True,
        encoding="utf-8",
    )

    logger.configure(extra={"id": "-"})

    return logger
