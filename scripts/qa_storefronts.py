"""Audit Apple metadata and storefront pages for a qa_discovery JSONL run."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

import requests


def lookup(ids, country):
    response = requests.get('https://itunes.apple.com/lookup',
                            params={'id': ','.join(ids), 'country': country}, timeout=20)
    response.raise_for_status()
    return {str(row['collectionId']): row for row in response.json()['results']
            if row.get('collectionType') == 'Album'}


def audit(card, us, kr):
    ident = card['id'].removeprefix('itunes-us-')
    expected_cover = us.get('artworkUrl100', '').replace('100x100bb', '600x600bb')
    result = dict(id=ident, title=card['title'],
                  us=(us.get('collectionName'), us.get('artistName')) == (card['title'], card['artists']),
                  artwork=False, kr=False)
    url = kr.get('collectionViewUrl', '')
    if urlsplit(url).hostname == 'music.apple.com' and '/kr/' in url:
        try:
            with requests.get(url, stream=True, timeout=15) as reply:
                result['kr'] = reply.ok and '/kr/' in reply.url and ident in reply.url
        except requests.RequestException:
            pass
    if expected_cover and expected_cover == card['artwork']:
        try:
            with requests.get(expected_cover, stream=True, timeout=15) as reply:
                result['artwork'] = reply.ok and reply.headers.get('Content-Type', '').startswith('image/') and bool(next(reply.iter_content(16), b''))
        except requests.RequestException:
            pass
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.results.read_text().splitlines()]
    cards = {a['id'].removeprefix('itunes-us-'): a for row in rows for a in row['cards']
             if a['id'].startswith('itunes-us-')}
    for index in range(0, len(cards), 50):
        ids = list(cards)[index:index + 50]
        us, kr = lookup(ids, 'us'), lookup(ids, 'kr')
        for ident in ids:
            print(json.dumps(audit(cards[ident], us.get(ident, {}), kr.get(ident, {})), ensure_ascii=False), flush=True)
