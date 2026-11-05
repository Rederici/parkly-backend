import importlib.util
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "scripts" / "audit_parking_geodata.py"
spec = importlib.util.spec_from_file_location("parking_audit", path)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def feature(point=None):
    return {
        "geometry": {"type": "MultiLineString", "coordinates": [[point]] if point else []},
        "properties": {"attributes": {"global_id": 1, "Address": "Москва"}},
    }


def test_coordinate_order_and_map_link():
    row = audit.inspect_feature(feature([37.61, 55.75]))
    assert (row["lon"], row["lat"]) == (37.61, 55.75)
    assert "mlat=55.75&mlon=37.61" in row["map_url"]


def test_missing_coordinates_are_flagged_and_sample_reproducible():
    rows = [feature(), feature([37.61, 55.75]), feature([37.62, 55.76])]
    report, sample = audit.make_report(rows, 2)
    assert report["flagged_records"] == 1
    assert any("no_parser_coordinate" in row["reasons"] for row in sample)
    assert (report, sample) == audit.make_report(rows, 2)
