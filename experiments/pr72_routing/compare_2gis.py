"""Fetch 2GIS Routing API results for exactly the coordinates used by the offline experiment."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT = "https://routing.api.2gis.com/routing/7.0.0/global"
KEY_NAME = "DGIS_ROUTING_KEY"
HERE = Path(__file__).resolve().parent


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_key(env_file: Path | None) -> str:
    if os.environ.get(KEY_NAME):
        return os.environ[KEY_NAME].strip()
    if env_file:
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == KEY_NAME:
                return value.strip().strip("'\u0022")
    return ""


def ordered_items(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and all(key.isdigit() for key in value):
        return [value[key] for key in sorted(value, key=int)]
    return []


def wkt_line(wkt: str) -> list[list[float]]:
    match = re.fullmatch(r"LINESTRING(?:\s+Z)?\s*\(([^()]*)\)", wkt, flags=re.I)
    if not match:
        return []
    return [[float(value) for value in point.split()[:2]] for point in match[1].split(",")]


def geometry(route: dict) -> list:
    lines = []
    for maneuver in ordered_items(route.get("maneuvers")):
        for segment in ordered_items(maneuver.get("outcoming_path", {}).get("geometry")):
            line = wkt_line(segment.get("selection", ""))
            if len(line) >= 2:
                lines.append(line)
    return lines


def request_route(opener, key: str, pair: dict, mode: str) -> dict:
    payload = {
        "points": [{"type": "stop", "lon": lon, "lat": lat} for lon, lat in (pair["start"], pair["finish"])],
        "transport": "driving",
        "route_mode": "shortest" if mode == "shortest" else "fastest",
        "output": "detailed",
        "locale": "ru",
    }
    if mode == "jam":
        payload["traffic_mode"] = "jam"
    result = {
        "pair": pair["id"],
        "mode": mode,
        "request": payload,
        "requested_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    request = Request(
        f"{ENDPOINT}?{urlencode({'key': key})}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with opener.open(request, timeout=14) as response:
            body = json.load(response)
        routes = ordered_items(body.get("result"))
        if not routes:
            return result | {"status": "no_route", "http_status": 200}
        metric = "total_distance" if mode == "shortest" else "total_duration"
        route = min(routes, key=lambda option: option[metric])
        lines = geometry(route)
        return result | {
            "status": "ok" if lines else "missing_geometry",
            "http_status": 200,
            "available_alternatives": len(routes),
            "distance_m": route["total_distance"],
            "duration_s": route["total_duration"],
            "geometry": lines,
        }
    except HTTPError as error:
        return result | {"status": "http_error", "http_status": error.code}
    except (TimeoutError, URLError) as error:
        return result | {"status": type(error).__name__}
    except AttributeError, IndexError, KeyError, TypeError, ValueError:
        return result | {"status": "unexpected_response"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--scenarios", type=Path, default=HERE / "scenarios.json")
    parser.add_argument("--output", type=Path, default=Path("pr72-2gis.json"))
    args = parser.parse_args()
    key = read_key(args.env_file)
    if not key:
        parser.error(f"Configure {KEY_NAME} in the environment or pass an explicit --env-file")
    spec = json.loads(args.scenarios.read_text(encoding="utf-8-sig"))
    opener = build_opener(NoRedirect())
    rows = []
    for pair in spec["pairs"]:
        for mode in ("shortest", "jam"):
            row = request_route(opener, key, pair, mode)
            rows.append(row)
            print(pair["id"], mode, row["status"], row.get("http_status", ""), flush=True)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    if any(row["status"] != "ok" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
