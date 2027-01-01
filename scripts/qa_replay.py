"""Run the app again on AI replies saved from earlier paid tests. Free: it never calls the AI.

The set is a folder kept outside Git: replies.jsonl (what the AI answered, no personal notes), catalogue.json.gz
(the Apple rows those answers led to) and baseline.json (the last accepted result).

  python scripts/qa_replay.py SET                       run and compare with the baseline
  python scripts/qa_replay.py SET --accept              run and make this the baseline
  python scripts/qa_replay.py SET --add RESULTS.jsonl   add the output of qa_live_ai.py or qa_photo.py
  python scripts/qa_replay.py SET --fetch               look up missing Apple rows once each (free, slow)
  python scripts/qa_replay.py SET --refuse              repeat with 30% of the lookups refused

It shows what this code does with answers already given. It is no evidence about new AI answers, sound, taste or
speed: only a paid run shows those. MusicBrainz always answers with nothing here."""
import argparse
import gzip
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import Mock, patch

import requests

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / 'scripts')]
UNUSED = re.compile('Price|Explicit|preview|ViewUrl|artworkUrl[36]0|currency|isStreamable|copyright|primaryGenre|amgArtist|artistId|contentAdvisory')
# Kept apart from the app's own check of works, so that one mistake cannot hide the other.
OPUS = {'rach-one': r'op\.? ?1\b', 'mahler': r'symphon\w* no\.? ?2\b|resurrection|auferstehung', 'jupiter-sound': r'551|jupiter',
        'new-sibelius': r'op\.? ?82\b|symphon\w* no\.? ?5\b', 'new-abbado': r'op\.? ?98\b|symphon\w* no\.? ?4\b', 'new-gould': r'goldberg|988',
        'new-la-mer': r'la mer', 'karajan-nine': r'op\.? ?125\b|symphon\w* no\.? ?9\b', 'karajan-1962': r'op\.? ?125\b|symphon\w* no\.? ?9\b',
        'switch-dvorak': r'op\.? ?88\b|symphon\w* no\.? ?8\b', 'switch-kleiber': r'op\.? ?92\b|symphon\w* no\.? ?7\b',
        'rach-concerto': r'op\.? ?18\b|concerto no\.? ?2\b', 'rach-symphony': r'op\.? ?27\b|symphon\w* no\.? ?2\b'}
PERFORMER = {'new-abbado': 'Abbado', 'new-gould': 'Gould', 'karajan-nine': 'Karajan', 'karajan-1962': 'Karajan', 'switch-kleiber': 'Carlos Kleiber'}
QUESTION = {'missing', 'ambiguous', 'ambiguous-ai', 'switch-bruch'}
FEWER = {'mahler', 'karajan-nine', 'karajan-1962', 'new-abbado', 'new-gould', 'switch-kleiber'}  # They ask for three albums or for one recording.
INSTRUMENT = re.compile('트럼펫|호른|현악|금관|목관|바이올린|첼로|콘트라베이스|심벌|드럼|플루트|클라리넷|오보에|타악')


def key_of(url, params):
    return url + json.dumps(params, sort_keys=True)


def load(folder):
    rows = [json.loads(line) for line in (folder / 'replies.jsonl').read_text(encoding='utf-8').splitlines()]
    book = folder / 'catalogue.json.gz'
    return rows, json.loads(gzip.decompress(book.read_bytes())) if book.exists() else {}


def keep(folder, book):
    (folder / 'catalogue.json.gz').write_bytes(gzip.compress(json.dumps(book, ensure_ascii=False).encode(), mtime=0))


