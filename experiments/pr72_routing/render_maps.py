"""Render the report maps from the recorded experiment runs (requires matplotlib)."""

import argparse
import json
from math import cos, radians
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from routing import blocks_car, build_graph, load_snapshot

HERE = Path(__file__).resolve().parent
LOCAL, PROVIDER, BYPASS, DELAY = "#1c59b0", "#a04516", "#006f5d", "#9b2f56"


def project(point):
    lon, lat = point
    return (lon - 37.595) * 111_195 * cos(radians(55.755)), (lat - 55.755) * 111_195


def plot(graph, pair, layers, title, output, delayed=None, blocked=()):
    fig, ax = plt.subplots(figsize=(8.6, 5.3), layout="constrained")
    all_points = [pair["start"], pair["finish"]]
    edges = {tuple(sorted((edge.start, edge.end))) for group in graph.outgoing.values() for edge in group}
    streets = [[project(graph.points[node]) for node in edge] for edge in sorted(edges)]
    ax.add_collection(LineCollection(streets, colors="#d3dce4", linewidths=0.65, zorder=1))
    for label, lines, color, style in layers:
        all_points.extend(point for line in lines for point in line)
        collection = LineCollection(
            [[project(point) for point in line] for line in lines],
            colors=color,
            linewidths=2.5,
            linestyles=style,
            zorder=3,
        )
        ax.add_collection(collection)
        ax.plot([], [], color=color, linestyle=style, linewidth=2.5, label=label)
    if delayed:
        xs, ys = zip(*(project(graph.points[node]) for node in delayed[1:]), strict=True)
        ax.plot(xs, ys, color=DELAY, linewidth=5, zorder=4, label="Ребро с задержкой")
    if blocked:
        xs, ys = zip(*(project(point) for point in blocked), strict=True)
        ax.scatter(xs, ys, marker="x", color=DELAY, s=85, linewidth=2.5, label="Закрытый проезд OSM", zorder=5)
    for field, marker, label in [("start", "o", "Старт"), ("finish", "s", "Въезд OSM")]:
        x, y = project(pair[field])
        ax.scatter(x, y, c="#192c41", edgecolor="white", linewidth=1.4, s=83, marker=marker, label=label, zorder=5)
    xs, ys = zip(*(project(point) for point in all_points), strict=True)
    ax.set_xlim(min(xs) - 110, max(xs) + 110)
    ax.set_ylim(min(ys) - 110, max(ys) + 110)
    ax.set_aspect("equal", adjustable="box")
    ax.set_title(title, loc="left", fontweight="bold", color="#192c41", pad=12)
    ax.tick_params(left=False, bottom=False, labelleft=False, labelbottom=False)
    for spine in ax.spines.values():
        spine.set_color("#ccd6df")
    ax.set_facecolor("#f7f9fb")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=9)
    left, right = ax.get_xlim()
    bottom, top = ax.get_ylim()
    scale = 100 if right - left < 1150 else 200
    x, y = left + 0.07 * (right - left), bottom + 0.08 * (top - bottom)
    ax.plot([x, x + scale], [y, y], lw=2.2, c="#192c41", zorder=6)
    ax.text(x + scale / 2, y + 14, f"{scale} м", ha="center", va="bottom", fontsize=9)
    ax.set_xlabel(
        "© OpenStreetMap contributors · ODbL 1.0"
        + ("  |  Маршрут 2ГИС Routing API" if any(layer[2] == PROVIDER for layer in layers) else ""),
        loc="left",
        color="#405064",
        fontsize=9,
    )
    fig.savefig(output, dpi=170, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, required=True)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--dgis", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, default=HERE / "osm-moscow.json.gz")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    local = json.loads(args.local.read_text(encoding="utf-8"))
    external = json.loads(args.dgis.read_text(encoding="utf-8"))
    pairs = {pair["id"]: pair for pair in local["pairs"]}
    by_mode = {(row["pair"], row["mode"]): row for row in external if row["status"] == "ok"}
    elements = load_snapshot(args.snapshot)["elements"]
    graph = build_graph(elements, tuple(local["graph"]["bounds"]))
    blocked_nodes = {
        item["id"]: (item["lon"], item["lat"])
        for item in elements
        if item["type"] == "node" and blocks_car(item["tags"])
    }
    before = json.loads(args.before.read_text(encoding="utf-8"))
    before_pairs = {pair["id"]: pair for pair in before["pairs"]}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for pair_id, metric, mode, title, filename in (
        ("P7", "distance", "shortest", "P7. Кратчайшие маршруты", "pr72-map-shortest.png"),
        ("P5", "time", "jam", "P5. Закрытые проезды в первой модели", "pr72-map-traffic.png"),
    ):
        pair = pairs[pair_id]
        selected = pair["modes"][metric]["astar"]
        label = "Локальный A*"
        blocked = []
        if selected is None:
            selected = before_pairs[pair_id]["modes"][metric]["astar"]
            label = "Первая модель, без барьеров"
            nodes = [edge[1] for edge in selected["edge_keys"]] + [selected["edge_keys"][-1][2]]
            blocked = [blocked_nodes[node] for node in nodes if node in blocked_nodes]
        layers = [(label, [selected["geometry"]], LOCAL, "solid")]
        if (pair_id, mode) in by_mode:
            layers.append(("2ГИС", by_mode[pair_id, mode]["geometry"], PROVIDER, "dashed"))
        plot(graph, pair, layers, title, args.output_dir / filename, blocked=blocked)
    penalty = local["penalty"]
    pair = pairs[penalty["pair"]]
    cases = penalty["cases"]
    plot(
        graph,
        pair,
        [
            ("Базовый путь", [cases["baseline"]["geometry"]], LOCAL, "solid"),
            ("Объезд при задержке", [cases["above"]["geometry"]], BYPASS, "dashed"),
        ],
        f"{pair['id']}. Переключение на объезд",
        args.output_dir / "pr72-map-detour.png",
        penalty["edge"],
    )


if __name__ == "__main__":
    main()
