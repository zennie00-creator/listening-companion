"""Local display-evidence A/B using a frozen discovery result and an approved Browse capture."""
import argparse
import json
from pathlib import Path
from listening.candidates import Candidate, compare_local


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discovery_jsonl', type=Path)
    parser.add_argument('probe_jsonl', type=Path)
    parser.add_argument('--case', required=True)
    parser.add_argument('--album-list', required=True, help='Exact title of an album-level list you verified in Roon')
    args = parser.parse_args()
    results = [r for r in map(json.loads, args.discovery_jsonl.read_text().splitlines()) if r['case'] == args.case]
    if len(results) != 1:
        parser.error('Expected one frozen discovery result for this case')
    cards = [Candidate.catalogue(c, (c.get('metadata') or {}).get('observed_at', '')) for c in results[0]['cards'] if c.get('catalogueOrigin') == 'live']
    observations = []
    found = False
    for row in map(json.loads, args.probe_jsonl.read_text().splitlines()):
        if row.get('list', {}).get('title') == args.album_list:
            found = True
            observations.extend(Candidate.browse_album(item, row['observedAt']) for item in row['items']
                                if item.get('hint') not in ('action', 'action_list', 'header'))
    if not found:
        parser.error('Album-level list missing from probe capture')
    for mode, evidence in [('OFF', []), ('ON', observations)]:
        print(json.dumps({mode: compare_local(cards, evidence)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
