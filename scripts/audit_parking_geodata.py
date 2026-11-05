"""Prepare a coordinate review from the Moscow parking GeoJSON.

The output is an audit only: it never changes coordinates or claims validity.
"""
import argparse
import csv
import json
import math
import random
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode


def inspect_feature(feature):
    properties = feature.get('properties') or {}
    attrs = properties.get('attributes') or {}
    geometry = feature.get('geometry') or {}
    coords = geometry.get('coordinates') or []
    reasons = []
    point = None
    try:
        # Match the current parser's selection; report unsupported structures.
        candidate = coords[0][0]
        if (not isinstance(candidate, (list, tuple)) or len(candidate) < 2
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                       for v in candidate[:2])):
            raise ValueError('invalid point')
        point = candidate[:2]
        if not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90):
            reasons.append('invalid_coordinate_range')
        elif not (35 <= point[0] <= 40 and 54 <= point[1] <= 57):
            reasons.append('outside_moscow_review_bounds')
    except (IndexError, KeyError, TypeError, ValueError):
        reasons.append('no_parser_coordinate')
    if not str(attrs.get('Address') or '').strip():
        reasons.append('missing_address')
    lon, lat = point if point is not None else ('', '')
    link = ''
    if point and not any(x in reasons for x in ('invalid_coordinate_range', 'outside_moscow_review_bounds')):
        link = 'https://www.openstreetmap.org/?' + urlencode({'mlat': lat, 'mlon': lon}) + f'#map=19/{lat}/{lon}'
    return {
        'global_id': attrs.get('global_id', ''), 'parking_id': attrs.get('ID', ''),
        'name': attrs.get('ParkingName', ''), 'address': attrs.get('Address', ''),
        'district': attrs.get('District', ''), 'geometry_type': geometry.get('type', ''),
        'lon': lon, 'lat': lat, 'reasons': ';'.join(reasons), 'map_url': link,
        'review_result': '', 'review_notes': '',
    }


def make_report(features, sample_size=25, seed=34):
    rows = [inspect_feature(f) for f in features]
    counts = Counter(reason for row in rows for reason in row['reasons'].split(';') if reason)
    flagged = [r for r in rows if r['reasons']]
    other = [r for r in rows if not r['reasons']]
    rng = random.Random(seed)
    rng.shuffle(flagged)
    rng.shuffle(other)
    # Reserve space for records that do not have automatic flags, too.
    nflagged = min(len(flagged), (sample_size + 1) // 2)
    nother = min(len(other), sample_size - nflagged)
    nflagged = min(len(flagged), sample_size - nother)
    sample = flagged[:nflagged] + other[:nother]
    return {
        'total_input': len(rows), 'flagged_records': len(flagged),
        'reason_counts': dict(sorted(counts.items())),
        'geometry_types': dict(sorted(Counter(r['geometry_type'] or 'missing' for r in rows).items())),
        'sample_size': len(sample), 'sample_seed': seed,
        'note': 'Flags require human review; no accuracy or 95% claim is calculated.',
    }, sample


def main():
    parser = argparse.ArgumentParser(description='Подготовить выборку для проверки парковок на карте')
    parser.add_argument('--input', type=Path, required=True, help='Исходный GeoJSON FeatureCollection')
    parser.add_argument('--output-dir', type=Path, required=True, help='Отдельная папка для отчёта')
    parser.add_argument('--sample-size', type=int, default=25)
    args = parser.parse_args()
    if args.sample_size < 1:
        parser.error('--sample-size должен быть положительным')
    with args.input.open(encoding='utf-8') as source:
        data = json.load(source)
    if (not isinstance(data, dict) or data.get('type') != 'FeatureCollection'
            or not isinstance(data.get('features'), list)):
        parser.error('ожидается GeoJSON FeatureCollection с массивом features')
    if not all(isinstance(item, dict) for item in data['features']):
        parser.error('каждый элемент features должен быть объектом')
    report, sample = make_report(data['features'], args.sample_size)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / 'audit-report.json').open('w', encoding='utf-8') as target:
        json.dump(report, target, ensure_ascii=False, indent=2)
    fields = ['global_id', 'parking_id', 'name', 'address', 'district', 'geometry_type',
              'lon', 'lat', 'reasons', 'map_url', 'review_result', 'review_notes']
    with (args.output_dir / 'manual-review.csv').open('w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sample)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
