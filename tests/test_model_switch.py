"""Faults seen when the two models were compared on 2026-12-25. No network.

The leads are the models' own replies; the catalogue rows are shortened."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from listening import music
from listening.links import MusicError

OLD, NEW = 'gpt-4.1-mini', 'gpt-6-luna'
NINTH = dict(id='itunes-us-1', title='Beethoven: Symphony No. 9, Op. 125 "Choral"',
             artists='Herbert von Karajan & Berlin Philharmonic', releaseDate='1984')


class RequestTests(unittest.TestCase):
    def sent(self, call, reply):
        response = Mock(ok=True)
        response.json = Mock(return_value=dict(status='completed', output=[dict(content=[dict(type='output_text', text=json.dumps(reply))])]))
        with patch('requests.post', return_value=response) as post:
            call()
        return post.call_args.kwargs['json']['input'][0]['content']

    def test_only_the_new_model_gets_the_extra_instructions(self):
        plan = dict(searches=[dict(term='Ballads', artist='John Coltrane')])
        for call, reply, notes in (
                (lambda m: music.plan_searches('k', m, '재즈', '', [], []), plan, music.PLAN_NOTES),
                (lambda m: music.photo_clues('k', m, (b'x', 'image/jpeg')), dict(query='Ballads'), music.PHOTO_NOTES)):
            old, new = (self.sent(lambda: call(model), reply) for model in (OLD, NEW))
            self.assertEqual(old + notes[NEW], new)

    def test_a_picture_of_several_albums_is_not_read_as_one(self):
        pick = dict(query='Ralph Towner Solstice', albums=['Solstice — Ralph Towner', 'Salt Catchers — Andy Sheppard'])
        with patch('listening.music.ai_json', return_value=pick), self.assertRaisesRegex(MusicError, '여러 장.*Solstice.*Salt Catchers'):
            music.photo_clues('k', NEW, (b'x', 'image/jpeg'))
        for albums in (['Solstice — Ralph Towner'], ['Solstice', 'Solstice '], [], None, 'Solstice', [1, None]):
            with patch('listening.music.ai_json', return_value=dict(pick, albums=albums)):
                self.assertEqual('Ralph Towner Solstice', music.photo_clues('k', NEW, (b'x', 'image/jpeg'))['query'])


class LeadTests(unittest.TestCase):
    def found(self, title, artist, *rows):
        return [row['title'] for row in music.discover_album(title, artist, lambda query, provider: list(rows))]

    def test_a_year_in_the_term_does_not_hide_the_work(self):
        for term in ('Beethoven Symphony No. 9 Karajan 1962', 'Beethoven Symphony No. 9 Karajan 1950s recording',
                     'Beethoven Symphony No. 9 1977년'):
            self.assertEqual([NINTH['title']], self.found(term, 'Herbert von Karajan', NINTH), term)
        self.assertEqual([], self.found('Beethoven Symphony No. 7 Karajan 1962', 'Herbert von Karajan', NINTH))

    def test_a_year_that_is_the_title_is_kept(self):
        row = dict(id='2', title='1984 (Remastered)', artists='Van Halen')
        self.assertEqual([row['title']], self.found('1984', 'Van Halen', row))
        self.assertEqual([], self.found('1984', 'Van Halen', dict(row, title='Diver Down')))
        self.assertEqual('', music.without_year('Blue Train', 'John Coltrane'))

    def test_a_lead_that_rejects_itself_is_recognised(self):
        for reason in ('피아노 트리오 편성은 아니므로 이 요청의 조건에는 맞지 않습니다.', '요청하신 편성에 맞지 않습니다.',
                       '독주 피아노 대신 트리오의 상호작용을 원하신다면 맞지 않아 제외했습니다.'):
            self.assertTrue(music.rejects_itself(reason), reason)
        for reason in ('', None, '지나치게 격렬하지 않은 트리오입니다.', '요청하신 분위기에 맞는 차분한 연주입니다.',
                       '밤의 분위기를 해치지 않는 차분한 선택입니다.', '화려하지 않지만 요청에 잘 맞습니다.',
                       '1악장을 제외하면 느린 곡이 많습니다.'):
            self.assertFalse(music.rejects_itself(reason), reason)

    def test_an_explanation_cannot_date_a_recording_that_the_release_does_not(self):
        self.assertEqual('', music.supported_reason('카라얀의 1962년 녹음입니다.', NINTH))
        self.assertEqual('', music.supported_reason('1970~80년대 후기 녹음입니다.', NINTH))
        for reason in ('1984년에 발매되었습니다.', '피날레의 합창을 들어보세요.', ''):
            self.assertEqual(reason, music.supported_reason(reason, NINTH))


class ScreenTests(unittest.TestCase):
    def discover(self, model, request, *plans):
        """Run the app's own button on fixed replies; returns the cards and the planner's requests."""
        rows = {'The Melody at Night, with You': 'Keith Jarrett', 'Ballads': 'John Coltrane', 'We Get Requests': 'Oscar Peterson Trio'}
        albums = [dict(id=f'itunes-us-{i}', title=t, artists=a, url='https://music.apple.com/us/album/1', provider='Apple Music')
                  for i, (t, a) in enumerate(rows.items(), 10)]
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, dict(
                LC_DEPLOYMENT_MODE='local', STORAGE_BACKEND='postgres', DATABASE_URL=f'sqlite:///{folder}/t.db',
                OPENAI_API_KEY='fixture', OPENAI_MODEL=model)), \
                patch('listening.music.ai_json', side_effect=list(plans)) as ai, \
                patch('listening.music.apple_albums', side_effect=lambda q: [a for a in albums if a['title'] in q]), \
                patch('listening.music.brainz_albums', return_value=[]):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'streamlit_app.py'), default_timeout=30).run()
            next(w for w in app.text_area if w.label == '오늘 듣고 싶은 음악').set_value(request)
            next(w for w in app.button if w.label == '나를 위한 음반 발견하기').click().run()
            self.assertFalse(app.exception)
            return [a['title'] for a in app.session_state['recommendations']['albums']], [c.args[3]['direction'] for c in ai.call_args_list]

    def test_rejected_lead_is_not_a_card_and_searched_albums_are_not_the_users_exclusions(self):
        def lead(term, artist, reason=''):
            return dict(term=term, artist=artist, reason=reason, basisIds=[])
        first = dict(summary='', scope='discovery', searches=[
            lead('The Melody at Night, with You', 'Keith Jarrett'),
            lead('Ballads', 'John Coltrane', '피아노 트리오 편성은 아니므로 이 요청의 조건에는 맞지 않습니다.')])
        second = dict(summary='', scope='discovery', searches=[lead('We Get Requests', 'Oscar Peterson Trio')])
        for model in (OLD, NEW):
            cards, asked = self.discover(model, '늦은 밤 피아노 트리오', first, second)
            # A credited trio comes before an album whose ensemble is not confirmed.
            self.assertEqual(['We Get Requests', 'The Melody at Night, with You'], cards)
            self.assertEqual(model == NEW, '사용자가 제외해 달라고 한 음반이 아닙니다' in asked[1])


if __name__ == '__main__':
    unittest.main()
