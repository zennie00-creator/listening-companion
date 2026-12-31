"""Faults seen when the two models were compared on 2026-12-25. No network.

The leads are the models' own replies; the catalogue rows are shortened."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from listening import music
from listening.links import MusicError
from listening.store import Store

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

    def test_a_composer_is_found_in_another_spelling(self):
        row = dict(kind='song', trackName='Symphony No. 2 in E Minor, Op. 27: III. Adagio', artistName='Vladimir Ashkenazy',
                   collectionId=9, collectionName='Rachmaninov: Symphonies')
        with patch('listening.music.apple_search', return_value=[row]), \
                patch('listening.music.collection_metadata', side_effect=lambda albums: list(albums.values())):
            for composer, found in (('Rachmaninoff', 1), ('Sergei Rachmaninoff', 1), ('Brahms', 0)):
                self.assertEqual(found, len(music.work_recordings('x', 'Vladimir Ashkenazy', ['Symphony No. 2'], composer)), composer)
        self.assertFalse(music.names_composer('Johann Strauss: Waltzes', 'Stravinsky'))

    def test_a_year_that_is_the_title_is_kept(self):
        row = dict(id='2', title='1984 (Remastered)', artists='Van Halen')
        self.assertEqual([row['title']], self.found('1984', 'Van Halen', row))
        self.assertEqual([], self.found('1984', 'Van Halen', dict(row, title='Diver Down')))
        self.assertEqual('', music.wider_title('Blue Train', 'John Coltrane'))

    def test_a_lead_that_rejects_itself_is_recognised(self):
        for reason in ('피아노 트리오 편성은 아니므로 이 요청의 조건에는 맞지 않습니다.', '요청하신 편성에 맞지 않습니다.',
                       '독주 피아노 대신 트리오의 상호작용을 원하신다면 맞지 않아 제외했습니다.'):
            self.assertTrue(music.rejects_itself(reason), reason)
        for reason in ('', None, '지나치게 격렬하지 않은 트리오입니다.', '요청하신 분위기에 맞는 차분한 연주입니다.',
                       '밤의 분위기를 해치지 않는 차분한 선택입니다.', '화려하지 않지만 요청에 잘 맞습니다.',
                       '1악장을 제외하면 느린 곡이 많습니다.'):
            self.assertFalse(music.rejects_itself(reason), reason)

    def test_a_row_found_without_the_year_is_marked(self):
        found = music.discover_album('Beethoven Symphony No. 9 Karajan 1962', 'Herbert von Karajan', lambda q, p: [NINTH])
        self.assertTrue(found[0]['sessionClaimed'])
        exact = music.discover_album('Symphony No. 9', 'Herbert von Karajan', lambda q, p: [NINTH])
        self.assertNotIn('sessionClaimed', exact[0])


class ScreenTests(unittest.TestCase):
    rows, songs = {}, None

    def discover(self, model, request, *plans, press=()):
        """Run the app's own button on fixed replies; returns the cards and the planner's requests."""
        rows = {'The Melody at Night, with You': 'Keith Jarrett', 'Ballads': 'John Coltrane', 'We Get Requests': 'Oscar Peterson Trio'}
        rows.update(self.rows)
        albums = [dict(id=f'itunes-us-{i}', title=t, artists=a, url='https://music.apple.com/us/album/1', provider='Apple Music')
                  for i, (t, a) in enumerate(rows.items(), 10)]
        # Numbered works are verified on tracks here, not on album titles.
        songs = [dict(kind='song', trackName=t.split(': ')[1] + ': I. Allegro', artistName=a, collectionId=i, collectionName=t,
                      collectionArtistName=a, collectionViewUrl=f'https://music.apple.com/us/album/{i}', artistId=1, releaseDate='1984-01-01')
                 for i, (t, a) in enumerate(self.rows.items(), 50)]
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, dict(
                LC_DEPLOYMENT_MODE='local', STORAGE_BACKEND='postgres', DATABASE_URL=f'sqlite:///{folder}/t.db',
                OPENAI_API_KEY='fixture', OPENAI_MODEL=model)), \
                patch('listening.music.ai_json', side_effect=list(plans)) as ai, \
                patch('listening.music.apple_albums', side_effect=lambda q: [a for a in albums if a['title'] in q]), \
                patch('listening.music.brainz_albums', return_value=[]), \
                patch('listening.music.apple_search', side_effect=lambda q, entity, limit=0: self.songs or songs), \
                patch('listening.music.collection_metadata', side_effect=lambda found: list(found.values())):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'streamlit_app.py'), default_timeout=30).run()
            next(w for w in app.text_area if w.label == '오늘 듣고 싶은 음악').set_value(request)
            next(w for w in app.button if w.label == '나를 위한 음반 발견하기').click().run()
            self.assertFalse(app.exception)
            self.first = app.session_state['recommendations'].get('albums')
            self.pressed = []
            for label in press:
                next(w for w in app.button if w.label == label).click().run()
                self.assertFalse(app.exception)
                self.pressed.append([a['title'] for a in app.session_state['recommendations']['albums']])
            self.notes = Store(f'sqlite:///{folder}/t.db').list('note')
            self.headings = [h.value for h in app.subheader]
            self.captions = [c.value for c in app.caption]
            self.result = app.session_state['recommendations']
            return [a['title'] for a in self.result['albums']], [c.args[3]['direction'] for c in ai.call_args_list]

    def test_rejected_lead_is_not_a_card_and_searched_albums_are_not_the_users_exclusions(self):
        def lead(term, artist, reason=''):
            return dict(term=term, artist=artist, reason=reason, basisIds=[])
        first = dict(summary='', scope='discovery', searches=[
            lead('The Melody at Night, with You', 'Keith Jarrett'),
            lead('Ballads', 'John Coltrane', '피아노 트리오 편성은 아니므로 이 요청의 조건에는 맞지 않습니다.')])
        second = dict(summary='', scope='discovery', searches=[lead('We Get Requests', 'Oscar Peterson Trio')])
        for model in (OLD, NEW):
            cards, asked = self.discover(model, '늦은 밤 피아노 트리오', first, second)
            # The other album is a solo recital, although the catalogue doesn't say so.
            self.assertEqual(['We Get Requests'], cards)
            self.assertEqual(model == NEW, '사용자가 제외해 달라고 한 음반이 아닙니다' in asked[1])

    def test_ambiguous_work_is_asked_without_calling_the_model(self):
        for model in (OLD, NEW):
            cards, asked = self.discover(model, '라흐마니노프 2번 추천해줘')
            self.assertEqual(([], []), (cards, asked))
            self.assertTrue(self.result['plan']['clarification'])
            self.assertRegex(self.result['plan']['summary'], '피아노 협주곡 2번.*교향곡 2번')

    def test_the_question_offers_each_work_and_searches_the_one_chosen(self):
        self.songs = [dict(kind='song', trackName='Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato', collectionId=7,
                           collectionName='Rachmaninov: Piano Concertos', artistName='Vladimir Ashkenazy & London Symphony Orchestra')]
        plan = dict(summary='', scope='work_comparison', searches=[dict(
            term='Rachmaninoff Piano Concerto No. 2', artist='Vladimir Ashkenazy', composer='Rachmaninoff',
            workAliases=['Piano Concerto No. 2'], reason='', basisIds=[])])
        cards, asked = self.discover(NEW, '라흐마니노프 2번 추천해줘', plan, dict(searches=[], clarification='x'), plan,
                                     dict(searches=[], clarification='x'), press=('피아노 협주곡 2번', '다른 후보 찾아보기'))
        self.assertEqual([['Rachmaninov: Piano Concertos'], []], self.pressed)
        # The chosen work also holds for the next round, and the typed request stays as it was.
        self.assertTrue(all('라흐마니노프 피아노 협주곡 2번 추천해줘' in text for text in asked), asked)
        self.assertEqual('라흐마니노프 2번 추천해줘', self.result['request']['direction'])
        self.assertEqual([], self.notes)

    def test_named_work_is_searched(self):
        self.rows = {'Rachmaninoff: Symphony No. 2': 'André Previn', 'Rachmaninoff: Piano Concerto No. 2': 'Sviatoslav Richter'}
        for request, title in (('라흐마니노프 교향곡 2번', 'Rachmaninoff: Symphony No. 2'),
                               ('라흐마니노프 피아노 협주곡 2번', 'Rachmaninoff: Piano Concerto No. 2')):
            plan = dict(summary='', scope='work_comparison', searches=[dict(term=title, artist=self.rows[title], reason='', basisIds=[])])
            self.assertEqual([title], self.discover(NEW, request, plan, dict(searches=[], clarification='x'))[0])
            self.assertFalse(any('미확인 후보' in text for text in self.captions))

    def test_a_needless_question_about_a_named_work_becomes_a_lookup(self):
        def song(i, track, artist, composer='Sergei Rachmaninoff'):
            return dict(kind='song', trackName=track, artistName=artist, composerName=composer, collectionId=i, collectionName=f"{composer.split()[-1]}: Album {i}")
        rows = [song(1, 'Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato', 'Anna Fedorova & Sinfonieorchester St. Gallen'),
                song(2, 'Piano Concerto No. 2 in C Minor, Op. 18: II. Adagio', 'Anna Fedorova & Sinfonieorchester St. Gallen'),
                song(3, 'Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato', 'Sviatoslav Richter & Warsaw Philharmonic'),
                song(6, 'Piano Concerto No. 2 [Solo Piano Arrangement]', 'Lotusflower'),
                song(4, 'Symphony No. 2 in E Minor, Op. 27: III. Adagio', 'André Previn'),
                song(5, 'Piano Concerto No. 2 in B-Flat Major, Op. 83: I. Allegro', 'Emil Gilels', 'Johannes Brahms')]
        ask = dict(clarification='특정 피아니스트의 연주를 원하시나요?', searches=[])
        self.songs = rows
        cards, asked = self.discover(NEW, '라흐마니노프 피아노 협주곡 2번 추천해줘.', ask)
        self.assertEqual((['Rachmaninoff: Album 1', 'Rachmaninoff: Album 3'], 1), (cards, len(asked)))
        self.assertEqual([], self.discover(NEW, '모차르트 교향곡 99번의 특정 녹음.', ask)[0])
        self.assertTrue(self.result['plan']['clarification'])

    def song(self, ident, artist, title='Rachmaninoff: Piano Concertos Nos. 2 & 3', date='1990-01-01'):
        return dict(kind='song', trackName='Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato', collectionId=ident,
                    collectionName=title, artistName=artist, releaseDate=date)

    def test_a_named_work_is_found_on_a_combined_album_and_filled_with_other_performances(self):
        self.songs = [self.song(1, 'Yuja Wang & Los Angeles Philharmonic'), self.song(2, 'Vladimir Ashkenazy & London Symphony'),
                      self.song(3, 'Krystian Zimerman & Boston Symphony'), self.song(4, 'Lang Lang & Mariinsky Orchestra'),
                      self.song(5, 'Yuja Wang & Verbier Festival Orchestra', 'Rachmaninoff: Live')]
        # What gpt-4.1-mini sent in production: no workAliases, and a count in the summary.
        plan = dict(summary='라흐마니노프 피아노 협주곡 2번의 추천 앨범 3가지입니다.', scope='work_comparison', searches=[
            dict(term='Rachmaninoff: Piano Concerto No. 2', artist='Vladimir Ashkenazy', reason='', basisIds=[])])
        for model in (OLD, NEW):
            self.discover(model, '라흐마니노프 피아노 협주곡 2번', plan, dict(searches=[], clarification='x'))
            albums = self.result['albums']
            # Two entries share a soloist, so one of them is left out.
            self.assertEqual(4, len(albums))
            self.assertIn('Ashkenazy', albums[0]['matchedArtists'])
            self.assertEqual(['pick', 'other', 'other', 'other'], [a.get('direction') for a in albums])
            self.assertNotIn('3가지', self.result['plan']['summary'])
            self.assertIn('4장', self.result['plan']['summary'])
            self.assertTrue(any('실시간으로 확인한 적합 음반 4장' in c for c in self.captions))

    def test_another_composers_work_of_the_same_number_is_not_the_requested_one(self):
        coupling = 'Tchaikovsky: Piano Concerto No. 1, Op. 23 & Rachmaninoff: Piano Concerto No. 2, Op. 18'
        def track(ident, name, artist, title):
            return dict(self.song(ident, artist, title), trackName=name)
        self.songs = [
            track(1, 'Piano Concerto No. 1 in B-Flat Minor, Op. 23: I. Allegro', 'Van Cliburn & RCA Symphony Orchestra', coupling),
            track(2, 'Piano Concerto No. 1 in F-Sharp Minor, Op. 1: I. Vivace', 'Krystian Zimerman & Boston Symphony', 'Rachmaninoff: Piano Concertos Nos. 1 & 2'),
            track(3, 'Piano Concerto No. 1: I.', 'Lang Lang & Mariinsky Orchestra', 'Rachmaninoff & Tchaikovsky: Piano Concertos')]
        def lead(artist):
            return dict(term='Rachmaninoff Piano Concerto No. 1', artist=artist, reason='', basisIds=[])
        plan = dict(summary='', scope='work_comparison', searches=[lead('Van Cliburn'), lead('Krystian Zimerman'), lead('Lang Lang')])
        for model in (OLD, NEW):
            self.discover(model, '라흐마니노프 피아노 협주곡 1번', plan, dict(searches=[], clarification='x'))
            self.assertEqual(['Krystian Zimerman & Boston Symphony', 'Lang Lang & Mariinsky Orchestra'],
                             [a['matchedArtists'] for a in self.result['albums']])
            self.assertEqual(1, self.headings.count('Rachmaninoff: Piano Concerto No. 1'))
            self.assertIn('Rachmaninoff & Tchaikovsky: Piano Concertos', self.headings)
            self.assertEqual(1, sum('요청하신 곡인지 미확인' in text for text in self.captions))

    def test_the_two_wrong_albums_of_the_live_check(self):
        apple = [dict(id='itunes-us-1', title='Tchaikovsky: Piano Concerto No. 1', provider='Apple Music',
                      artists='Vladimir Ashkenazy, London Symphony Orchestra & Lorin Maazel'),
                 dict(id='itunes-us-2', provider='Apple Music', artists='Sviatoslav Richter',
                      title='Rachmaninov: Piano Concerto No. 2 in C Minor, Op. 18 - Tchaikovsky: Piano Concerto No. 1 in B-Flat Minor, Op. 23')]
        self.songs = [dict(self.song(9, 'Krystian Zimerman & Boston Symphony', 'Rachmaninov: Piano Concertos Nos. 1 & 2'),
                           trackName='Piano Concerto No. 1 in F-Sharp Minor, Op. 1: I. Vivace')]
        plan = dict(summary='', scope='work_comparison', searches=[
            dict(term='Piano Concerto No. 1', artist=artist, reason='', basisIds=[]) for artist in ('Vladimir Ashkenazy', 'Sviatoslav Richter')])
        self.rows = {a['title']: a['artists'] for a in apple}
        for text in ('라흐마니노프 1번 피아노 협주곡', '라흐마니노프 피아노 협주곡 1번', '라피협 1번', '라흐마니노프 협주곡 1번'):
            self.discover(OLD, text, plan, dict(searches=[], clarification='x'))
            self.assertEqual(['Krystian Zimerman & Boston Symphony'], [a['matchedArtists'] for a in self.result['albums']], text)

    def test_a_work_outside_the_shared_numbers_is_checked_too(self):
        self.songs = [dict(self.song(1, 'Leonard Bernstein & New York Philharmonic', 'Mahler: Symphony No. 2 & Brahms: Symphony No. 2'),
                           trackName='Symphony No. 2 in D Major, Op. 73: I. Allegro'),
                      dict(self.song(2, 'Gilbert Kaplan & Vienna Philharmonic', 'Mahler: Symphony No. 2 "Resurrection"'),
                           trackName='Symphony No. 2 in C Minor "Resurrection": I. Allegro')]
        self.rows = {'Mahler: Symphony No. 2 "Resurrection"': 'Gilbert Kaplan', 'Brahms: Symphony No. 2': 'Claudio Abbado'}
        plan = dict(summary='', scope='work_comparison', searches=[
            dict(term=title, artist=artist, reason='', basisIds=[]) for title, artist in self.rows.items()])
        self.discover(NEW, '말러 교향곡 2번 부활', plan, dict(searches=[], clarification='x'))
        self.assertEqual(['Gilbert Kaplan & Vienna Philharmonic'], [a['artists'] for a in self.result['albums']])
        self.assertIn('Mahler: Symphony No. 2', self.headings)

    def test_the_production_cards_with_a_composer_credit_and_the_same_release_twice(self):
        apple = dict(id='itunes-us-1', provider='Apple Music', artists='Sviatoslav Richter',
                     title='Rachmaninov: Piano Concerto No. 2 in C Minor, Op. 18 - Tchaikovsky: Piano Concerto No. 1 in B-Flat Minor, Op. 23')
        brainz = dict(id='musicbrainz-1', provider='MusicBrainz', title='Rachmaninov: Piano Concerto no. 2 / Tchaikovsky: Piano Concerto no. 1',
                      artists='Sergei Rachmaninoff, Peter Ilyich Tchaikovsky; Sviatoslav Richter, Stanisław Wisłocki, Herbert von Karajan')
        def lookup(query, provider):
            return [brainz] if provider == 'MusicBrainz' else []
        self.assertEqual([], music.discover_album('Piano Concerto No. 2', 'Sergei Rachmaninoff', lookup))
        self.assertEqual([brainz], music.discover_album('Piano Concerto No. 2', 'Sviatoslav Richter', lookup))
        self.assertTrue(music.same_coupling(apple, brainz))
        self.assertFalse(music.same_coupling(apple, dict(brainz, title='Rachmaninov: Piano Concerto no. 2')))
        self.assertFalse(music.same_coupling(apple, dict(brainz, artists='Sergei Rachmaninoff; Van Cliburn')))
        def by(credit):
            return dict(matchedArtists=credit)
        for one, two, same in (('Sviatoslav Richter & Stanislaw Wislocki', 'Sviatoslav Richter, Warsaw Philharmonic & Stanislaw Wislocki', True),
                               ('Krystian Zimerman & Herbert von Karajan', 'Evgeny Kissin & Herbert von Karajan', False),
                               ('Leonard Bernstein & Vienna Philharmonic', 'Leonard Bernstein & New York Philharmonic', False)):
            self.assertEqual(same, music.same_performers(by(one), by(two)), one)

    def test_a_request_for_one_performer_is_not_filled_with_others(self):
        self.songs = [self.song(1, 'Yuja Wang & Los Angeles Philharmonic'), self.song(2, 'Vladimir Ashkenazy & London Symphony')]
        lead = dict(term='Rachmaninoff Piano Concerto No. 2', artist='Vladimir Ashkenazy', reason='', basisIds=[])
        for scope, leads in (('artist_focus', [lead]), ('work_comparison', [lead, lead])):
            plan = dict(summary='', scope=scope, searches=leads)
            self.discover(OLD, '아쉬케나지의 라흐마니노프 피아노 협주곡 2번', plan, dict(searches=[], clarification='x'))
            self.assertEqual(1, len(self.result['albums']), scope)

    def test_a_request_that_names_only_the_work_is_filled_whatever_the_planner_calls_it(self):
        self.songs = [self.song(1, 'Sviatoslav Richter & Warsaw Philharmonic'), self.song(2, 'Vladimir Ashkenazy & London Symphony'),
                      self.song(3, 'Krystian Zimerman & Boston Symphony')]
        richter, ashkenazy = (dict(term='Rachmaninoff: Piano Concerto No. 2', artist=a, reason='', basisIds=[])
                              for a in ('Sviatoslav Richter', 'Vladimir Ashkenazy'))
        for scope, leads in (('exact_album', [ashkenazy, richter]), ('artist_focus', [ashkenazy, richter]), ('exact_album', [richter, richter])):
            self.discover(OLD, '라흐마니노프 피아노 협주곡 2번', dict(summary='', scope=scope, searches=leads), dict(searches=[], clarification='x'))
            self.assertEqual(3, len(self.result['albums']), scope)

    def test_other_candidates_leave_out_the_performance_already_shown(self):
        by = lambda credit: dict(matchedArtists=credit)
        first = by('Sviatoslav Richter, Warsaw Philharmonic & Stanislaw Wislocki')
        self.assertTrue(music.same_performers(first, by('Sviatoslav Richter, Warsaw National Philharmonic Orchestra & Stanislaw Wislocki')))
        self.assertFalse(music.same_performers(by('Vladimir Ashkenazy, Royal Concertgebouw Orchestra & Bernard Haitink'),
                                               by('Vladimir Ashkenazy, André Previn & London Symphony Orchestra')))
        self.assertFalse(music.same_performers(by('Leonard Bernstein & London Symphony'), by('Leonard Bernstein & London Philharmonic')))

    def test_other_candidates_are_other_performances_and_the_requested_work_is_the_heading(self):
        both = 'Rachmaninov: Piano Concerto No. 2 & Tchaikovsky: Piano Concerto No. 1'
        self.songs = [self.song(1, 'Sviatoslav Richter, Warsaw Philharmonic & Stanislaw Wislocki', both),
                      self.song(2, 'Vladimir Ashkenazy, London Symphony Orchestra & André Previn'),
                      self.song(3, 'Krystian Zimerman, Boston Symphony Orchestra & Seiji Ozawa'),
                      self.song(4, 'Sviatoslav Richter, Warsaw National Philharmonic Orchestra & Stanislaw Wislocki', both),
                      self.song(5, 'Yuja Wang, Mahler Chamber Orchestra & Claudio Abbado')]
        plan = dict(summary='', scope='work_comparison', searches=[
            dict(term='Rachmaninoff: Piano Concerto No. 2', artist='Sviatoslav Richter', reason='', basisIds=[])])
        none = dict(searches=[], clarification='x')
        self.discover(OLD, '라흐마니노프 피아노 협주곡 2번', plan, none)
        self.assertEqual(4, self.headings.count('Rachmaninoff: Piano Concerto No. 2'))
        self.assertTrue(any(both in c and '다른 곡도 함께' in c for c in self.captions))
        self.discover(OLD, '라흐마니노프 피아노 협주곡 2번', plan, none, plan, none, press=['다른 후보 찾아보기'])
        # All four performances were shown at once, so the other release of one of them is no new candidate.
        self.assertEqual(4, len(self.first))
        self.assertEqual([], self.result['albums'])

    def test_a_remix_credited_to_the_composer_is_not_a_recording_of_the_work(self):
        rows = [self.song(1, 'CJ MAR & Sergei Rachmaninoff'), self.song(2, 'Sergei Rachmaninoff & Philadelphia Orchestra')]
        with patch('listening.music.apple_search', return_value=rows), \
                patch('listening.music.collection_metadata', side_effect=lambda found: list(found.values())):
            self.assertEqual(['itunes-us-2'], [a['id'] for a in music.catalogue_recordings('Rachmaninoff', 'Piano Concerto No. 2')])

    def test_both_failing_catalogues_are_named(self):
        def lookup(query, provider):
            raise MusicError(provider + ' 실패')
        with self.assertRaisesRegex(MusicError, 'Apple Music 실패 MusicBrainz 실패'):
            music.discover_album('x', 'y', lookup)

    def test_a_named_work_is_looked_up_when_no_proposed_performer_is_found(self):
        self.songs = [dict(kind='song', trackName='Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato', collectionId=7,
                           collectionName='Rachmaninov: Piano Concertos', artistName='Vladimir Ashkenazy & London Symphony Orchestra')]
        plan = dict(summary='', scope='work_comparison', searches=[dict(term='x', artist='Daniil Trifonov', reason='', basisIds=[])])
        cards, _ = self.discover(NEW, '라흐마니노프 피아노 협주곡 2번', plan, dict(searches=[], clarification='x'))
        self.assertEqual(['Rachmaninov: Piano Concertos'], cards)
        # The request names nobody, so there is no unmet condition to warn about.
        self.assertNotIn('확인하지 않았습니다', self.result['plan']['summary'])

    def test_a_release_whose_title_covers_the_wanted_year_comes_first(self):
        self.songs = [dict(kind='song', trackName='Symphony No. 9 in D Minor, Op. 125: I. Allegro', collectionId=i, collectionName=title,
                           artistName='Berlin Philharmonic & Herbert von Karajan', releaseDate=date)
                      for i, title, date in ((1, 'Beethoven: Symphony No. 9', '1984-01-01'),
                                             (2, 'Beethoven: 9 Symphonies (Recordings from 1961-62)', '1963-01-01'))]
        plan = dict(summary='', scope='work_comparison', searches=[dict(
            term='Beethoven Symphony No. 9', artist='Herbert von Karajan', composer='Beethoven', workAliases=['Symphony No. 9'],
            reason='', basisIds=[])])
        cards, _ = self.discover(NEW, '카라얀의 1962년 베토벤 교향곡 9번 녹음', plan, dict(searches=[], clarification='x'))
        self.assertEqual('Beethoven: 9 Symphonies (Recordings from 1961-62)', cards[0])
        self.assertTrue(any('1961~1962년' in c and '확인하지 못했습니다' in c for c in self.captions))

    def test_the_performer_in_the_term_does_not_hide_a_numbered_work(self):
        found = music.discover_album('Beethoven Symphony No. 9 Karajan', 'Herbert von Karajan', lambda q, p: [NINTH])
        self.assertEqual([NINTH], found)
        self.assertEqual([], music.discover_album('Ballads Coltrane', 'John Coltrane', lambda q, p: [dict(id='1', title='Ballads', artists='John Coltrane')]))

    def test_an_unknown_session_is_not_shown_as_the_requested_recording(self):
        title = 'Beethoven: Symphony No. 9'
        self.rows = {title: 'Herbert von Karajan'}
        plan = dict(summary='1962년 녹음을 골랐습니다.', scope='work_comparison', searches=[
            dict(term=title + ' Karajan 1962', artist='Herbert von Karajan', reason='1962년 녹음의 합창을 들어보세요.', basisIds=[])])
        cards, _ = self.discover(NEW, '카라얀의 1962년 베토벤 교향곡 9번 녹음', plan, dict(searches=[], clarification='x'))
        self.assertEqual([title], cards)
        for card in self.result['albums']:
            self.assertTrue(card['sessionAsked'])
            self.assertEqual('', card['reason'])
        self.assertTrue(any('미확인 후보' in text for text in self.captions))
        self.assertNotIn('1962년 녹음을 골랐습니다', self.result['plan']['summary'])


class DefaultModelTests(unittest.TestCase):
    def test_nothing_falls_back_to_the_model_that_ends(self):
        root = Path(__file__).resolve().parents[1]
        app = (root / 'streamlit_app.py').read_text(encoding='utf-8')
        default = re.search(r"^MODEL = '([^']+)'", app, re.M)[1]
        self.assertEqual(NEW, default)
        self.assertNotIn(f"'{OLD}'", app)
        self.assertEqual('none', music.REASONING_EFFORT[default])
        for name in ('.streamlit/secrets.toml.example', 'NOTION_SETUP.md'):
            self.assertIn(f'OPENAI_MODEL = "{default}"', (root / name).read_text(encoding='utf-8'), name)

    def test_the_setting_wins_and_an_empty_one_means_the_default(self):
        """Until January 13 the owner can still go back by setting the old model."""
        for value, used in ((OLD, OLD), (NEW, NEW), ('', NEW), (None, NEW)):
            sent = []
            with tempfile.TemporaryDirectory() as folder:
                values = dict(LC_DEPLOYMENT_MODE='local', STORAGE_BACKEND='postgres', DATABASE_URL='sqlite:///' + folder + '/x.db', OPENAI_API_KEY='fixture')
                with patch.dict(os.environ, dict(values, **({} if value is None else dict(OPENAI_MODEL=value)))), \
                        patch.object(music, 'ai_json', side_effect=lambda key, model, *rest: sent.append(model) or dict(searches=[], clarification='어떤 곡인가요?')):
                    if value is None:
                        os.environ.pop('OPENAI_MODEL', None)
                    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'streamlit_app.py'), default_timeout=30).run()
                    next(w for w in app.text_area if w.label == '오늘 듣고 싶은 음악').set_value('차분한 음악')
                    next(w for w in app.button if w.label == '나를 위한 음반 발견하기').click().run()
            self.assertEqual([used], sent, value)


if __name__ == '__main__':
    unittest.main()
