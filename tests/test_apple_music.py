"""Synthetic responses in the shape of Apple's documentation. No live Apple Music call."""
import unittest
from unittest.mock import Mock, patch

import requests

from listening.apple_music import AppleMusic, developer_token
from listening.candidates import Candidate
from listening.links import MusicError
from listening.music import work_recordings
from scripts import qa_apple_music

ART = {'url': 'https://is1-ssl.mzstatic.com/image/{w}x{h}bb.jpg'}


def song(ident, album, **fields):
    return dict(id=str(ident), type='songs', attributes=dict(dict(
        name='Symphony No. 2 in C Minor "Resurrection": I. Allegro maestoso', artistName='Example Orchestra & A. Conductor',
        albumName='Symphony No. 2', composerName='Gustav Mahler', releaseDate='1988-01-01', artwork=ART,
        url=f'https://music.apple.com/us/album/symphony-no-2/{album}?i={ident}'), **fields))


def release(ident, **fields):
    return dict(id=str(ident), type='albums', attributes=dict(dict(
        name='Mahler: Symphony No. 2', artistName='Example Orchestra', releaseDate='1988-01-01', trackCount=5,
        artwork=ART, recordLabel='Example Label', upc='0001'), **fields))


def reply(body, status=200):
    response = Mock(status_code=status, headers={})
    response.json.return_value = body
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError()
    return response


def songs(*rows):
    return reply({'results': {'songs': {'data': list(rows)}}})


