import argparse
import hashlib
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

import httpx
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from tqdm import tqdm

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

API_BASE_URL = "https://apidata.mos.ru/v1"
DATASET_ID = 623
API_URL = f"{API_BASE_URL}/features/{DATASET_ID}"
API_KEY = os.getenv("moscow_data_key")
CHUNK_SIZE = 64 * 1024
MAX_RETRIES = 3
RETRY_DELAY_MIN = 2
RETRY_DELAY_MAX = 10
API_TIMEOUT = 30.0
BATCH_SIZE = 1000


def compute_sha256(file_path: Path) -> str:
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
            sha256_hash.update(chunk)
    return sha256_hash.hexdigest()


def save_checksum(file_path: Path, checksum: str) -> None:
    checksum_path = file_path.with_suffix(file_path.suffix + ".sha256")
    checksum_path.write_text(f"{checksum}  {file_path.name}\n", encoding="utf-8")
    logger.info(f"Контрольная сумма сохранена: {checksum_path.name}")


@retry(
    stop=stop_after_attempt(MAX_RETRIES),
    wait=wait_exponential(multiplier=1, min=RETRY_DELAY_MIN, max=RETRY_DELAY_MAX),
    retry=retry_if_exception_type((httpx.RequestError, httpx.TimeoutException)),
    reraise=True,
)
def download_all_records() -> bytes:
    if not API_KEY:
        raise ValueError("API ключ не найден. Укажите DATA_MOS_API_KEY в .env файле")
    
    all_features = []
    skip = 0
    
    with tqdm(desc="Загрузка записей", unit=" объектов") as pbar:
        while True:
            params = {"$top": BATCH_SIZE, "$skip": skip, "api_key": API_KEY}
            
            response = httpx.get(API_URL, params=params, timeout=API_TIMEOUT)
            response.raise_for_status()
            response_data = response.json()
            
            # извлекаем массив features
            features = response_data.get("features", [])
            
            if not features:
                break
            
            all_features.extend(features)
            pbar.update(len(features))
            
            if len(features) < BATCH_SIZE:
                break
            
            skip += BATCH_SIZE
    
    # создание geojson
    geojson_output = {
        "type": "FeatureCollection",
        "features": all_features
    }
    
    return json.dumps(geojson_output, ensure_ascii=False, indent=2).encode("utf-8")


def download_from_api(output_path: Path) -> str:
    json_bytes = download_all_records()
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # создание временного файла
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=output_path.parent, 
        suffix=".tmp"
    )
    
    try:
        os.write(tmp_fd, json_bytes)
        os.fsync(tmp_fd)
        os.close(tmp_fd)  
        
        Path(tmp_path).replace(output_path)
    except Exception:
        os.close(tmp_fd) if tmp_fd else None
        Path(tmp_path).unlink(missing_ok=True)
        raise
    
    return compute_sha256(output_path)


def copy_from_local(source_path: Path, output_path: Path) -> str:
    logger.info(f"Копирование из локального файла: {source_path}")
    if not source_path.exists():
        raise FileNotFoundError(f"Исходный файл не найден: {source_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    source_checksum = compute_sha256(source_path)
    file_size = source_path.stat().st_size
    
    # создаем временный файл
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=output_path.parent, 
        suffix=".tmp"
    )
    
    try:
        with open(source_path, "rb") as src:
            while chunk := src.read(CHUNK_SIZE):
                os.write(tmp_fd, chunk)
                if 'pbar' in locals():
                    pbar.update(len(chunk))
        
        os.fsync(tmp_fd)
        os.close(tmp_fd) 
        
        Path(tmp_path).replace(output_path)
    except Exception:
        os.close(tmp_fd) if tmp_fd else None
        Path(tmp_path).unlink(missing_ok=True)
        raise

    return source_checksum


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузчик данных парковок")
    parser.add_argument(
        "--source", choices=["file", "api"], required=True, help="Источник данных"
    )
    parser.add_argument("--path", type=Path, help="Путь к локальному файлу (для --source file)")
    parser.add_argument(
        "--output", type=Path, default=Path("data/raw/parkings.json"), help="Целевой путь"
    )
    parser.add_argument("--force", action="store_true", help="Перезаписать существующий файл")

    args = parser.parse_args()

    if args.output.exists() and not args.force:
        checksum_path = args.output.with_suffix(args.output.suffix + ".sha256")
        if checksum_path.exists():
            logger.info("Файл уже существует. Используйте --force для принудительного обновления.")
            return 0

    try:
        if args.source == "file":
            if not args.path:
                logger.error("Для --source file необходимо указать --path")
                return 1
            checksum = copy_from_local(args.path, args.output)
        else:
            checksum = download_from_api(args.output)

        save_checksum(args.output, checksum)
        logger.info("Загрузка завершена")
        return 0

    except Exception as e:
        logger.error(f"Ошибка при загрузке:\n{e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())