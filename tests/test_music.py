import json
import unittest

import requests
from unittest.mock import Mock, patch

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
    @patch('listening.music.collection_metadata', new=lambda rows: list(rows.values()))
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
    @patch('listening.music.collection_metadata', new=lambda rows: list(rows.values()))
    def test_retry_uses_composer_and_nickname_but_verifies_work_number(self, lookup):
        base = {'kind': 'song', 'artistName': 'Herbert von Karajan', 'collectionName': 'Mozart: Orchestral works'}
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

    def test_guest_credit_does_not_outrank_the_requested_group(self):
        lookup = lambda *_: [{'title':'Night', 'artists':'A Singer & Leader'},
                             {'title':'Night (Live)', 'artists':'Leader Trio'}]
        self.assertEqual(discover_album('Night', 'Leader', lookup)[0]['artists'], 'Leader Trio')

    @patch('listening.music.apple_search')
    def test_wrong_composer_is_excluded_even_when_symphony_number_matches(self, lookup):
        lookup.return_value = [{'kind':'song','trackName':'Symphony No. 2: I. Allegro',
                                'collectionName':'Brahms: Symphonies','artistName':'Example Orchestra','collectionId':1}]
        self.assertFalse(work_recordings('Mahler 2','Example Orchestra',['Symphony No. 2'],'Mahler'))

    @patch('requests.get')
    def test_catalogue_timeout_and_invalid_response_recover_on_retry(self, get):
        import requests
        from unittest.mock import Mock
        from listening.music import apple_albums, MusicError
        get.side_effect = [requests.Timeout(), Mock(json=lambda:None), Mock(json=lambda:{'results':[]})]
        for _ in range(2):
            with self.assertRaises(MusicError):
                apple_albums('synthetic')
        self.assertEqual(apple_albums('synthetic'), [])

    @patch('requests.get')
    def test_album_and_track_credits_are_independently_preserved(self, get):
        from listening.music import collection_metadata
        get.return_value.json.return_value = {'results':[dict(collectionId=3,collectionType='Album',
            collectionName='Two Symphonies',artistName='First Orchestra & Second Orchestra')]}
        rows = collection_metadata({'itunes-us-3':dict(matchedTrack='Second Symphony',matchedArtists='Second Orchestra')})
        self.assertEqual(rows[0]['artists'],'First Orchestra & Second Orchestra')
        self.assertEqual(rows[0]['matchedArtists'],'Second Orchestra')


