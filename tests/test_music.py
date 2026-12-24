import json
import unittest
from unittest.mock import patch

from listening.music import discover_album, plan_searches, recording_options, work_recordings


class RecommendationRequestTests(unittest.TestCase):
    @patch('requests.post')
    def test_json_mode_instruction_is_in_messages_for_plain_music_query(self, post):
        direction = '모차르트 주피터 교향곡 중 오디오파일이 선호하는 음반'
        search = {'term': 'Mozart Jupiter', 'artist': 'Charles Mackerras',
                  'reason': '녹음 비교', 'basisIds': []}
        plan = {'summary': '주피터 교향곡', 'searches': [search]}
        post.return_value.json.return_value = {
            'output': [{'content': [{'type': 'output_text', 'text': json.dumps(plan)}]}]
        }

        self.assertEqual(plan_searches('test', 'gpt-4.1-mini', direction, '', [], []), plan)
        body = post.call_args.kwargs['json']
        self.assertEqual(body['text']['format']['type'], 'json_object')
        self.assertEqual([item['role'] for item in body['input']], ['developer', 'user'])
        self.assertIn('JSON', body['input'][0]['content'])
        user_text = body['input'][1]['content'][0]['text']
        self.assertEqual(json.loads(user_text)['direction'], direction)

    @patch('listening.music.apple_search')
    def test_match_tracks_before_grouping_by_recording(self, lookup):
        common = {'kind': 'song', 'artistName': 'Scottish Chamber Orchestra & Sir Charles Mackerras',
                  'collectionName': 'Mozart: Symphonies Nos. 38-41', 'collectionId': 123}
        lookup.return_value = [dict(common, trackName='Symphony No. 38, K. 504'),
                               dict(common, trackName='K. 5510', collectionId=456),
                               dict(common, trackName='Jupiter', artistName='Different conductor', collectionId=999),
                               dict(common, trackName='K. 551: I. Allegro'),
                               dict(common, trackName='Symphony No. 41: IV. Finale')]
        albums = work_recordings('Mozart Jupiter', 'Charles Mackerras', ['K551', 'Symphony No. 41'])
        lookup.assert_called_once_with('Mozart Jupiter Charles Mackerras', 'song')
        self.assertEqual([(a['id'], a['matchedTrack']) for a in albums], [('itunes-us-123', 'K. 551: I. Allegro')])

    def test_seen_recording_is_not_offered_to_the_planner_again(self):
        options = recording_options('모차르트 주피터', ['1535767041'])
        self.assertEqual(len(options), 2)
        self.assertNotIn('itunes-us-1535767041', [a['id'] for a in options])
        self.assertEqual(recording_options('Bach Goldberg', []), [])

    @patch('listening.music.apple_search')
    def test_retry_uses_composer_and_nickname_but_verifies_work_number(self, lookup):
        base = {'kind': 'song', 'artistName': 'Herbert von Karajan', 'collectionName': 'Orchestral works'}
        lookup.side_effect = [[dict(base, collectionId=1, trackName='Requiem, K. 626')],
                              [dict(base, collectionId=2, trackName='Jupiter, the Bringer of Jollity'),
                               dict(base, collectionId=3, trackName='Symphony No. 41, K. 551: IV. Finale')]]
        albums = work_recordings('Mozart K 551', 'Herbert von Karajan', ['Jupiter', 'K 551'], 'Mozart')
        self.assertEqual([a['id'] for a in albums], ['itunes-us-3'])
        self.assertEqual(lookup.call_args.args, ('Mozart Jupiter Herbert von Karajan', 'song'))

    def test_album_discovery_rejects_wrong_title_or_credit_and_tries_second_catalogue(self):
        def lookup(query, provider):
            if provider == 'Apple Music':
                return [{'title': 'Other album', 'artists': 'Expected Artist'},
                        {'title': 'Expected Album', 'artists': 'Other artist'}]
            return [{'title': 'Expected Album (Deluxe)', 'artists': 'Expected Artist'}]
        rows = discover_album('Expected Album', 'Expected Artist', lookup)
        self.assertEqual([row['title'] for row in rows], ['Expected Album (Deluxe)'])