def add(folder, files):
    path = folder / 'replies.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
    known = {row['id'] for row in rows}
    for file in map(Path, files):
        for number, line in enumerate(file.read_text(encoding='utf-8').splitlines()):
            if not line.startswith('{'):
                continue
            result = json.loads(line)
            texts = [call['text'] for call in result.get('calls') or [] if call.get('text')]
            ident = f'{file.parent.name}/{file.stem}#{number}'
            if not texts or ident in known:
                continue
            row = dict(id=ident, model=result['model'], texts=texts)
            if 'case' in result:
                row.update(case=result['case'])
            else:
                row.update(photo=result['title'], artist=result['artist'], one_album=result['text'], read=[result['title_read'], result['artist_read']])
            rows.append(row)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')
    print(f'{len(rows)} saved answers')


class Rows:
    def __init__(self, status, body):
        self.status_code, self.ok, self.body, self.text, self.headers, self.content = status, status == 200, body, '', {}, b''

    def json(self):
        return self.body

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(str(self.status_code))


def answer(texts):
    """The saved replies in order. A round the first run did not have gets an empty plan."""
    waiting = list(texts)

    def post(url, **options):
        text = waiting.pop(0) if waiting else '{"searches": [], "clarification": "none"}'
        events = [dict(type='response.output_text.delta', delta=text), dict(type='response.completed', response=dict(status='completed', usage={}))]
        reply = Mock(ok=True, status_code=200, headers={})
        reply.json = lambda: dict(status='completed', output=[dict(content=[dict(type='output_text', text=text)])])
        reply.iter_lines = lambda **_: iter([('data: ' + json.dumps(event)).encode() for event in events])
        reply.__enter__ = lambda self: reply
        reply.__exit__ = lambda *_: False
        return reply
    return post


def judge(row, result):
    """What a program can decide. A person still judges fit, variety and whether a text is true."""
    from listening.discovery import APART
    counted = [card for card in result['cards'] if card.get('direction') not in APART]
    case, found = row['case'].split('@')[0], [f'error on screen: {text}' for text in result['errors']]
    if case in QUESTION:
        return found + [f'{len(result["cards"])} albums instead of a question'] * bool(result['cards'])
    for card in counted:
        text = f"{card['title']} / {card.get('matchedTrack') or ''}"
        credit = f"{card['artists']} {card.get('matchedArtists') or ''}"
        if case in OPUS and not re.search(OPUS[case], text, re.I):
            found.append(f'another work: {text}')
        if case in PERFORMER and PERFORMER[case] not in credit:
            found.append(f'another performer: {credit}')
        if case == 'new-large' and re.search('Mahler', text + credit):
            found.append(f'excluded composer: {text}')
    if len({card['id'] for card in counted}) < len(counted):
        found.append('the same album twice')
    cues = [card.get('listen') or '' for card in result['cards']] + [(result.get('comparison') or {}).get('listen') or '']
    # A piece in 〈 〉 may be called after an instrument.
    found += [f'an instrument in a cue: {cue}' for cue in dict.fromkeys(cues) if INSTRUMENT.search(re.sub('〈[^〉]*〉', '', cue))]
    if result['info'] and re.search('돋보이|빛나|매력|추천입니다', result['info'][0]):
        found.append(f"the AI's words on top: {result['info'][0]}")
    return found


STATE = {}


def ready(code, book, refuse):
    logging.disable(logging.WARNING)
    from qa_live_ai import HISTORY, load_cases
    albums = {}
    for key, body in book.items():
        if '/lookup{' in key and 'entity' not in (params := json.loads(key[key.index('{'):])):
            albums.update({(params.get('country'), str(row.get('collectionId'))): row for row in body.get('results') or []})
    STATE.update(albums=albums, qa=load_cases(Path(code)), history=HISTORY, book=book, refuse=refuse)


