"""Запуск Parkly одной командой: uv run parkly-demo

Не нужны Docker, база и ключи: дороги, парковки и страница лежат в папке demo.
"""

import os
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

DEMO = Path(__file__).resolve().parents[2] / "demo"
PORT = 8000


def main() -> None:
    # Значения по умолчанию. Свои можно задать в .env или переменных окружения
    defaults = {
        "POSTGRES__HOST": "localhost",
        "POSTGRES__USERNAME": "postgres",
        "POSTGRES__PASSWORD": "postgres",
        "DGIS__API_KEY": "not_set",
    }
    if not Path(".env").exists():
        for name, value in defaults.items():
            os.environ.setdefault(name, value)
    os.environ["RECOMMENDATION__PARKING_SOURCE"] = "file"
    os.environ["RECOMMENDATION__PARKING_PATH"] = str(DEMO / "parkings.json")
    os.environ["RECOMMENDATION__ROADS_PATH"] = str(DEMO / "roads.osm.gz")

    from parkly.main import app
    from parkly.recommendation.dependencies import get_catalog, get_engine

    print("Загружаю дороги и парковки, это несколько секунд...")
    get_engine()
    get_catalog()
    app.mount("/", StaticFiles(directory=DEMO / "web", html=True), name="web")

    address = f"http://localhost:{PORT}"
    print(f"Готово: {address}  Остановить: Ctrl+C")
    threading.Timer(1.0, webbrowser.open, [address]).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
