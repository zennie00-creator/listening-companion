"""Apple Music API catalogue reads. Off unless a developer token is configured.

search() and metadata() can replace the iTunes calls in music.work_recordings. They
add what iTunes lacks: work and movement names, ISRC, label, UPC and the listing in
another storefront. Apple marks all of these optional, so a missing value stays missing.

An equal ISRC means the same recording. Different ISRCs do not prove two performances:
a reissue or remaster can receive a new code.

Terms: Apple's program agreement (3.3.6 D) limits this API to uses that support a
listener's Apple Music subscription. Do not connect it to recommendations before the
owner has accepted that condition."""
import re
from urllib.parse import urlsplit

from .experience import album_identity
from .identity import normalize
from .links import MusicError
from .music import catalogue_get, discovery_event, discovery_timeout

API = 'https://api.music.apple.com/v1/catalog/'
SEARCH_LIMIT = 25  # Apple's maximum
ALBUM_LIMIT = 100
EQUIVALENT_LIMIT = 300


def developer_token():
    from .auth import setting
    return str(setting('APPLE_MUSIC_DEVELOPER_TOKEN') or '').strip()


def _get(token, path, params):
    import requests
    if not token:
        raise MusicError('Apple Music API 토큰이 설정되지 않았습니다.')
    try:
        response = catalogue_get(API + path, params=params, headers={'Authorization': 'Bearer ' + token},
                                 timeout=discovery_timeout(15, 6))
        if response.status_code in (401, 403):
            raise MusicError('Apple Music API가 토큰을 거부했습니다. 만료일과 키 상태를 확인해 주세요.')
        if response.status_code == 429:
            raise MusicError('Apple Music API 요청 한도를 넘었습니다. 잠시 후 다시 시도해 주세요.')
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError):
        raise MusicError('Apple Music API에 연결하지 못했습니다.') from None
    if not isinstance(body, dict):
        raise MusicError('Apple Music API 응답을 읽지 못했습니다.')
    return body


def _resources(rows):
    return [(str(row.get('id', '')), row['attributes']) for row in rows or []
            if isinstance(row, dict) and isinstance(row.get('attributes'), dict)]


def _album_id(url):
    """A song names its album only in the sharing URL: /us/album/<name>/<album>?i=<song>."""
    found = re.search(r'/album/(?:[^/]+/)?(\d+)$', urlsplit(url or '').path)
    return int(found[1]) if found else None


def _artwork(attributes):
    url = (attributes.get('artwork') or {}).get('url') or ''
    return url.replace('{w}x{h}', '100x100')


def song_row(ident, song):
    """One song in iTunes field names. The work name joins the title only if absent there."""
    title, work = song.get('name') or '', song.get('workName') or ''
    if work and normalize(work) not in normalize(title):
        title = f'{work}: {title}'
    isrc = re.sub('[^A-Z0-9]', '', (song.get('isrc') or '').upper())
    evidence = dict(appleSongId=ident, recordingId='isrc:' + isrc if isrc else '', workName=work,
                    movementName=song.get('movementName') or '', movementNumber=song.get('movementNumber'),
                    composerName=song.get('composerName') or '')
    return dict(kind='song', trackName=title, artistName=song.get('artistName') or '',
                collectionId=_album_id(song.get('url')), collectionName=song.get('albumName') or '',
                composerName=evidence['composerName'], releaseDate=song.get('releaseDate') or '',
                artworkUrl100=_artwork(song), evidence={k: v for k, v in evidence.items() if v})


def album_row(ident, album):
    return dict(wrapperType='collection', collectionType='Album', collectionId=int(ident) if ident.isdecimal() else None,
                collectionName=album.get('name') or '', artistName=album.get('artistName') or '',
                releaseDate=album.get('releaseDate') or '', trackCount=album.get('trackCount'),
                artworkUrl100=_artwork(album),
                evidence={k: v for k, v in dict(label=album.get('recordLabel'), upc=album.get('upc')).items() if v})


class AppleMusic:
    """US catalogue, so release IDs match the iTunes ones already stored in notes."""

    def __init__(self, token):
        self._token = token

    def search(self, query, entity):
        kind, build = ('songs', song_row) if entity == 'song' else ('albums', album_row)
        body = _get(self._token, 'us/search', {'term': query[:160], 'types': kind, 'limit': SEARCH_LIMIT})
        # Apple omits a type that has no results.
        found = ((body.get('results') or {}).get(kind) or {}).get('data')
        rows = [build(ident, attributes) for ident, attributes in _resources(found)]
        discovery_event('Apple Music rows', count=len(rows))
        return rows

    def metadata(self, albums):
        """Release credits, label and UPC, independent of the matched track's credits."""
        from .music import apple_collection
        ids = [album_identity(key) for key in albums][:ALBUM_LIMIT]
        body = _get(self._token, 'us/albums', {'ids': ','.join(ids)})
        verified = {}
        for ident, attributes in _resources(body.get('data')):
            row = album_row(ident, attributes)
            album = apple_collection(row)
            if album and album['id'] in albums:
                verified[album['id']] = dict(albums[album['id']], **album, **row['evidence'])
        return [verified[key] for key in albums if key in verified]

    def storefront_songs(self, song_ids, storefront='kr'):
        """Map US song IDs to the IDs Apple calls equivalent in another storefront.

        [] means Apple returned none. A listed song may still not be playable."""
        song_ids = list(dict.fromkeys(song_ids))[:EQUIVALENT_LIMIT]
        if not song_ids:
            return {}
        body = _get(self._token, storefront + '/songs', {'filter[equivalents]': ','.join(song_ids)})
        found = ((body.get('meta') or {}).get('filters') or {}).get('equivalents') or {}
        return {ident: [str(row['id']) for row in found.get(ident) or [] if row.get('id')] for ident in song_ids}
