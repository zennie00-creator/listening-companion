"""Live finds, stored references and unconfirmed albums are counted apart. Synthetic rows; no AI, no network."""
import unittest
from unittest.mock import patch

from listening import music
from listening.discovery import album_counts, select_recordings
from listening.explanation import GENERAL, explain, listening_spot
from listening.requested import asks_period, year_fits
from listening.verify import excluded_names
from tests.test_engine import SOUND, album, run, search


def by_kind(result, kind):
    return [a['title'] for a in result['albums'] if a.get('direction') == kind]


class CountTests(unittest.TestCase):
    def test_three_references_are_no_recommendations(self):
        result, _ = run([search('Nobody', 'x', composer='Mahler', workAliases=['Symphony No. 1'])], 'discovery', SOUND, {})
        self.assertEqual((0, 3), (result['diagnostics']['confirmed'], result['diagnostics']['reference']))
        self.assertEqual(3, len(by_kind(result, 'reference')))
        self.assertEqual('실시간으로 확인한 적합 음반 0장 · 참고 음반 3장', album_counts(result))

    def test_undated_albums_do_not_meet_a_dated_request(self):
        rows = [album(1, 'Beethoven: Symphony No. 9', 'Karajan & Berlin Philharmonic', 'Beethoven: Symphony No. 9: I'),
                album(2, 'Beethoven: Symphony No. 9 (Recorded 1962)', 'Karajan & Berlin Philharmonic', 'Beethoven: Symphony No. 9: I')]
        lead = search('Karajan', 'x', composer='Beethoven', workAliases=['Symphony No. 9'])
        for shown, confirmed in ((rows[:1], 0), (rows[1:], 1)):
            result, _ = run([lead], 'exact_album', '카라얀의 1962년 베토벤 교향곡 9번 녹음', {'Karajan': shown})
            self.assertEqual((confirmed, 1 - confirmed), (result['diagnostics']['confirmed'], result['diagnostics']['unconfirmed_request']))
            self.assertEqual([] if confirmed else [shown[0]['title']], by_kind(result, 'condition'))
            self.assertTrue(result['diagnostics']['one_recording'])

    def test_period_of_the_recording(self):
        for direction, year, fits in (('1962년 녹음', '1962', True), ('1962년 녹음', '1977', False), ('1960년대 녹음', '1965', True), ('60년대 녹음', '1977', False),
                                      ('1980년 이후 녹음', '1984', True), ('1980년 이전 녹음', '1984', False), ('말년의 녹음', '1984', None)):
            self.assertEqual(fits, year_fits(direction, year), (direction, year))

    def test_another_performer_never_counts_when_one_is_named(self):
        """The app's own list holds about 50 performers; for the others the plan's reading is used."""
        rows = {'Somebody Rare': [album(1, 'Mahler: Symphony No. 2', 'Somebody Rare & Orchestra', 'Mahler: Symphony No. 2: I')],
                'Other Conductor': [album(2, 'Mahler: Symphony No. 2', 'Other Conductor & Orchestra', 'Mahler: Symphony No. 2: I')]}
        leads = [search(name, 'x', composer='Mahler', workAliases=['Symphony No. 2']) for name in rows]
        result, _ = run(leads, 'artist_focus', '썸바디 레어가 지휘한 말러 교향곡 2번', rows, requestedPerformer='Somebody Rare')
        self.assertEqual((1, 1), (result['diagnostics']['confirmed'], result['diagnostics']['other_performer']))
        self.assertEqual(['itunes-us-2'], [a['id'] for a in result['albums'] if a.get('direction') == 'alternative'])
        # Nobody is named: the planner's label alone, or a performer it adds by itself, sets no condition.
        for scope, direction, extra in (('exact_album', '말러 교향곡 2번 녹음 좋은 음반', {}), ('work_comparison', '말러 교향곡 2번', dict(requestedPerformer='Somebody Rare')),
                                        ('work_comparison', '말러 교향곡 2번 명연', dict(requestedPerformer='Mahler'))):
            result, _ = run(leads, scope, direction, rows, **extra)
            self.assertEqual((2, 0), (result['diagnostics']['confirmed'], result['diagnostics']['other_performer']), direction)

    def test_comparing_periods_is_no_period_condition(self):
        for direction, asked in (('카라얀이 서로 다른 시기에 녹음한 베토벤 교향곡 9번', False), ('카라얀의 1962년 베토벤 교향곡 9번 녹음', True), ('카라얀 말년의 녹음', True), ('말러 5번', False)):
            self.assertEqual(asked, asks_period(direction), direction)

    def test_stored_recording_is_live_only_when_the_catalogue_confirms_it(self):
        stored = album(1, 'Mozart: Symphony No. 41', 'Conductor & Orchestra', 'Mozart: Symphony No. 41: I')
        leads = [search('Conductor', 'x', recording=stored)]
        for answer, counts in ((lambda rows: list(rows.values()), (1, 0)), (lambda rows: [], (0, 1)), (music.MusicError('refused'), (0, 1))):
            with patch.object(music, 'recording_options', return_value=[]):
                result, _ = run(leads, 'work_comparison', '모차르트 교향곡 41번', {}, metadata=answer)
            self.assertEqual(counts, (result['diagnostics']['confirmed'], result['diagnostics']['reference']))


