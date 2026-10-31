import os
import shutil
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

from parkly.routing.valhalla.client import ValhallaHttpClient

VALHALLA_IMAGE = os.getenv("VALHALLA_IMAGE", "ghcr.io/valhalla/valhalla-scripted:3.9.0")
VALHALLA_PORT = 8002
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PBF_PATH = DATA_DIR / "moscow-center.osm.pbf"
CACHE_DIR = DATA_DIR / ".valhalla-cache"
STARTUP_TIMEOUT_S = int(os.getenv("VALHALLA_STARTUP_TIMEOUT", "900"))

_PROBE_BODY = {
    "locations": [
        {"lat": 55.7539, "lon": 37.6208},
        {"lat": 55.7414, "lon": 37.6209},
    ],
    "costing": "pedestrian",
    "directions_type": "none",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)


def _wait_until_graph_is_ready(base_url: str) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    last_error = "нет ответа"
    while time.monotonic() < deadline:
        try:
            response = httpx.post(
                f"{base_url}/route",
                json=_PROBE_BODY,
                timeout=10,
                trust_env=False,
            )
            if response.status_code == 200:
                return
            last_error = f"{response.status_code}: {response.text[:200]}"
        except httpx.HTTPError as exc:
            last_error = repr(exc)
        time.sleep(3)
    raise RuntimeError(f"Valhalla не готова за {STARTUP_TIMEOUT_S} с: {last_error}")


@pytest.fixture(scope="session")
def valhalla_url() -> Iterator[str]:
    if not PBF_PATH.exists():
        pytest.skip(
            f"Нет экстракта {PBF_PATH}; см. tests/data/README.md",
            allow_module_level=False,
        )

    CACHE_DIR.mkdir(exist_ok=True)
    CACHE_DIR.chmod(0o777)
    shutil.copy2(PBF_PATH, CACHE_DIR / PBF_PATH.name)

    container = (
        DockerContainer(VALHALLA_IMAGE)
        .with_exposed_ports(VALHALLA_PORT)
        .with_volume_mapping(str(CACHE_DIR), "/custom_files", "rw")
        .with_env("server_threads", "2")
        .with_env("serve_tiles", "True")
        .with_env("use_default_speeds_config", "False")
        .with_env("use_tiles_ignore_pbf", "False")
        .with_env("build_tar", "True")
        .with_env("build_elevation", "False")
        .with_env("build_admins", "False")
        .with_env("build_time_zones", "False")
        .with_env("build_transit", "False")
        .with_env("force_rebuild", "False")
        .waiting_for(
            HttpWaitStrategy(VALHALLA_PORT, "/status").for_status_code(200).with_startup_timeout(STARTUP_TIMEOUT_S)
        )
    )
    with container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(VALHALLA_PORT)
        base_url = f"http://{host}:{port}"
        _wait_until_graph_is_ready(base_url)
        yield base_url


@pytest.fixture
async def engine(valhalla_url: str) -> AsyncIterator[ValhallaHttpClient]:
    async with httpx.AsyncClient(base_url=valhalla_url, trust_env=False) as http:
        yield ValhallaHttpClient(valhalla_url, client=http)
