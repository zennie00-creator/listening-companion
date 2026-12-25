"""Local display-evidence A/B using a frozen discovery result and an approved Browse capture."""
import argparse
import json
from collections import Counter
from pathlib import Path
from listening.candidates import Candidate, compare_local
from listening.identity import normalize


def album_observations(rows, album_list, query=None):
    """Album rows from one capture, or None if that list is missing.

    One capture can hold several queries and paths, so the same album may be listed
    again. Repeats across lists collapse. Two equal rows inside one list stay two
    rows, because nothing shown there tells them apart."""
    counts, first, found = Counter(), {}, False
    for row in rows:
        if (row.get('list') or {}).get('title') != album_list or (query and row.get('query') != query):
            continue
        found = True
        local = Counter()
        for item in row.get('items') or []:
            if item.get('hint') in ('action', 'action_list', 'header'):
                continue
            seen = Candidate.browse_album(item, row['observedAt'])
            key = (normalize(seen.title), normalize(seen.credits))
            local[key] += 1
            first.setdefault(key, seen)
        counts |= local
    return [first[key] for key, count in counts.items() for _ in range(count)] if found else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discovery_jsonl', type=Path)
    parser.add_argument('probe_jsonl', type=Path)
    parser.add_argument('--case', required=True)
    parser.add_argument('--album-list', required=True, help='Exact title of an album-level list you verified in Roon')
    parser.add_argument('--query', help='Only rows captured for this probe query')
    args = parser.parse_args()
    results = [r for r in map(json.loads, args.discovery_jsonl.read_text().splitlines()) if r['case'] == args.case]
    if len(results) != 1:
        parser.error('Expected one frozen discovery result for this case')
    cards = [Candidate.catalogue(c, (c.get('metadata') or {}).get('observed_at', '')) for c in results[0]['cards'] if c.get('catalogueOrigin') == 'live']
    rows = list(map(json.loads, args.probe_jsonl.read_text().splitlines()))
    observations = album_observations(rows, args.album_list, args.query)
    if observations is None:
        parser.error('Album-level list missing from probe capture')
    for mode, evidence in [('OFF', []), ('ON', observations)]:
        print(json.dumps({mode: compare_local(cards, evidence)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