@patch('requests.get')
class AppleMusicTests(unittest.TestCase):
    def setUp(self):
        self.client = AppleMusic('synthetic-token')

    def find(self, aliases=('Symphony No. 2', 'Resurrection'), artist='A. Conductor', composer='Mahler'):
        return work_recordings('Mahler Resurrection', artist, list(aliases), composer,
                               search=self.client.search, metadata=self.client.metadata)

    def test_verified_album_carries_work_isrc_label_and_the_itunes_identity(self, get):
        get.side_effect = [songs(song(11, 101, isrc='us-abc-88-00001', workName='Symphony No. 2',
                                      movementName='Allegro maestoso', movementNumber=1)),
                           reply({'data': [release(101)]})]
        album, = self.find()
        self.assertEqual((album['id'], album['recordingId'], album['label'], album['movementNumber']),
                         ('itunes-us-101', 'isrc:USABC8800001', 'Example Label', 1))
        self.assertEqual(album['artists'], 'Example Orchestra')
        self.assertEqual(album['matchedArtists'], 'Example Orchestra & A. Conductor')
        self.assertTrue(album['artwork'].endswith('600x600bb.jpg'))
        card = Candidate.catalogue(album, '2026-12-25T00:00:00Z')
        self.assertEqual((card.recording_id, card.evidence, card.session), ('isrc:USABC8800001', 'track', ''))
        call = get.call_args_list[0]
        self.assertEqual(call.args[0], 'https://api.music.apple.com/v1/catalog/us/search')
        self.assertEqual(call.kwargs['params']['limit'], 25)
        self.assertEqual(call.kwargs['headers'], {'Authorization': 'Bearer synthetic-token'})

    def test_work_name_finds_a_track_whose_title_is_only_the_movement(self, get):
        bare = dict(name='I. Allegro maestoso', albumName='Complete Edition')
        get.side_effect = [songs(song(11, 101, workName='Symphony No. 2 in C Minor', **bare)),
                           reply({'data': [release(101)]})]
        self.assertEqual(self.find()[0]['matchedTrack'], 'Symphony No. 2 in C Minor: I. Allegro maestoso')
        get.side_effect = lambda *a, **k: songs(song(11, 101, **bare))
        self.assertEqual(self.find(), [])

    def test_wrong_composer_work_or_performer_is_still_rejected(self, get):
        rows = [song(1, 101, composerName='Johannes Brahms', albumName='Symphonies'),
                song(2, 102, name='Symphony No. 4: I.', workName='Symphony No. 4'),
                song(3, 103, artistName='Other Orchestra')]
        get.side_effect = lambda *a, **k: songs(*rows)
        self.assertEqual(self.find(), [])

    def test_missing_optional_fields_stay_missing(self, get):
        get.side_effect = [songs(song(11, 101)), reply({'data': [release(101, recordLabel=None, upc=None)]})]
        album, = self.find()
        for field in ('recordingId', 'workName', 'movementName', 'label', 'upc'):
            self.assertNotIn(field, album)
        self.assertEqual(Candidate.catalogue(album).recording_id, '')

    def test_empty_results_and_songs_without_an_album_link(self, get):
        get.side_effect = [reply({'results': {}}), songs(song(11, 101, url='https://music.apple.com/us/song/11'))]
        self.assertEqual(self.client.search('nothing', 'song'), [])
        self.assertIsNone(self.client.search('unlinked', 'song')[0]['collectionId'])

    def test_storefront_equivalents_distinguish_listed_from_absent(self, get):
        get.return_value = reply({'data': [], 'meta': {'filters': {'equivalents': {'11': [{'id': '911'}]}}}})
        self.assertEqual(self.client.storefront_songs(['11', '12', '11']), {'11': ['911'], '12': []})
        self.assertEqual(get.call_args.args[0], 'https://api.music.apple.com/v1/catalog/kr/songs')
        self.assertEqual(get.call_args.kwargs['params'], {'filter[equivalents]': '11,12'})

    def test_failures_are_reported_without_the_token(self, get):
        for answer in (reply({}, 401), reply({}, 429), reply({}, 500), reply([]), requests.Timeout('synthetic-token')):
            get.side_effect = [answer]
            with self.assertRaises(MusicError) as caught:
                self.client.search('query', 'song')
            self.assertNotIn('synthetic-token', str(caught.exception))
            self.assertIsNone(caught.exception.__cause__)

    def test_no_token_means_no_request_and_itunes_still_answers(self, get):
        with patch.dict('os.environ', {'APPLE_MUSIC_DEVELOPER_TOKEN': ''}):
            self.assertEqual(developer_token(), '')
        with self.assertRaises(MusicError):
            AppleMusic('').search('query', 'song')
        get.assert_not_called()
        row = dict(kind='song', trackName='Symphony No. 2: I.', artistName='A. Conductor', collectionId=7,
                   collectionName='Mahler', composerName='Mahler')
        get.side_effect = [reply({'results': [row]}),
                           reply({'results': [dict(row, collectionType='Album')]})]
        album, = work_recordings('Mahler', 'A. Conductor', ['Symphony No. 2'], 'Mahler')
        self.assertEqual(album['id'], 'itunes-us-7')
        self.assertTrue(all('itunes.apple.com' in call.args[0] for call in get.call_args_list))

    def test_comparison_reports_counts_not_titles(self, get):
        def answer(url, **kwargs):
            if 'itunes' in url:
                return reply({'results': []})
            if url.endswith('/search'):
                return songs(song(11, 101, isrc='USABC8800001'), song(12, 102, isrc='USABC8800001'))
            if url.endswith('/albums'):
                return reply({'data': [release(101), release(102)]})
            return reply({'meta': {'filters': {'equivalents': {'11': [{'id': '911'}]}}}})
        get.side_effect = answer
        row = qa_apple_music.compare(('Mahler', 'Mahler Resurrection', ['Symphony No. 2'], 'A. Conductor'), self.client)
        self.assertEqual((row['only_apple_music'], row['distinct_isrc'], row['listed_in_korea']), (2, 1, 1))
        self.assertEqual(row['filled']['workName'], 0)


class TokenTests(unittest.TestCase):
    def test_token_has_the_claims_apple_requires(self):
        try:
            import jwt
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
        except ImportError:
            self.skipTest('PyJWT[crypto] is a local tool, not an app requirement')
        from scripts.apple_music_token import make_token
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        token = make_token(pem, 'KEY1234567', 'TEAM123456')
        self.assertEqual(jwt.get_unverified_header(token)['kid'], 'KEY1234567')
        claims = jwt.decode(token, key.public_key(), algorithms=['ES256'])
        self.assertEqual(claims['iss'], 'TEAM123456')
        self.assertLessEqual(claims['exp'] - claims['iat'], 15_777_000)
        with self.assertRaises(ValueError):
            make_token(pem, 'KEY1234567', 'TEAM123456', days=183)


if __name__ == '__main__':
    unittest.main()
