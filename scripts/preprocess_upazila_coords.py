#!/usr/bin/env python3
"""Pre-process upazila.json: deduplicate, normalize district names, output clean coords.

Strips ' Upazila' / ' District' suffixes. Applies only systematic district
name aliases (old→new transliteration). No per-upazila name hacks needed.
"""

import json
import sys

DISTRICT_ALIAS = {
    'Barishal': 'Barisal',
    'Bogura': 'Bogra',
    'Chattogram': 'Chittagong',
    'Cumilla': 'Comilla',
    'Chapai Nawabganj': 'Nawabganj',
    'Khagrachari': 'Khagrachhari',
}


def main():
    src = sys.argv[1]
    dst = sys.argv[2]

    with open(src) as f:
        raw = json.load(f)

    seen = {}
    for entry in raw:
        name = entry['upazilaLabel'].removesuffix(' Upazila')
        raw_district = entry['districtLabel'].removesuffix(' District')
        district = DISTRICT_ALIAS.get(raw_district, raw_district)

        key = (district, name)
        if key not in seen:
            seen[key] = {
                'name': name,
                'lat': float(entry['lat']),
                'lng': float(entry['long']),
                'district': district,
            }

    output = list(seen.values())
    output.sort(key=lambda x: (x['district'], x['name']))

    with open(dst, 'w') as f:
        json.dump(output, f, indent=2)

    missed = len(raw) - len(output)
    print(f'Wrote {len(output)} upazila coords to {dst}')
    print(f'  (deduped {missed} duplicate(s), from {len(raw)} raw entries)')


if __name__ == '__main__':
    main()
