"""Compare iTunes and the Apple Music API on the same fixed leads. No AI call, nothing saved.

    APPLE_MUSIC_DEVELOPER_TOKEN=... python -m scripts.qa_apple_music

Prints counts and field coverage only. It does not judge recommendation quality."""
import json
import time

from listening.apple_music import AppleMusic, developer_token
from listening.links import MusicError
from listening.music import work_recordings

LEADS = [
    ('Mahler', 'Mahler Resurrection', ['Symphony No. 2', 'Resurrection'], 'Leonard Bernstein'),
    ('Mahler', 'Mahler Resurrection', ['Symphony No. 2', 'Resurrection'], 'Claudio Abbado'),
    ('Beethoven', 'Beethoven Symphony No. 9', ['Symphony No. 9', 'Choral'], 'Herbert von Karajan'),
    ('Beethoven', 'Beethoven Symphony No. 4', ['Symphony No. 4'], 'Carlos Kleiber'),
    ('Beethoven', 'Beethoven Moonlight', ['Op. 27 No. 2', 'Piano Sonata No. 14'], 'Wilhelm Kempff'),
    ('Mozart', 'Mozart Jupiter', ['K 551', 'Symphony No. 41'], 'Charles Mackerras'),
    ('Stravinsky', 'Stravinsky Firebird', ['Firebird'], 'Georg Solti'),
    ('Bach', 'Bach Cello Suite No. 1', ['Cello Suite No. 1', 'BWV 1007'], 'Pierre Fournier'),
]
FIELDS = ('recordingId', 'workName', 'movementName', 'composerName', 'label')


def compare(lead, client):
    composer, term, aliases, artist = lead
    row = dict(work=term, artist=artist)
    found = {}
    for name, options in (('itunes', {}), ('apple_music', dict(search=client.search, metadata=client.metadata))):
        started = time.monotonic()
        try:
            found[name] = {a['id']: a for a in work_recordings(term, artist, aliases, composer, **options)}
            row[name] = dict(albums=len(found[name]), seconds=round(time.monotonic() - started, 2))
        except MusicError as error:
            row[name] = dict(error=str(error))
    if len(found) == 2:
        row['only_itunes'] = len(found['itunes'].keys() - found['apple_music'].keys())
        row['only_apple_music'] = len(found['apple_music'].keys() - found['itunes'].keys())
    albums = list(found.get('apple_music', {}).values())
    if albums:
        row['filled'] = {field: sum(bool(a.get(field)) for a in albums) for field in FIELDS}
        codes = [a['recordingId'] for a in albums if a.get('recordingId')]
        row['distinct_isrc'] = len(set(codes))
        try:
            korea = client.storefront_songs([a['appleSongId'] for a in albums if a.get('appleSongId')])
            row['listed_in_korea'] = sum(bool(ids) for ids in korea.values())
        except MusicError as error:
            row['korea_error'] = str(error)
    return row


if __name__ == '__main__':
    token = developer_token()
    if not token:
        raise SystemExit('APPLE_MUSIC_DEVELOPER_TOKEN is not set. See scripts/apple_music_token.py.')
    for lead in LEADS:
        print(json.dumps(compare(lead, AppleMusic(token)), ensure_ascii=False), flush=True)
        time.sleep(6)  # iTunes allows about 20 calls a minute.