class CueTests(unittest.TestCase):
    row = album(1, 'Mahler: Symphony No. 5', 'Conductor & Orchestra', 'Mahler: Symphony No. 5: I. Trauermarsch')

    def test_a_spot_is_about_the_composition(self):
        good = '1악장 첫머리의 독주 트럼펫 뒤에 총주가 들어오는 순간을 들어보세요.'
        self.assertEqual(good, listening_spot(good, self.row))
        for bad in ('카라얀의 1악장 도입부를 들어보세요.', '1악장 도입부의 탁월한 녹음이 돋보입니다.', '풍부한 관현악을 즐겨 보세요.', '베토벤 교향곡 7번 2악장 주제를 들어보세요.', ''):
            self.assertEqual('', listening_spot(bad, self.row), bad)

    def test_general_advice_is_named_as_such(self):
        card = explain(self.row, '큰 편성의 관현악을 원하신 요청에 맞습니다.', False, True, '')
        self.assertTrue(card['listeningPoint'].startswith(GENERAL))
        card = explain(self.row, '큰 편성의 관현악을 원하신 요청에 맞습니다.', False, True, '1악장 첫머리의 독주 트럼펫을 들어보세요.')
        self.assertNotIn('listeningPoint', card)
        self.assertEqual(('큰 편성의 관현악을 원하신 요청에 맞습니다.', '1악장 첫머리의 독주 트럼펫을 들어보세요.'), (card['reason'], card['listen']))

    def test_a_stand_in_keeps_the_spot_but_not_the_reason(self):
        lead = dict(search('Conductor', 'x', composer='Mahler', workAliases=['Symphony No. 5']), reason='지휘자의 느린 해석이 요청에 맞습니다.',
                    listen='1악장 첫머리의 독주 트럼펫을 들어보세요.')
        result, _ = run([lead], 'discovery', '대편성 관현악 추천', {'Conductor': [dict(self.row, insteadOf='Conductor')]})
        self.assertEqual([('', lead['listen'])], [(a['reason'], a['listen']) for a in result['albums']])

    def test_a_stand_in_keeps_a_reason_about_the_composition(self):
        lead = dict(search('Conductor', 'x', composer='Mahler', workAliases=['Symphony No. 5']),
                    reason='낮은 금관이 두텁게 쌓이는 곡이라 요청에 맞습니다. 지휘자의 느린 템포 해석이 돋보입니다. Conductor가 뛰어납니다.')
        result, _ = run([lead], 'discovery', '대편성 관현악 추천', {'Conductor': [dict(self.row, insteadOf='Conductor')]})
        self.assertEqual('낮은 금관이 두텁게 쌓이는 곡이라 요청에 맞습니다.', result['albums'][0]['reason'])


