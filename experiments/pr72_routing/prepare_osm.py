"""Convert official OSM API XML tiles into a small, reproducible routing snapshot."""

import argparse
import gzip
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def convert(files: list[Path], retrieved_at: str) -> dict:
    nodes = {}
    roads = {}
    other = {}
    sources = []
    for file in files:
        data = file.read_bytes()
        root = ET.fromstring(data)
        bounds = root.find("bounds")
        sources.append(
            {
                "file": file.name,
                "bbox": dict(bounds.attrib) if bounds is not None else {},
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
        for item in root:
            if item.tag not in {"node", "way", "relation"}:
                continue
            item_id = int(item.attrib["id"])
            tags = {tag.attrib["k"]: tag.attrib["v"] for tag in item.findall("tag")}
            record = {"type": item.tag, "id": item_id, "tags": tags}
            if item.tag == "node":
                point = {key: float(item.attrib[key]) for key in ("lat", "lon")}
                nodes[item_id] = point
                if tags.get("amenity") == "parking_entrance" or any(
                    key in tags for key in ("barrier", "motorcar", "motor_vehicle", "vehicle", "access")
                ):
                    other[item.tag, item_id] = record | point
            elif item.tag == "way" and "highway" in tags:
                roads[item_id] = record | {"nodes": [int(nd.attrib["ref"]) for nd in item.findall("nd")]}
            elif item.tag == "relation" and tags.get("type", "").startswith("restriction"):
                other[item.tag, item_id] = record | {
                    "members": [
                        {"type": member.attrib["type"], "ref": int(member.attrib["ref"]), "role": member.attrib["role"]}
                        for member in item.findall("member")
                    ]
                }
    elements = [road | {"geometry": [nodes[node] for node in road["nodes"]]} for _, road in sorted(roads.items())]
    elements.extend(record for _, record in sorted(other.items()))
    return {
        "attribution": "© OpenStreetMap contributors, ODbL 1.0",
        "retrieved_at": retrieved_at,
        "sources": sources,
        "elements": elements,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieved-at", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("tiles", type=Path, nargs="+")
    args = parser.parse_args()
    snapshot = convert(args.tiles, args.retrieved_at)
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()
    args.output.write_bytes(gzip.compress(payload, mtime=0))


if __name__ == "__main__":
    main()
