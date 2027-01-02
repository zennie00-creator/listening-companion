import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from listening.music import CatalogueRefused, MusicError, recording_options
from listening.store import Store


@unittest.skipUnless(importlib.util.find_spec('streamlit'), 'requires Streamlit')
class DiscoveryFlow(unittest.TestCase):
    def setUp(self):
        import streamlit
        from streamlit.testing.v1 import AppTest
        streamlit.cache_resource.clear()  # The app's limit on lookups counts across tests otherwise.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        url = 'sqlite:///' + temp.name + '/qa.db'
        env = patch.dict(os.environ, dict(DATABASE_URL=url, LC_DEPLOYMENT_MODE='local',
                             STORAGE_BACKEND='postgres', OPENAI_API_KEY='fixture'))
        env.start()
        self.addCleanup(env.stop)
        self.store = Store(url)
        self.start = lambda: AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'streamlit_app.py'), default_timeout=30).run()

    def submit(self, app, text, genre):
        next(w for w in app.text_area if w.label == '오늘 듣고 싶은 음악').set_value(text)
        next(w for w in app.text_input if w.label.startswith('듣고 싶은 장르')).set_value(genre)
        next(w for w in app.button if w.label == '나를 위한 음반 발견하기').click().run()
        self.assertFalse(app.exception)

    def test_profiles_only_reach_planner_when_enabled(self):
        note = self.store.save('note', dict(content='합성 취향'))
        for preference in ('대편성 총주·잔향·현악 선명도 선호', '실내악적 규모·친밀하고 부드러운 음악 선호'):
            note = self.store.save('note', dict(note, sonicNotes=preference), note['revision'])
            for enabled in (True, False):
                app = self.start()
                next(w for w in app.checkbox if w.label.startswith('내 감상')).set_value(enabled)
                with patch('listening.music.ai_json', return_value={'clarification':'어떤 곡을 들을까요?', 'searches':[]}) as planner:
                    self.submit(app, '오늘은 몰랐던 관현악 명반을 발견하고 싶어.', '클래식')
                payload=planner.call_args.args[3]
                self.assertEqual(preference in json.dumps(payload,ensure_ascii=False), enabled)
                if not enabled:
                    self.assertEqual(payload['notes'], [])

    def test_card_to_saved_note_reconnect_and_revision(self):
        app=self.start()
        data=recording_options('Mozart Jupiter',[])[0]
        original=self.store.save('note',dict(content='기존 합성 원문'))
        with patch('listening.music.ai_json',return_value={'searches':[dict(term='Jupiter', artist='Mackerras',option=1)]}):
            self.submit(app,'Mozart Jupiter album recommended by audiophiles','클래식')
        app.button(key='pick_recommend_'+data['id']).click().run()
        content='총주 뒤에 남는 잔향과 현악 선율을 따로 들었다.\n'*100
        next(w for w in app.text_area if w.label=='감상').set_value(content)
        next(w for w in app.button if w.label=='감상 저장하기').click().run()
        saved=next(n for n in self.store.list('note') if n.get('albumId'))
        reopened=self.start()
        reopened.button(key='edit_'+saved['id']).click().run()
        dialog=reopened.get('dialog')[0]
        field=next(w for w in dialog.text_area if w.label=='감상')
        self.assertEqual(field.value,content)
        field.set_value(content+'두 번째 감상')
        next(w for w in dialog.button if w.label=='보완 내용 저장').click().run()
        notes=self.store.list('note')
        self.assertEqual(len([n for n in notes if n.get('albumId')]),1)
        self.assertEqual(self.store.get('note',original['id'])['content'],'기존 합성 원문')
        updated=self.store.get('note',saved['id'])
        self.assertEqual(updated['albumId'], data['id'])
        self.assertIn(content,[r['note']['content'] for r in self.store.revisions('note',saved['id'])])
        details=json.loads(updated['albumDetails'])
        self.assertEqual((details['url'], details.get('artwork')), (data['url'], data['artwork']))

    def test_open_request_groups_directions_and_states_their_basis(self):
        self.store.save('note', dict(content='합성 취향'))
        searches = [dict(term=f'T{i}', albumTitle=f'T{i}', artist=f'Artist {i}', direction=d)
                    for i, d in enumerate(('new', 'close', 'step', 'close'))]
        def found(title, artist, *_):
            return [dict(id='itunes-us-90' + title[1:], title=title, artists=artist, provider='Apple Music',
                         url='https://music.apple.com/us/album/90' + title[1:])]
        for enabled, basis in ((False, '이번 요청만'), (True, '동의한 내 기록')):
            app = self.start()
            next(w for w in app.checkbox if w.label.startswith('내 감상')).set_value(enabled)
            with patch('listening.music.ai_json', return_value=dict(scope='discovery', searches=searches)), \
                    patch('listening.music.discover_album', side_effect=found):
                self.submit(app, '뭘 들을지 모르겠어요.', '재즈')
            text = [w.value for w in app.markdown]
            heads = [t for t in text if t.startswith('#### ')]
            self.assertEqual(heads[:3], ['#### 요청에 가까운 음악', '#### 한 걸음 더', '#### 새로운 방향'])
            self.assertTrue(any(basis in w.value for w in app.caption))
            self.assertEqual(len(app.session_state['recommendations']['albums']), 4)

    def test_roon_group_folds_the_rest_and_says_what_is_unverified(self):
        app = self.start()
        card = dict(id='itunes-us-1', title='T', artists='A', url='https://music.apple.com/us/album/1', provider='Apple Music')
        with patch('listening.music.ai_json', return_value=dict(scope='discovery', searches=[dict(term='T', artist='A', albumTitle='T')])), \
                patch('listening.music.discover_album', return_value=[card]):
            self.submit(app, '뭘 들을지 모르겠어요.', '재즈')
        self.assertFalse(any('Roon' in w.value for w in app.markdown))
        app.session_state['recommendations']['local'] = [dict(title=f'R{i}', credits='C') for i in range(8)]
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any('소장 여부와 녹음 시기는 미확인' in w.value for w in app.caption))
        self.assertTrue(any('2장 더 보기' in w.label for w in app.expander))
        self.assertEqual(sum(w.value.startswith('R') for w in app.text), 8)

    def test_failure_then_identical_retry(self):
        app=self.start()
        direction='모차르트 주피터'
        plan={'searches':[dict(term='Jupiter', artist='Mackerras',option=1)]}
        with patch('listening.music.ai_json',side_effect=[plan,MusicError('AI 응답 시간 초과'),plan]):
            self.submit(app,direction,'클래식')
            self.submit(app,direction,'클래식')
            self.assertTrue(app.error)
            self.assertFalse(any(w.label=='이 음반으로 감상 남기기' for w in app.button))
            self.submit(app,direction,'클래식')
        self.assertTrue(any(w.label=='이 음반으로 감상 남기기' for w in app.button))

    def test_heard_and_next_page_exclude_other_editions(self):
        from listening import music
        metadata = dict(title='Example Symphony (Remastered)', artists='Example Orchestra',
                        matchedTrack='Symphony No. 2: I. Allegro', matchedArtists='Example Orchestra')
        source = dict(metadata, id='itunes-us-101', url='https://music.apple.com/us/album/101')
        second = dict(source, id='itunes-us-102', title='Example Symphony (Deluxe Edition)')
        other = dict(source, id='itunes-us-103', artists='Other Orchestra', matchedArtists='Other Orchestra')
        self.store.save('note',dict(content='합성 청취 이력', albumId=source['id'],
                                    albumTitle=source['title'], albumArtists=source['artists'],
                                    albumDetails=json.dumps(source)))
        plan = {'searches':[dict(term='Synthetic No. 2', artist=a, composer='Synthetic',
                                 workAliases=['Symphony No. 2']) for a in ('Example Orchestra','Other Orchestra')]}
        app = self.start()
        def lookup(term, artist, aliases, composer):
            return [second,source] if artist=='Example Orchestra' else [other]
        with patch.object(music,'ai_json',return_value=plan), patch.object(music,'work_recordings',side_effect=lookup):
            self.submit(app,'Synthetic Symphony No. 2','클래식')
            self.assertEqual([a['id'] for a in app.session_state['recommendations']['albums']], [other['id']])
            next(w for w in app.checkbox if w.label=='이미 들은 음반도 포함').check()
            self.submit(app,'Synthetic Symphony No. 2','클래식')
            ids={a['id'] for a in app.session_state['recommendations']['albums']}
            self.assertEqual(ids,{second['id'],other['id']})
            next(w for w in app.button if w.label=='다른 후보 찾아보기').click().run()
            self.assertFalse(app.session_state['recommendations']['albums'])
            self.assertTrue(any('새로운 음반' in w.value for w in app.info))

    def test_live_sound_regression_uses_diverse_candidates_and_qualified_cues(self):
        initial = {'scope':'discovery','summary':'대편성 비교','searches':[
            {'term':'Mahler 2','albumTitle':'Mahler 2','artist':'Leonard Bernstein',
             'reason':'현악기 각 음이 명확하게 들리며 타격감과 잔향이 잘 표현되어 좋습니다.'},
            {'term':'Mahler 5','albumTitle':'Mahler 5','artist':'Leonard Bernstein',
             'reason':'타악기의 타격감과 잔향을 명확하게 들을 수 있습니다.'},
        ]}
        alternative = {'scope':'discovery','searches':[
            {'term':'Other','albumTitle':'Other','artist':'Other Conductor',
             'reason':'4악장 총주 직후 현악과 목관 사이의 균형을 비교해 보세요.'},
            {'term':'Third','albumTitle':'Third','artist':'Third Conductor',
             'reason':'도입부 금관이 들어온 뒤 현악을 따라가 보세요.'},
        ]}
        def resolve(title, artist, *_):
            ident = {'Mahler 2':1707376711,'Mahler 5':199992897,'Other':900001,'Third':900002}[title]
            return [dict(id=f'itunes-us-{ident}',title=title,artists=artist,
                         url=f'https://music.apple.com/us/album/{ident}',provider='Apple Music')]
        app=self.start()
        with patch('listening.music.ai_json', side_effect=[initial,alternative]) as planner, \
             patch('listening.music.discover_album', side_effect=resolve) as catalogue:
            self.submit(app,'대편성 관현악에서 총주의 현악과 타악기의 타격감과 잔향을 듣고 싶어요.','클래식')
        cards = app.session_state['recommendations']['albums']
        self.assertEqual([a['title'] for a in cards], ['Mahler 2','Other','Third'])
        self.assertEqual(cards[0]['reason'], '')
        self.assertTrue(cards[1]['listen'].startswith('4악장에서 '))
        self.assertTrue(any('독립 자료에서 확인하지 못했습니다' in w.value for w in app.caption))
        self.assertEqual(planner.call_count, 2)
        self.assertNotIn('Mahler 5', [c.args[0] for c in catalogue.call_args_list])

    def test_discovery_errors_are_unique_and_dont_mask_partial_cards(self):
        initial = {'scope':'discovery','searches':[
            {'term':'First','artist':'First artist','albumTitle':'First','reason':'도입부를 들어 보세요.'},
            {'term':'Bad','artist':'Second artist','albumTitle':'Bad'},
            {'term':'Bad2','artist':'Third artist','albumTitle':'Bad2'}]}
        first = dict(id='itunes-us-1001',title='First',artists='First artist',
                     url='https://music.apple.com/us/album/1001')
        def lookup(title, *_):
            if title == 'First':
                return [first]
            raise CatalogueRefused('catalogue failure')
        app=self.start()
        with patch('listening.music.ai_json', side_effect=[initial,{'clarification':'추가 후보 없음','searches':[]}]), \
             patch('listening.music.discover_album',side_effect=lookup) as catalogue:
            self.submit(app,'새 관현악 음반을 듣고 싶어요.','클래식')
        # A refused lead is asked once more, after the others, and then reported once.
        self.assertEqual(sorted(c.args[0] for c in catalogue.call_args_list), ['Bad'] * 2 + ['Bad2'] * 2 + ['First'])
        self.assertEqual(app.session_state['recommendations']['errors'], ['catalogue failure'])
        # With an album on screen, a failed catalogue is a detail, not a warning.
        self.assertEqual([], [w.value for w in app.warning])
        self.assertIn('catalogue failure', [c.value for c in app.caption])
        self.assertEqual(len(app.session_state['recommendations']['albums']),1)

    def test_request_is_saved_only_when_chosen(self):
        original = self.store.save('note', dict(content='기존 합성 기록'))
        app=self.start()
        self.assertFalse(next(w for w in app.checkbox if w.label=='이번 요청 문장을 내 기록에 남기기').value)
        with patch('listening.music.ai_json', return_value={'searches':[dict(term='Jupiter',artist='Mackerras',option=1)]}):
            self.submit(app,'Mozart Jupiter album recommended by audiophiles','클래식')
        self.assertTrue(app.session_state['recommendations']['albums'])
        self.assertEqual([n['id'] for n in self.store.list('note')],[original['id']])

    def test_searches_and_recommendations_share_one_minute(self):
        """Direct searches use up the same twenty questions; a recommendation then waits, and the AI is not asked."""
        import streamlit
        streamlit.cache_resource.clear()
        streamlit.cache_data.clear()
        self.addCleanup(streamlit.cache_resource.clear)
        answer = Mock(ok=True, status_code=200)
        answer.json.return_value = {'results': []}
        plan = {'searches': [dict(term='Jupiter', artist='Mackerras', option=1)]}
        with patch('requests.get', return_value=answer) as get, patch('listening.music.ai_json', return_value=plan) as planner:
            app = self.start()
            self.submit(app, 'Mozart Jupiter album recommended by audiophiles', '클래식')
            shown = [a['id'] for a in app.session_state['recommendations']['albums']]
            self.assertTrue(shown)
            for n in range(25):
                next(w for w in app.text_input if w.label.startswith('음반명')).set_value(f'Album {n}')
                next(w for w in app.button if w.label == '음반 검색').click().run()
                self.assertFalse(app.exception)
            self.assertEqual(20, sum('itunes.apple.com' in c.args[0] for c in get.call_args_list))
            self.assertTrue(any('초쯤 뒤' in w.value for w in app.error))
            asked = planner.call_count
            self.submit(app, 'Mozart Jupiter album recommended by audiophiles', '클래식')
            self.assertEqual(asked, planner.call_count)
            self.assertTrue(any('초쯤 뒤' in w.value for w in app.error))
            self.assertEqual(shown, [a['id'] for a in app.session_state['recommendations']['albums']])
            next(w for w in app.button if w.label == '다른 후보 찾아보기').click().run()
            self.assertEqual(asked, planner.call_count)

    def test_old_records_stay_as_they_were(self):
        notes = [self.store.save('note', dict(content=f'합성 기록 {n}', sonicNotes='합성', albumId=f'itunes-us-{n}', albumTitle=f'앨범 {n}')) for n in range(3)]
        self.store.save('reaction', dict(id='r1', albumId='itunes-us-1', action='skip', albumTitle='앨범 1', albumArtists='연주자'))
        before = {kind: {r['id']: r for r in self.store.list(kind)} for kind in ('note', 'reaction')}
        app = self.start()
        with patch('listening.music.ai_json', return_value={'searches': [dict(term='Jupiter', artist='Mackerras', option=1)]}):
            self.submit(app, 'Mozart Jupiter album recommended by audiophiles', '클래식')
        next(w for w in app.button if w.label == '관심 있어요').click().run()
        self.assertFalse(app.exception)
        after = {kind: {r['id']: r for r in self.store.list(kind)} for kind in before}
        self.assertEqual(before['note'], after['note'])
        self.assertEqual(len(notes), len(after['note']))
        self.assertEqual(before['reaction']['r1'], after['reaction']['r1'])
        self.assertEqual(['interested'], [r['action'] for i, r in after['reaction'].items() if i != 'r1'])

    def test_broad_live_no_matches_shows_labeled_reference_without_saving(self):
        from listening.music import broad_editorial_fallback
        request='대편성 관현악에서 총주의 현악기가 뭉개지지 않고, 타악기의 양감보다는 타격감과 잔향이 잘 느껴지는 음반을 추천해줘.'
        plan={'scope':'discovery','searches':[dict(term='Unavailable recording',artist='Example Artist',albumTitle='Unavailable recording')]}
        first=broad_editorial_fallback(request,'클래식',[],plan)[0]
        original=self.store.save('note',dict(content='합성 기청취',albumId='itunes-us-'+first['id'],albumTitle=first['title'],albumArtists=first['artists']))
        app=self.start()
        next(w for w in app.checkbox if w.label=='이번 요청 문장을 내 기록에 남기기').uncheck()
        with patch('listening.music.ai_json',return_value=plan), patch('listening.music.discover_album',return_value=[]):
            self.submit(app,request,'클래식')
        result=app.session_state['recommendations']
        self.assertEqual(len(result['albums']),3)
        self.assertNotIn(first['id'],[a['id'] for a in result['albums']])
        self.assertTrue(all(a['referenceOnly'] for a in result['albums']))
        self.assertIn('참고 음반',result['plan']['summary'])
        self.assertEqual([n['id'] for n in self.store.list('note')],[original['id']])