class ConditionTests(unittest.TestCase):
    def test_excluded_names(self):
        for direction, names in (('브람스나 슈베르트 말고 덜 알려진 삼중주', ({'Brahms', 'Schubert'}, set())), ('카라얀은 제외하고 베토벤 교향곡 5번', (set(), {'karajan'})),
                                 ('말러처럼 큰 관현악, 말러는 말고', ({'Mahler'}, set())), ('브람스와 말러의 교향곡', (set(), set())), ('말러 5번 말고 6번', (set(), set()))):
            self.assertEqual(names, excluded_names(direction), direction)

    def test_an_excluded_composer_is_not_shown(self):
        rows = {'A': [album(1, 'Mahler: Symphony No. 6', 'A & Orchestra', 'Mahler: Symphony No. 6: I')],
                'B': [album(2, 'Strauss: Don Juan', 'B & Orchestra', 'Don Juan')]}
        result, _ = run([search('A', 'x', composer='Mahler', workAliases=['Symphony No. 6']), search('B', 'y', composer='Strauss', workAliases=['Don Juan'])],
                        'discovery', '말러처럼 큰 관현악, 말러는 말고', rows)
        self.assertEqual(['itunes-us-2'], [a['id'] for a in result['albums'] if a['catalogueOrigin'] == 'live'])

    def test_a_work_without_a_number_is_filled_with_other_performances(self):
        conductors = ['Alba Orr', 'Bela Nagy', 'Carlo Rossi', 'Dina Falk', 'Emil Sund', 'Fumio Abe', 'Greta Holm']
        songs = [dict(kind='song', trackName='La mer, L. 109: I. De l’aube à midi', artistName=f'{name} & {name.split()[1]} Symphony', collectionName='Debussy: La mer',
                      collectionId=n, collectionViewUrl=f'https://music.apple.com/us/album/{n}', collectionArtistName=f'{name} & {name.split()[1]} Symphony')
                 for n, name in enumerate(conductors, 1)]
        with patch.object(music, 'apple_search', return_value=songs), patch.object(music, 'collection_metadata', side_effect=lambda rows: list(rows.values())):
            found = music.titled_recordings('Debussy', ['La mer'])
        self.assertEqual(7, len(found))
        leads = [search(name, 'x', composer='Debussy', workAliases=['La mer']) for name in ('Alba Orr', 'Nobody Here')]
        with patch.object(music, 'titled_recordings', return_value=found):
            result, _ = run(leads, 'work_comparison', '드뷔시 바다의 여러 연주를 비교하고 싶어요', {'Alba Orr': found[:1]})
        self.assertEqual(7, result['diagnostics']['confirmed'])

    def test_a_whole_catalogue_question_survives_two_refusals(self):
        refused = music.CatalogueRefused('403')
        with music.discovery_budget(), patch.object(music.time, 'sleep'), patch.object(music, 'apple_search', side_effect=[refused, refused, []]) as lookup:
            self.assertEqual([], music.catalogue_recordings('Sibelius', 'Symphony No. 5'))
        self.assertEqual(3, lookup.call_count)
        with music.discovery_budget(4), patch.object(music, 'apple_search', side_effect=refused) as lookup:
            self.assertRaises(music.CatalogueRefused, music.titled_recordings, 'Debussy', ['La mer'])
        self.assertEqual(1, lookup.call_count)

    def test_refused_lookups_do_not_use_up_the_answers(self):
        from listening.discovery import MAX_CALLS, MAX_TRIES, _spent
        for calls, refused, spent in ((MAX_CALLS - 1, 0, False), (MAX_CALLS, 0, True), (MAX_CALLS + 3, 5, False), (MAX_TRIES, MAX_TRIES, True)):
            with patch.object(music, 'catalogue_calls', return_value=calls), patch.object(music, 'refused_calls', return_value=refused):
                self.assertEqual(spent, _spent(), (calls, refused))

    def test_a_listening_spot_stays_with_its_composition(self):
        spot = '첫머리의 독주 트럼펫을 들어보세요.'
        wrong = search('Van Cliburn', 'x', composer='Tchaikovsky', workAliases=['Piano Concerto No. 1'], listen=spot)
        rows = [album(n, 'Rachmaninoff: Piano Concerto No. 1', f'{name} & {name.split()[1]} Symphony', 'Piano Concerto No. 1 in F-Sharp Minor, Op. 1: I')
                for n, name in enumerate(('Alba Orr', 'Bela Nagy'), 1)]
        with patch.object(music, 'catalogue_recordings', return_value=rows):
            result, _ = run([wrong], 'work_comparison', '라흐마니노프 1번 피아노 협주곡', {})
        self.assertEqual([None, None], [a['listen'] or None for a in result['albums']])
        self.assertEqual(2, len(result['albums']))

    def test_a_wanted_year_is_asked_for_when_another_years_album_fills_the_answer(self):
        def row(ident, title):
            return dict(kind='song', trackName='Goldberg Variations, BWV 988: Aria', artistName='Glenn Gould', collectionName=title, collectionId=ident,
                        collectionViewUrl=f'https://music.apple.com/us/album/{ident}', collectionArtistName='Glenn Gould')
        early, late = row(1, 'Bach: Goldberg Variations (1955 Recording)'), row(2, 'Bach: Goldberg Variations (1981 Recording)')
        lead = search('Glenn Gould', 'Bach Goldberg Variations', composer='Bach', workAliases=['Goldberg Variations', 'BWV 988'])
        asked = []

        def songs(query, entity, limit=0):
            asked.append(query)
            return [early, late] if '1981' in query else [early]
        with music.discovery_budget(), patch.object(music, 'apple_search', side_effect=songs), \
                patch.object(music, 'collection_metadata', side_effect=lambda rows: list(rows.values())):
            result = select_recordings(dict(scope='exact_album', summary='', searches=[lead]),
                                       dict(direction='글렌 굴드가 1981년에 녹음한 바흐 골드베르크 변주곡', genre='', goals=[], include_heard=True),
                                       [], [], {}, False, [], 0, [], '', '', lambda note: {})
        self.assertEqual(['itunes-us-2'], [a['id'] for a in result['albums']])
        self.assertTrue(any('1981' in query for query in asked))

    def test_a_mixed_album_is_no_place_for_one_movement(self):
        rows = {'A': [album(1, 'Classical Favourites for Everyone', 'Various Artists', 'Piano Concerto No. 5: I')],
                'B': [album(2, 'Respighi: Pines of Rome', 'Various Artists', 'Pini di Roma: I')]}
        result, _ = run([search('A', 'x', composer='Beethoven', workAliases=['Piano Concerto No. 5']), search('B', 'y', composer='Respighi', workAliases=['Pini di Roma'])],
                        'discovery', '협주곡과 관현악 추천', rows)
        self.assertEqual(['itunes-us-2'], [a['id'] for a in result['albums'] if a['catalogueOrigin'] == 'live'])

    def test_a_summary_does_not_count_albums(self):
        from listening.requested import without_count
        self.assertEqual('말러는 뺐습니다.', without_count('후기 낭만 관현악 작품 3선입니다. 말러는 뺐습니다.'))

    def test_the_finlandia_hymn_is_no_orchestral_work(self):
        self.assertTrue(music.REDUCED.search('Finlandia-hymni'))
        self.assertFalse(music.REDUCED.search('Finlandia, Op. 26'))