def replay(row):
    import streamlit
    from listening import music
    from listening.links import MusicError
    missing, tries = [], {}
    if 'photo' in row:
        with patch('requests.post', answer(row['texts'])):
            try:
                query = music.photo_clues('saved', row['model'], (b'x', 'image/jpeg'))['query']
                read = [music.contains_name(query, row['photo']), music.contains_name(query, row['artist'])]
                worse = [f'{name} no longer read' for name, before, after in zip(('title', 'artist'), row['read'], read) if before and not after]
                return dict(id=row['id'], model=row['model'], case='photo', read=read, one_album=row['one_album'], query=query, problems=worse, missing=[])
            except MusicError as error:
                return dict(id=row['id'], model=row['model'], case='photo', read=None, one_album=row['one_album'], query=str(error),
                            problems=['a readable album is refused'] if row['one_album'] and any(row['read']) else [], missing=[])

    def get(url, params=None, **options):
        if 'musicbrainz' in url:
            return Rows(200, dict(releases=[], recordings=[]))
        key = key_of(url, params)
        tries[key] = tries.get(key, 0) + 1
        if STATE['refuse'] and int(hashlib.md5(f"{key}{tries[key]}{row['id']}".encode()).hexdigest(), 16) % 10 < 3:
            return Rows(403, None)
        if key not in STATE['book'] and url.endswith('/lookup') and not params.keys() - {'id', 'country'}:
            # The same albums, asked for in another combination.
            known = [STATE['albums'].get((params.get('country'), ident)) for ident in params['id'].split(',')]
            if all(known):
                return Rows(200, dict(resultCount=len(known), results=known))
            missing.append([url, params])
            return Rows(403, None)  # An empty answer would say that these albums do not exist.
        if key not in STATE['book']:
            missing.append([url, params])
            return Rows(200, dict(resultCount=0, results=[]))
        return Rows(200, STATE['book'][key])
    case, history, enabled = STATE['history'].get(row['case'], (row['case'], None, False))
    streamlit.cache_resource.clear()
    with patch.dict(os.environ, OPENAI_API_KEY='saved', OPENAI_MODEL=row['model']), patch('requests.post', answer(row['texts'])), \
            patch('requests.get', get), patch('listening.music.remaining_discovery_time', lambda: 15.5 if len(row['texts']) > 1 else 10.5):
        result = STATE['qa'].run(case, True, history, enabled)
    cards = [f"{card.get('direction') or '-'} | {card['title']} | {card.get('matchedArtists') or card['artists']} | {card.get('matchedTrack') or ''}" for card in result['cards']]
    return dict(id=row['id'], model=row['model'], case=row['case'], counted=(result['diagnostics'] or {}).get('confirmed') or 0, cards=cards,
                top=result['info'], cues=sorted({card.get('listen') or card.get('listeningPoint') or '' for card in result['cards']}),
                blank=sum(not card.get('reason') for card in result['cards']), problems=judge(row, result), missing=missing)


def share(rows, book, code, refuse, path):
    ready(code, book, refuse)
    Path(path).write_text(json.dumps([replay(row) for row in rows]), encoding='utf-8')


def run(rows, book, code, refuse, jobs):
    # Streamlit's test runner replaces __main__, so a worker takes its whole share at once and answers in a file.
    with tempfile.TemporaryDirectory() as folder:
        workers = []
        for number in range(jobs):
            path = f'{folder}/{number}.json'
            workers.append((get_context('spawn').Process(target=share, args=(rows[number::jobs], book, code, refuse, path)), path))
            workers[-1][0].start()
        for worker, _ in workers:
            worker.join()
        if any(worker.exitcode for worker, _ in workers):
            raise SystemExit('A worker stopped before it was done')
        found = {r['id']: r for _, path in workers for r in json.loads(Path(path).read_text(encoding='utf-8'))}
    return [found[row['id']] for row in rows]


