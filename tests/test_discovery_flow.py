import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from listening.music import MusicError, recording_options
from listening.store import Store


@unittest.skipUnless(importlib.util.find_spec('streamlit'), 'requires Streamlit')
class DiscoveryFlow(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest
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
        next(w for w in app.button if w.label=='이 음반으로 감상 남기기').click().run()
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