class DiscoveryQualityTests(unittest.TestCase):
    def test_broad_variety_and_intentional_artist_focus(self):
        from listening.music import broad_discovery, performer_key, varied_searches
        searches = [
            dict(term='Mahler 2', artist='Leonard Bernstein'),
            dict(term='Mahler 5', artist='Leonard Bernstein'),
            dict(term='Bruckner 8', artist='Other Conductor'),
        ]
        self.assertTrue(broad_discovery('대편성 현악과 타악의 음향을 듣고 싶어요', {'searches': searches}))
        self.assertFalse(broad_discovery('Karajan 여러 시기 녹음을 비교', {'scope': 'artist_focus', 'searches': searches}))
        self.assertEqual(varied_searches(searches, True), [searches[0], searches[2], searches[1]])
        self.assertEqual(performer_key('New York Philharmonic & Leonard Bernstein'),
                         performer_key('Leonard Bernstein & New York Philharmonic'))

    def test_no_unsupported_sound_verdict_and_exact_evidence_only(self):
        from listening.music import listening_cue, recording_evidence
        self.assertEqual(listening_cue('현악기 각 음이 명확하게 들리며 타격감과 잔향이 잘 표현됩니다.'), '')
        self.assertEqual(listening_cue('타악기와 잔향을 비교하세요.'), '')
        cue = '1악장 총주 직후 현악 선율이 이어지는 지점을 들어 보세요.'
        self.assertEqual(listening_cue(cue), cue)
        self.assertIsNone(recording_evidence({'id': 'itunes-us-1707376711'}))
        data = recording_evidence({'id': 'itunes-us-1452544181'})
        self.assertTrue(data['sources'])
        self.assertIn('말러', data['work'])

    @patch('requests.get')
    def test_interactive_brainz_failure_is_not_retried_across_candidates(self, get):
        import requests
        from listening.music import brainz_albums, discovery_budget, MusicError
        get.side_effect = requests.Timeout()
        with discovery_budget():
            for q in ('wanted1', 'wanted2'):
                with self.assertRaises(MusicError):
                    brainz_albums(q)
        self.assertEqual(get.call_count, 1)
        self.assertLessEqual(get.call_args.kwargs['timeout'], 5)

    @patch('listening.music.time.sleep')
    @patch('requests.get')
    def test_a_busy_brainz_is_asked_once_more_at_its_allowed_pace(self, get, sleep):
        from listening import music
        busy, ready = Mock(status_code=503, headers={}), Mock(status_code=200, headers={})
        ready.json.return_value = {'releases': []}
        for seconds, replies, calls in ((30, [busy, ready], 2), (8, [busy], 1)):
            get.reset_mock(); sleep.reset_mock()
            get.side_effect = replies
            busy.raise_for_status.side_effect = requests.HTTPError()
            with self.subTest(seconds=seconds), music.discovery_budget(seconds) as events, patch('listening.music._brainz_last', 0.0):
                if calls == 1:
                    self.assertRaises(music.MusicError, music.brainz_albums, 'x')
                else:
                    self.assertEqual([], music.brainz_albums('x'))
                    self.assertGreater(sleep.call_args_list[0].args[0] + sleep.call_args_list[-1].args[0], 1)
            self.assertEqual(calls, get.call_count)
            self.assertEqual(503, events[0]['status'])

    @patch('requests.get')
    def test_expired_budget_does_not_start_another_catalogue_request(self, get):
        from listening.music import apple_albums, discovery_budget, MusicError
        with discovery_budget(seconds=0):
            with self.assertRaises(MusicError):
                apple_albums('another search')
        get.assert_not_called()

    def test_editorial_hints_share_only_catalogue_metadata_not_reviews(self):
        from listening.music import editorial_reference_hints
        hints = editorial_reference_hints('대편성 관현악 타격감과 잔향', '클래식', [])
        self.assertTrue(hints)
        self.assertTrue(all(set(h)=={'option','work','album','artists'} and '교향곡' in h['work'] for h in hints))
        self.assertEqual(editorial_reference_hints('늦은 밤 재즈', '재즈', []), [])

    def test_broad_orchestral_sound_fallback_is_dated_and_work_diverse(self):
        from listening.music import broad_editorial_fallback
        direction = '대편성 관현악에서 총주의 현악과 타악기의 타격감과 잔향이 듣고 싶어요.'
        plan = dict(scope='discovery', searches=[dict(term='one',artist='A')])
        cards = broad_editorial_fallback(direction,'클래식',[],plan)
        self.assertGreaterEqual(len(cards),3)
        self.assertNotEqual(cards[0]['referenceWork'], cards[1]['referenceWork'])
        self.assertTrue(all(a['referenceOnly'] and a['catalogueCheckedAt'] and a['recordingEvidence']['sources'] for a in cards))
        self.assertEqual(broad_editorial_fallback('말러는 제외하고 관현악 타격감','클래식',[],plan),[])
        self.assertEqual(broad_editorial_fallback(direction,'재즈',[],plan),[])
        self.assertEqual(broad_editorial_fallback(direction,'클래식',[],dict(scope='work_comparison',searches=plan['searches'])),[])

    @patch('requests.post')
    def test_reasoning_is_set_only_for_models_that_need_it(self, post):
        from listening.music import photo_clues, plan_searches
        post.return_value.ok = True
        def reply(value):
            post.return_value.json.return_value = {'output': [{'content': [{'type': 'output_text', 'text': json.dumps(value)}]}]}
        def sent():
            return post.call_args.kwargs['json']
        for model, reasoning in (('gpt-4.1-mini', None), ('gpt-6-luna', {'effort': 'none'})):
            reply(dict(scope='discovery', searches=[dict(term='Kind of Blue', artist='Miles Davis')]))
            plan_searches('test', model, '재즈 음반', '재즈', [], [])
            self.assertEqual((model, reasoning), (sent()['model'], sent().get('reasoning')))
            reply(dict(query='Kind of Blue Miles Davis', clues=''))
            photo_clues('test', model, (b'image', 'image/jpeg'))
            self.assertEqual((model, reasoning), (sent()['model'], sent().get('reasoning')))
            self.assertEqual('input_image', sent()['input'][1]['content'][1]['type'])

    @patch('listening.music.ai_json')
    def test_editorial_option_uses_number_title_and_credit_not_ai_url(self, planner):
        from listening.music import editorial_reference_hints, plan_searches
        direction='대편성 관현악 잔향과 타격감'
        hint=editorial_reference_hints(direction,'클래식',[])[0]
        search=dict(term=hint['album'],albumTitle=hint['album'],artist=hint['artists'],editorialOption=hint['option'],url='https://not-a-provider.example')
        planner.return_value=dict(scope='discovery',searches=[search])
        plan=plan_searches('test','test',direction,'클래식',[],[])
        candidate=plan['searches'][0]['editorialReference']
        self.assertTrue(candidate['url'].startswith('https://music.apple.com/'))
        self.assertTrue(candidate['referenceOnly'])
        self.assertNotIn('sound',planner.call_args.args[3]['editorialReferenceHints'][0])
        planner.return_value=dict(scope='discovery',searches=[dict(search,artist='Different Artist')])
        plan=plan_searches('test','test',direction,'클래식',[],[])
        self.assertNotIn('editorialReference',plan['searches'][0])

    def test_display_credit_removed_only_if_it_matches_proposed_artist(self):
        from listening.music import discover_album
        from unittest.mock import Mock
        lookup = Mock(return_value=[dict(title='Pictures', artists='Example Orchestra')])
        self.assertTrue(discover_album('Pictures — Example Orchestra','Example Orchestra',lookup))
        lookup.assert_called_once_with('Pictures Example Orchestra','Apple Music')
        self.assertFalse(discover_album('Pictures — Another Work','Example Orchestra',lookup))

    def test_broad_comparison_prefers_new_work_as_well_as_new_credit(self):
        from listening.music import varied_searches
        leads = [dict(artist=a, term=w, composer='Example', workAliases=[w])
                 for a, w in [('First', 'Alpha'), ('Second', 'Alpha'), ('Third', 'Beta')]]
        self.assertEqual(varied_searches(leads, True), [leads[0], leads[2], leads[1]])
        self.assertEqual(varied_searches(leads, False), leads)

    def test_multilingual_catalogue_credit_and_recording_scope(self):
        from listening.music import catalogue_credit, work_keys, classical_work
        for name, expected in [('길버트 카플란', 'Gilbert Kaplan'), ('카를로스 클라이버', 'Carlos Kleiber'),
                               ('이반 피셔', 'Iván Fischer')]:
            self.assertEqual(catalogue_credit(dict(artist=name)),expected)
        self.assertEqual(catalogue_credit(dict(artist='다른 지휘자',catalogueArtist='Another Conductor')), 'Another Conductor')
        self.assertEqual(classical_work(dict(term='Mahler: Symphony No. 2')), ('Mahler',['Symphony No. 2']))
        self.assertTrue(work_keys('Stravinsky',['Firebird']) & work_keys('Stravinsky',["L’Oiseau de feu Suite"]))
        self.assertFalse(work_keys('Mahler',['Symphony No. 2']) & work_keys('Beethoven',['Symphony No. 2']))

    @patch('requests.get')
    def test_provider_outage_not_an_empty_search(self, get):
        import requests
        from listening.music import brainz_albums, discovery_budget, MusicError
        get.return_value.status_code = 503
        get.return_value.raise_for_status.side_effect = requests.HTTPError()
        with discovery_budget(), self.assertRaisesRegex(MusicError,'503'):
            brainz_albums('Test Album')

    @patch('requests.get')
    def test_listening_example_needs_release_id_and_full_performer_credit(self, get):
        from listening.music import release_track, track_experiment
        row = dict(kind='song', collectionId=42, trackName='Suite: Finale', artistName='Example Orchestra')
        get.return_value.json.return_value={'results':[dict(row, collectionId=1), dict(row, artistName='Other Orchestra'),row]}
        data = release_track({'id':'itunes-us-42'},'Example Orchestra')
        self.assertEqual(data['matchedTrack'],row['trackName'])
        self.assertIn(row['trackName'],track_experiment(data['matchedTrack']))