def fetch(folder, book, missing):
    """One lookup every three seconds: Apple asks for about 20 a minute. A refusal is tried again later."""
    waiting = list({key_of(*item): item for item in missing}.values())
    for attempt in range(4):
        left = []
        for url, params in waiting:
            try:
                reply = requests.get(url, params=params, timeout=15)
            except requests.RequestException:
                reply = None  # a dropped connection counts as a refusal, so the rows found so far are kept
            if reply is not None and reply.ok:
                body = reply.json()
                body['results'] = [{name: value for name, value in row.items() if not UNUSED.search(name)} for row in body.get('results') or []]
                book[key_of(url, params)] = body
            else:
                left.append([url, params])
            time.sleep(3)
        keep(folder, book)
        print(f'{len(waiting) - len(left)} looked up, {len(left)} refused', flush=True)
        waiting = left
        if not waiting:
            break
    return waiting


def report(results):
    for model in sorted({r['model'] for r in results}):
        runs = [r for r in results if r['model'] == model and r['case'] != 'photo']
        photos = [r for r in results if r['model'] == model and r['case'] == 'photo' and r['one_album']]
        albums = [r['counted'] for r in runs if r['case'].split('@')[0] not in QUESTION]
        wide = [r['counted'] for r in runs if r['case'].split('@')[0] not in QUESTION | FEWER]
        print(f"{model}: {len(runs)} requests, {sum(albums)} albums, under 6 in {sum(n < 6 for n in wide)} of {len(wide)} that should have 6 or more, none in {sum(not n for n in albums)} of {len(albums)}; "
              f"photos of one album {sum(bool(r['read']) and all(r['read']) for r in photos)} of {len(photos)} read")
    for r in results:
        for text in r['problems']:
            print(f"  ! {r['id']} {r['case']}: {text}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('set', type=Path)
    parser.add_argument('--code', type=Path, default=HERE, help='checkout of the app to test')
    parser.add_argument('--model', help='only this model\'s answers')
    parser.add_argument('--add', nargs='+', metavar='RESULTS')
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--accept', action='store_true')
    parser.add_argument('--refuse', action='store_true')
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    sys.path.insert(0, str(args.code.resolve()))
    if args.add:
        args.set.mkdir(parents=True, exist_ok=True)
        add(args.set, args.add)
        raise SystemExit
    rows, book = load(args.set)
    rows = [row for row in rows if args.model in (None, row['model'])]
    results = run(rows, book, str(args.code.resolve()), args.refuse, args.jobs)
    missing = [item for r in results for item in r['missing']]
    if args.fetch:
        for _ in range(3):  # An answer can lead to a further lookup.
            if not missing:
                break
            fetch(args.set, book, missing)
            results = run(rows, book, str(args.code.resolve()), args.refuse, args.jobs)
            missing = [item for r in results for item in r['missing']]
    if args.refuse:  # The app then says that some lookups failed, as it should.
        for r in results:
            r['problems'] = [text for text in r['problems'] if not text.startswith('error on screen: 검색의 일부')]
    report(results)
    print(f'{len(missing)} lookups have no saved rows' + (': use --fetch' if missing else ''))
    path, worse = args.set / 'baseline.json', any(r['problems'] for r in results)
    if args.refuse:
        raise SystemExit(worse)  # Fewer albums are expected here; wrong ones are not.
    if args.accept:
        path.write_text(json.dumps({r['id']: r for r in results}, ensure_ascii=False, indent=1), encoding='utf-8')
        print('baseline saved')
    elif path.exists():
        before = json.loads(path.read_text(encoding='utf-8'))
        changed = [r for r in results if before.get(r['id']) != r]
        for r in changed:
            old = before.get(r['id'], {})
            print(f"  changed {r['id']} {r['case']}: {old.get('counted', old.get('read'))} -> {r.get('counted', r.get('read'))}")
            for mark, ours, theirs in (('-', old, r), ('+', r, old)):
                for name in ('cards', 'cues', 'top'):
                    for line in ours.get(name) or []:
                        if line not in (theirs.get(name) or []):
                            print('     ', mark, line[:160])
        print(f'{len(changed)} of {len(results)} answers give another result than the baseline')
        worse = worse or bool(changed)
    raise SystemExit(worse)
