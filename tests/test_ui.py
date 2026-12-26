import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from listening.store import Store

CURATED = 13  # Albums in the review comparison on the same page.
HAS_STREAMLIT = importlib.util.find_spec('streamlit') is not None


@unittest.skipUnless(HAS_STREAMLIT, 'Streamlit must be installed for UI tests')
class UITests(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest
        self.AppTest = AppTest
        self.folder = tempfile.TemporaryDirectory()
        self.url = 'sqlite:///' + str(Path(self.folder.name) / 'ui.sqlite3')
        self.env = patch.dict(os.environ, {'LC_DEPLOYMENT_MODE': 'local', 'DATABASE_URL': self.url, 'OPENAI_API_KEY': '', 'STORAGE_BACKEND': 'postgres'})
        self.env.start()
        # A named work is also looked up in the live catalogue; these tests never leave the machine.
        self.songs = patch('listening.music.apple_search', return_value=[])
        self.songs.start()
        self.path = str(Path(__file__).resolve().parents[1] / 'streamlit_app.py')

    def tearDown(self):
        self.songs.stop()
        self.env.stop()
        self.folder.cleanup()

    def test_jupiter_discovery_shows_three_distinct_recordings_and_evidence(self):
        from listening.music import recording_options
        direction = 'Mozart Jupiter album recommended by audiophiles'
        options = recording_options(direction, [])
        Store(self.url).save('note', {'kind': '취향', 'content': '합성 테스트 · 관현악 비교'})
        searches = [{'term': 'Mozart Jupiter', 'artist': artist, 'option': i, 'reason': '4악장 성부 비교'}
                    for i, artist in enumerate(('Charles Mackerras', 'René Jacobs', 'Claudio Abbado'), 1)]
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'unit-test'}), patch('listening.music.ai_json',
                return_value={'summary': '세 연주를 비교해 보세요.', 'searches': searches}) as planner:
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            next(w for w in at.text_area if w.label == '오늘 듣고 싶은 음악').set_value(direction)
            for w in at.checkbox:
                if w.label in ('내 감상·취향 원문을 AI 검색 조건에 반영', '이미 들은 음반도 포함'):
                    w.check()
            next(w for w in at.button if w.label == '나를 위한 음반 발견하기').click().run()
        self.assertFalse(at.exception)
        self.assertFalse(at.error)
        payload = planner.call_args.args[3]
        self.assertEqual((payload['direction'], payload['genre'], payload['goals']), (direction, '', []))
        self.assertTrue(payload['notes'])
        self.assertEqual(len(options), 3)
        self.assertEqual([w.value for w in at.subheader].count('Mozart: Symphony No. 41'), 3)
        for recording in options:
            self.assertTrue(any(w.value.startswith('음반 · ' + recording['title']) for w in at.caption))
        self.assertTrue(any('BBC Music Magazine Awards' in w.value for w in at.markdown))
        self.assertEqual(len([w for w in at.button if w.label == '이 음반으로 감상 남기기']), 3)
        self.assertFalse(any('맞는 음반을 확인하지 못' in w.value for w in at.info))
        self.assertEqual(len([w for w in at.caption if w.value.startswith('Roon 검색어 · ')]), 3 + CURATED)

    def test_direct_korean_search_uses_catalogue_spelling_then_original(self):
        row = dict(id='itunes-us-1', title='Mahler: Symphony No. 2', artists='Gilbert Kaplan', provider='Apple Music',
                   url='https://music.apple.com/us/album/1', country='US')
        # Different queries, because direct searches are cached between runs.
        for replies, terms, typed in [([[row]], ['Mahler Symphony No. 2'], '말러 교향곡 2번'),
                                      ([[], [row]], ['Brahms Symphony No. 4', '브람스 교향곡 4번'], '브람스 교향곡 4번')]:
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            with patch('listening.music.apple_albums', side_effect=replies) as lookup:
                next(w for w in at.text_input if w.label == '음반명 · 작품 · 아티스트').set_value(typed)
                next(w for w in at.button if w.label == '음반 검색').click().run()
            self.assertFalse(at.exception)
            self.assertEqual([c.args[0] for c in lookup.call_args_list], terms)
            self.assertEqual(any('카탈로그 표기로 검색' in w.value for w in at.caption), len(terms) == 1)
    def test_cut_off_ai_reply_keeps_the_request_and_the_button_retries(self):
        direction, submit = 'Mozart Jupiter album recommended by audiophiles', '나를 위한 음반 발견하기'
        plan = {'summary': '비교', 'searches': [{'term': 'Mozart Jupiter', 'artist': 'Charles Mackerras', 'option': 1}]}
        def reply(status, text=json.dumps(plan)):  # Streamed: a cut-off plan with no complete search.
            return iter(['data: '.encode() + json.dumps(event).encode() for event in (
                {'type': 'response.output_text.delta', 'delta': text}, {'type': 'response.' + status})])
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'unit-test'}), patch('requests.post') as post:
            post.return_value.ok = True
            post.return_value.__enter__.return_value = post.return_value
            post.return_value.iter_lines.side_effect = [reply('incomplete', '{"searches": [{"term": "Moz'), reply('completed')]
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            next(w for w in at.text_area if w.label == '오늘 듣고 싶은 음악').set_value(direction)
            next(w for w in at.button if w.label == submit).click().run()
            self.assertTrue(any('끊겼습니다' in w.value for w in at.error))
            self.assertNotIn('recommendations', at.session_state)
            self.assertEqual(1, post.call_count)  # No hidden second paid call.
            self.assertEqual(direction, next(w for w in at.text_area if w.label == '오늘 듣고 싶은 음악').value)
            next(w for w in at.button if w.label == submit).click().run()
        self.assertFalse(at.error)
        self.assertEqual(2, post.call_count)
        self.assertTrue(at.session_state['recommendations']['albums'])

    def test_empty_personalized_catalogue_search_uses_eligible_work_recordings(self):
        direction = 'Mozart Jupiter album recommended by audiophiles'
        search = {'term': 'Mozart K 551', 'artist': '다른 연주자', 'workAliases': ['K 551']}
        Store(self.url).save('note', {'kind': '감상', 'content': '합성 감상', 'albumId': 'itunes-us-1535767041'})
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'unit-test'}), patch('listening.music.ai_json',
                return_value={'summary': 'AI 검색 계획', 'searches': [search]}), patch('listening.music.work_recordings', return_value=[]):
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            next(w for w in at.text_area if w.label == '오늘 듣고 싶은 음악').set_value(direction)
            next(w for w in at.checkbox if w.label.startswith('내 감상')).check()
            include_heard = next(w for w in at.checkbox if w.label == '이미 들은 음반도 포함')
            include_heard.check()
            submit = '나를 위한 음반 발견하기'
            next(w for w in at.button if w.label == submit).click().run()
            result = at.session_state['recommendations']
            self.assertEqual(len(result['albums']), 3)
            self.assertIn('참고 음반', result['plan']['summary'])
            self.assertTrue(all(a['matchedTrack'] for a in result['albums']))
            next(w for w in at.button if w.label == '다른 후보 찾아보기').click().run()
            self.assertFalse(at.session_state['recommendations']['albums'])
            next(w for w in at.checkbox if w.label == '이미 들은 음반도 포함').uncheck()
            next(w for w in at.button if w.label == submit).click().run()
            self.assertEqual(len(at.session_state['recommendations']['albums']), 2)
            self.assertFalse(at.exception)

    def test_all_sections_and_journal_save(self):
        at = self.AppTest.from_file(self.path, default_timeout=30).run()
        self.assertEqual(len(at.exception), 0)
        for section in ['감상 기록', '청음 실험', '청취 환경', '나의 취향', '백업·가져오기', '오늘의 음악']:
            at.radio[0].set_value(section).run()
            self.assertEqual(len(at.exception), 0, section)
            self.assertEqual(len(at.error), 0, section)
        at.radio[0].set_value('감상 기록').run()
        next(w for w in at.text_area if w.label == '감상').set_value('합성 테스트 감상')
        next(w for w in at.text_input if w.label == '앨범 공유 주소').set_value('https://tidal.com/browse/album/123')
        next(w for w in at.text_input if w.label == '직접 연결할 음반명').set_value('테스트 앨범')
        next(w for w in at.text_input if w.label == '직접 연결할 아티스트 · 연주자').set_value('테스트 연주자')
        next(w for w in at.button if w.label == '감상 저장하기').click().run()
        self.assertEqual(len(at.exception), 0)
        notes = Store(self.url).list('note')
        self.assertEqual(notes[0]['content'], '합성 테스트 감상')
        self.assertTrue(__import__('json').loads(notes[0]['albumDetails'])['userProvided'])

    def test_cloud_refuses_ephemeral_sqlite_before_showing_data(self):
        Store(self.url).save('note', {'content': 'must-not-be-visible'})
        with patch.dict(os.environ, {'LC_DEPLOYMENT_MODE': 'cloud'}):
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any('영구 보관' in item.value for item in at.info))
        self.assertFalse(any('must-not-be-visible' in item.value for item in at.markdown))

    def test_recent_records_are_visible_on_home_and_open_in_editor(self):
        import io
        import json
        from PIL import Image
        picture = io.BytesIO()
        Image.new('RGB', (4, 4), 'white').save(picture, format='JPEG')
        store = Store(self.url)
        snapshot = json.dumps({'name': '테스트 청음실', 'details': '당시 스피커 배치'})
        note = store.save('note', {'kind': '감상 대화', 'content': '기존 형식의 합성 감상 원문',
                                  'photoKey': 'old-photo.jpg', 'environmentSnapshot': snapshot}, photo=picture.getvalue())
        at = self.AppTest.from_file(self.path, default_timeout=30).run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any('기존 형식의 합성 감상 원문' in item.value for item in at.markdown))
        setup = next(item for item in at.expander if item.label == '기록 당시 청취 환경 · 테스트 청음실')
        self.assertEqual(setup.markdown[0].value, '당시 스피커 배치')
        self.assertFalse(setup.proto.expanded)
        for section in ('오늘의 음악', '감상 기록'):
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            if section != '오늘의 음악':
                at.radio[0].set_value(section).run()
            at.button(key='edit_' + note['id']).click().run()
            self.assertEqual(at.radio[0].value, section)
            dialog = at.get('dialog')[0]
            field = next(w for w in dialog.text_area if w.label == '감상')
            self.assertEqual(field.value, store.get('note', note['id'])['content'])
            updated_text = section + '에서 보완한 감상'
            field.set_value(updated_text)
            next(w for w in dialog.button if w.label == '보완 내용 저장').click().run()
            self.assertEqual(len(at.exception), 0)
            self.assertNotIn('editing_note', at.session_state)
            self.assertEqual(store.get('note', note['id'])['content'], updated_text)
            self.assertEqual(store.get('note', note['id'])['environmentSnapshot'], snapshot)
            self.assertEqual(store.photo(note['id'])[0], picture.getvalue())
        self.assertIn(note['content'], [row['note']['content'] for row in store.revisions('note', note['id'])])

    def test_imported_array_scores_can_be_corrected_without_losing_original(self):
        import json
        store = Store(self.url)
        experiment = store.save('experiment', {'title': '합성 A/B 실험', 'criteria': ['공간감']})
        scores = [{'criterion': '공간감', 'a': 4, 'b': 5, 'impression': 'B가 나음', 'detail': '처음 들은 차이'}]
        run = store.save('run', {'experimentId': experiment['id'], 'listenedOn': '2026-10-26', 'observationsA': 'A 관찰', 'observationsB': 'B 관찰', 'scores': scores, 'decision': 'B 채택', 'conclusion': '최초 결론'})
        at = self.AppTest.from_file(self.path, default_timeout=30).run()
        at.radio[0].set_value('청음 실험').run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.error), 0)
        next(w for w in at.selectbox if w.label == '결과 추가 / 한 번 정정').set_value(run['id']).run()
        next(w for w in at.text_input if w.label == '공간감 차이 메모').set_value('다시 들으며 보완')
        next(w for w in at.text_input if w.label == '정정 이유').set_value('같은 구간 재확인')
        next(w for w in at.button if w.label == '결과 한 번 정정').click().run()
        self.assertEqual(len(at.exception), 0)
        updated = store.get('run', run['id'])
        self.assertEqual(updated['scores'][0]['a'], 4)
        self.assertEqual(updated['scores'][0]['b'], 5)
        self.assertEqual(updated['scores'][0]['detail'], '다시 들으며 보완')
        self.assertEqual(json.loads(updated['originalSnapshot']), run)

    def test_editorial_point_opens_journal_and_preserves_point_id(self):
        import json
        item = json.loads((Path(self.path).parent / 'data/curated-albums.json').read_text())[0]
        at = self.AppTest.from_file(self.path, default_timeout=30).run()
        next(w for w in at.button if w.key == 'detail_' + item['id']).click().run()
        self.assertEqual(len(at.exception), 0)
        next(w for w in at.button if w.key == 'point_' + item['id'] + item['points'][0]['id']).click().run()
        self.assertEqual(at.radio[0].value, '감상 기록')
        next(w for w in at.text_area if w.label == '감상').set_value('감상 포인트를 따라 들은 합성 기록')
        next(w for w in at.button if w.label == '감상 저장하기').click().run()
        self.assertEqual(Store(self.url).list('note')[0]['pointId'], item['points'][0]['id'])

    def test_notion_missing_settings_never_falls_back_to_local_data(self):
        Store(self.url).save('note', {'content': 'must-not-be-visible'})
        with patch.dict(os.environ, {'LC_DEPLOYMENT_MODE': 'cloud', 'STORAGE_BACKEND': 'notion', 'NOTION_TOKEN': '', 'NOTION_PAGE_ID': ''}):
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any('NOTION_TOKEN' in item.value for item in at.info))
        self.assertFalse(any('must-not-be-visible' in item.value for item in at.markdown))

    def test_notion_cloud_login_and_save(self):
        from test_notion import FakeNotion, ROOT
        from listening.notion_store import NotionStore
        api = FakeNotion()
        store = NotionStore('', ROOT, api=api)
        settings = {'LC_DEPLOYMENT_MODE': 'cloud', 'STORAGE_BACKEND': 'notion',
                    'NOTION_TOKEN': 'synthetic-ci-only-token', 'NOTION_PAGE_ID': ROOT,
                    'APP_PASSWORD': 'synthetic test password', 'APP_PASSWORD_HASH': ''}
        with patch.dict(os.environ, settings), patch('listening.notion_store.NotionStore', return_value=store):
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            self.assertEqual(len(at.exception), 0)
            self.assertEqual(len(at.radio), 0)
            next(w for w in at.text_input if w.label == '앱 비밀번호').set_value('synthetic test password')
            next(w for w in at.button if w.label == '감상실 열기').click().run()
            self.assertEqual(len(at.exception), 0)
            at.radio[0].set_value('감상 기록').run()
            next(w for w in at.text_area if w.label == '감상').set_value('Notion 합성 테스트 감상')
            next(w for w in at.button if w.label == '감상 저장하기').click().run()
            self.assertEqual(len(at.exception), 0)
            self.assertEqual(len(at.error), 0)
        self.assertEqual(NotionStore('', ROOT, api=api).list('note')[0]['content'], 'Notion 합성 테스트 감상')

    def test_reader_code_update_replaces_old_cached_storage_object(self):
        from test_notion import FakeNotion, ROOT
        from listening.notion_store import NotionStore
        old = NotionStore('', ROOT, api=FakeNotion())
        fresh = NotionStore('', ROOT, api=FakeNotion())
        fresh.save('note', {'content': '새 읽기 코드가 찾은 합성 기록'})
        version = [b'reader version one']
        original_read = Path.read_bytes
        def source_bytes(path):
            return version[0] if path.name == 'notion_store.py' else original_read(path)
        env = {'LC_DEPLOYMENT_MODE': 'local', 'STORAGE_BACKEND': 'notion',
               'NOTION_TOKEN': 'synthetic-cache-test-only', 'NOTION_PAGE_ID': ROOT}
        with patch.dict(os.environ, env), patch.object(Path, 'read_bytes', source_bytes), patch('listening.notion_store.NotionStore', return_value=old) as factory:
            at = self.AppTest.from_file(self.path, default_timeout=30).run()
            self.assertFalse(any('새 읽기 코드가 찾은 합성 기록' in item.value for item in at.markdown))
            version[0] = b'reader version two'
            factory.return_value = fresh
            at.run()
            self.assertEqual(len(at.exception), 0)
            self.assertTrue(any('새 읽기 코드가 찾은 합성 기록' in item.value for item in at.markdown))


if __name__ == '__main__':
    unittest.main()
