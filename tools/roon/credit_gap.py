"""Why do catalogue credits not match Roon album subtitles? Prints counts only.

Reads a saved probe capture and a frozen discovery result on this computer. It makes
no network call and never prints a title, name or identifier. A match here compares
displayed text; it does not identify a recording session or an edition.
"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

LINK = re.compile(r'\[\[[^|\[\]]*\|([^\[\]]*)\]\]')
SPLIT = re.compile(r'\s*(?:&|;|/|,|·|\band\b)\s*', re.I)
ENSEMBLE = re.compile(r'orche?st|philharm|symphon|sinfoni|kapelle|ensemble|choir|chorus|chor\b|singverein|consort|academy', re.I)
ALIASES = [(r'wiener philharmoniker|vienna philharmonic( orchestra)?', 'vienna philharmonic'),
           (r'bayerisches staatsorchester', 'bavarian state orchestra'),
           (r'new york philharmonic( orchestra)?|new yorker philharmoniker', 'new york philharmonic')]


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text).casefold() if c.isalnum())


def names(text):
    return {fold(p) for p in SPLIT.split(text or '') if len(fold(p)) > 2}


def tidy(text):
    """Names without link markup, honorifics or a known second spelling of an orchestra."""
    text = LINK.sub(r'\1', text or '')
    for pattern, name in ALIASES:
        text = re.sub(pattern, name, text, flags=re.I)
    return re.sub(r'\b(?:sir|dame|the)\s+', '', text, flags=re.I)


def people(text):
    return {fold(p) for p in SPLIT.split(tidy(text)) if len(fold(p)) > 2 and not ENSEMBLE.search(p)}


# Each rule is looser than the one before it. The title is equal in all but the last.
RULES = {
    'as_compared_now': lambda c, a: names(c) == names(a),
    'link_markup_removed': lambda c, a: names(LINK.sub(r'\1', c)) == names(LINK.sub(r'\1', a)),
    'plus_name_spelling': lambda c, a: names(tidy(c)) == names(tidy(a)),
    'one_side_lists_fewer_names': lambda c, a: bool(names(tidy(a))) and (names(tidy(c)) <= names(tidy(a)) or names(tidy(a)) <= names(tidy(c))),
    'same_person_only': lambda c, a: bool(people(c) & people(a)),
}


def report(cards, albums):
    subtitles = [a[1] for a in albums]
    clean = [LINK.sub(r'\1', s) for s in subtitles]
    out = {'cards': len(cards), 'roon_albums': len(albums), 'subtitle_format': {
        'link_markup': sum(bool(LINK.search(s)) for s in subtitles),
        'comma': sum(',' in s for s in clean), 'slash': sum('/' in s for s in clean), 'ampersand': sum('&' in s for s in clean),
        'one_name': sum(len(names(s)) == 1 for s in clean), 'names_an_ensemble': sum(bool(ENSEMBLE.search(s)) for s in clean)}}
    same_title = [[a for a in albums if fold(a[0]) == fold(title)] for title, _ in cards]
    out['cards_with_same_title'] = sum(map(bool, same_title))
    out['cards_matched'] = {}
    for name, rule in RULES.items():
        hits = [sum(rule(credit, a[1]) for a in rows) for (_, credit), rows in zip(cards, same_title)]
        out['cards_matched'][name] = {'any': sum(h > 0 for h in hits), 'exactly_one': sum(h == 1 for h in hits)}
    out['same_title_but_no_shared_person'] = sum(
        bool(rows) and not any(people(credit) & people(a[1]) for a in rows) for (_, credit), rows in zip(cards, same_title))
    out['shared_person_under_any_title'] = sum(any(people(credit) & people(a[1]) for a in albums) for _, credit in cards)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discovery_jsonl', type=Path)
    parser.add_argument('probe_jsonl', type=Path)
    parser.add_argument('--case', action='append', required=True, metavar='CASE[=QUERY]')
    args = parser.parse_args()
    read = lambda path: [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    results, rows = {r['case']: r for r in read(args.discovery_jsonl)}, read(args.probe_jsonl)
    for spec in args.case:
        case, _, query = spec.partition('=')
        if case not in results:
            parser.error('Unknown case')
        cards = [(c['title'], c['artists']) for c in results[case]['cards'] if c.get('catalogueOrigin') == 'live']
        albums = {(i.get('title') or '', i.get('subtitle') or '') for r in rows
                  if (r.get('list') or {}).get('title') == 'Albums' and (not query or r.get('query') == query)
                  for i in r['items'] if i.get('hint') not in ('action', 'action_list', 'header')}
        if not albums:
            parser.error('No album list for this case in the capture')
        print(json.dumps({'case': case, **report(cards, sorted(albums))}))


if __name__ == '__main__':
    main()
