"""Live finds, stored references and unconfirmed albums are counted apart. Synthetic rows; no AI, no network."""
import unittest
from unittest.mock import Mock, patch

from listening import music
from listening.discovery import album_counts, no_conductor, select_recordings
from listening.explanation import GENERAL, explain, listening_spot
from listening.requested import asks_period, work_version, year_fits
from listening.verify import excluded_names
from tests.test_engine import SOUND, album, run, search


START = '1악장 도입부에서 귀에 들어오는 소리 하나를 골라, 어떻게 이어지는지 따라가 보세요.'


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
        self.assertEqual(START, listening_spot('1악장 첫머리의 독주 트럼펫 뒤에 총주가 들어오는 순간을 들어보세요.', self.row))
        for bad in ('카라얀의 1악장 도입부를 들어보세요.', '1악장 도입부의 탁월한 녹음이 돋보입니다.', '풍부한 관현악을 즐겨 보세요.', '베토벤 교향곡 7번 2악장 주제를 들어보세요.', ''):
            self.assertEqual('', listening_spot(bad, self.row), bad)

    def test_general_advice_is_named_as_such(self):
        card = explain(self.row, '큰 편성의 관현악을 원하신 요청에 맞습니다.', False, True, '')
        self.assertTrue(card['listeningPoint'].startswith(GENERAL))
        card = explain(self.row, '큰 편성의 관현악을 원하신 요청에 맞습니다.', False, True, '1악장 첫머리의 독주 트럼펫을 들어보세요.')
        self.assertNotIn('listeningPoint', card)
        self.assertEqual(('큰 편성의 관현악을 원하신 요청에 맞습니다.', START), (card['reason'], card['listen']))

    def test_a_stand_in_keeps_the_spot_but_not_the_reason(self):
        lead = dict(search('Conductor', 'x', composer='Mahler', workAliases=['Symphony No. 5']), reason='지휘자의 느린 해석이 요청에 맞습니다.',
                    listen='1악장 첫머리의 독주 트럼펫을 들어보세요.')
        result, _ = run([lead], 'discovery', '대편성 관현악 추천', {'Conductor': [dict(self.row, insteadOf='Conductor')]})
        self.assertEqual([('', START)], [(a['reason'], a['listen']) for a in result['albums']])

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

    def test_a_whole_catalogue_question_is_asked_once_more(self):
        refused = music.CatalogueRefused('403')
        for answers, seconds, calls in (([refused, []], 30, 2), ([refused, refused], 30, 2), ([refused], 4, 1)):
            with music.discovery_budget(seconds), patch.object(music.time, 'sleep'), patch.object(music, 'apple_search', side_effect=answers) as lookup:
                if answers[-1] is refused:
                    self.assertRaises(music.CatalogueRefused, music.catalogue_recordings, 'Sibelius', 'Symphony No. 5')
                else:
                    self.assertEqual([], music.catalogue_recordings('Sibelius', 'Symphony No. 5'))
            self.assertEqual(calls, lookup.call_count)

    def test_a_listening_spot_stays_with_its_composition(self):
        spot = '첫머리의 독주 트럼펫을 들어보세요.'
        wrong = search('Van Cliburn', 'x', composer='Tchaikovsky', workAliases=['Piano Concerto No. 1'], listen=spot)
        rows = [album(n, 'Rachmaninoff: Piano Concerto No. 1', f'{name} & {name.split()[1]} Symphony', 'Piano Concerto No. 1 in F-Sharp Minor, Op. 1: I')
                for n, name in enumerate(('Alba Orr', 'Bela Nagy'), 1)]
        with patch.object(music, 'catalogue_recordings', return_value=rows):
            result, _ = run([wrong], 'work_comparison', '라흐마니노프 1번 피아노 협주곡', {})
        self.assertFalse(any('트럼펫' in a['listen'] for a in result['albums']))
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


class ClaimTests(unittest.TestCase):
    """Real AI sentences from the paid runs that were wrong, or that nothing in the catalogue supports."""
    concerto = album(1, 'Rachmaninoff: Piano Concerto No. 2', 'Alba Orr, Bela Nagy & London Symphony Orchestra', 'Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato')

    def test_what_the_ai_says_happens_is_never_shown(self):
        # The concerto opens with the piano alone.
        self.assertEqual(START, listening_spot('1악장 도입부의 현악과 호른 뒤 피아노 진입을 들어보세요.', self.concerto))
        for cue in ('1악장 첫 카덴차 뒤, 피아노와 관현악의 응답을 들어보세요.', '1악장 시작의 잔잔한 현악 위 바이올린 독주를 들어보세요.', '제1악장 코다에서 저음 현악과 금관이 함께 고조됩니다.'):
            shown = listening_spot(cue, self.concerto)
            self.assertTrue(shown.startswith('1악장'), cue)
            self.assertNotRegex(shown, ' 뒤| 위|카덴차|고조|응답|진입|독주')

    def test_no_cue_names_an_instrument(self):
        """The last paid check asked for trumpet and strings at the start of Sibelius 5, which the horns open, on nine albums."""
        sibelius = album(1, 'Sibelius: Symphony No. 5', 'Alba Orr & Oslo Philharmonic', 'Symphony No. 5 in E-Flat Major, Op. 82: I. Tempo molto moderato')
        self.assertEqual('〈Symphony No. 5〉 ' + START, listening_spot('〈Symphony No. 5〉 1악장 도입부, 트럼펫과 현악의 웅장함 주목', sibelius))
        self.assertEqual('2악장' + START[7:], listening_spot('2악장 ‘플루트의 노래’에서 목관 선율을 들어보세요.', sibelius))
        for track in (sibelius['matchedTrack'], 'Symphony No. 5: II. Andante', 'Symphony No. 5: III. Allegro'):
            self.assertNotRegex(explain(dict(sibelius, matchedTrack=track), '', True, True, '')['listeningPoint'], '현의|현악|금관|목관|타악')

    def test_the_line_on_top_is_the_apps_own(self):
        rows = {'Somebody Trio': [album(2, 'Jazz Night', 'Somebody Trio', 'Jordu')]}
        lead = search('Somebody Trio', 'Jazz Night')
        with patch.object(music, 'plan_searches', return_value=dict(searches=[], summary='')):
            result, _ = run([lead], 'discovery', '재즈 음반 추천', rows)
            with music.discovery_budget(), patch.object(music, 'discover_album', return_value=rows['Somebody Trio']):
                praised = select_recordings(dict(scope='discovery', summary='콘트라베이스와 심벌 소리가 돋보이는 재즈 피아노 트리오 음반 추천입니다.', searches=[lead]),
                                            dict(direction='재즈 음반 추천', genre='', goals=[], include_heard=True), [], [], {}, False, [], 0, [], '', '', lambda note: {})
        self.assertEqual('카탈로그에서 확인한 음반 1장입니다.', praised['plan']['summary'])
        self.assertEqual(result['plan']['summary'], praised['plan']['summary'])

    def test_a_line_up_needs_support_in_the_catalogue(self):
        guitar_trio = album(2, 'Jazz Night', 'Somebody Trio', 'Jordu')
        self.assertEqual('〈Jordu〉에서 귀에 들어오는 소리 하나를 골라, 어떻게 이어지는지 따라가 보세요.',
                         listening_spot('〈Jordu〉에서 피아노 솔로 뒤 베이스와 드럼의 주고받음을 들어보세요.', guitar_trio))
        gould = album(3, 'Bach: Goldberg Variations', 'Glenn Gould', 'Goldberg Variations, BWV 988: Aria')
        self.assertNotIn('하프시코드', listening_spot('〈Goldberg Variations〉 변주 15, 하프시코드의 독특한 음색 감상', gould))
        self.assertEqual('', explain(guitar_trio, '첼로가 더해진 소편성 재즈입니다.', False, False, '')['reason'])

    def test_a_piece_the_album_does_not_show_is_marked(self):
        row = album(2, 'Jazz Night', 'Somebody Trio', 'Jordu')
        for piece, movement in (('Jordu', ''), ('Cherokee', 'unconfirmed')):
            self.assertEqual(movement, explain(row, '', False, False, f'〈{piece}〉 도입부를 들어보세요.')['explanation']['suggestion']['movement'])


class ComparisonTests(unittest.TestCase):
    names = ('Alba Orr', 'Bela Nagy', 'Carlo Rossi')

    def compare(self, extra=(), direction='시벨리우스 교향곡 5번 여러 지휘자의 연주를 비교하고 싶어요', lengths=None):
        found = {n: [album(i, 'Sibelius: Symphony No. 5', f'{n} & {n.split()[1]} Symphony Orchestra', 'Symphony No. 5 in E-Flat Major, Op. 82: I. Tempo molto moderato')]
                 for i, n in enumerate(self.names, 1)}
        leads = [search(n, 'x', composer='Sibelius', workAliases=['Symphony No. 5'], reason=f'{n}의 해석은 역동적이며 템포가 빠릅니다. 호른 주제가 유명한 교향곡입니다.',
                        listen=cue) for n, cue in zip(self.names, ('3악장 후반의 호른 주제를 들어보세요.', '1악장 도입부의 목관을 들어보세요.', ''))]
        with patch.object(music, 'catalogue_recordings', return_value=list(extra)):
            return run(leads, 'work_comparison', direction, found, lengths=lengths)[0]

    def test_every_album_is_heard_at_the_same_place(self):
        result = self.compare()
        self.assertEqual('3악장 후반부에서 귀에 들어오는 소리 하나를 골라, 어떻게 이어지는지 따라가 보세요.', result['comparison']['listen'])
        self.assertEqual({result['comparison']['listen']}, {a['listen'] for a in result['albums']})
        self.assertFalse(any('listeningPoint' in a for a in result['albums']))

    def test_no_difference_between_performances_is_invented(self):
        result = self.compare()
        self.assertEqual('호른 주제가 유명한 교향곡입니다.', result['comparison']['work'])
        self.assertEqual({''}, {a['reason'] for a in result['albums']})

    def test_the_catalogue_states_how_long_a_movement_takes(self):
        lengths = {'itunes-us-1': [('Symphony No. 5: I. Tempo', 800), ('Symphony No. 5: III. Allegro', 552.4)],
                   'itunes-us-2': [('Symphony No. 5: III. Allegro', 300), ('Symphony No. 5: III. Misterioso', 200)]}
        shown = {a['id']: a.get('movementLength') for a in self.compare(lengths=lengths)['albums']}
        self.assertEqual({'itunes-us-1': dict(movement=3, seconds=552), 'itunes-us-2': None, 'itunes-us-3': None}, shown)

    def test_an_album_without_a_conductor_is_shown_apart(self):
        def row(ident, credit):
            return dict(album(ident, 'Sibelius: Symphony No. 5', credit, 'Symphony No. 5 in E-Flat Major, Op. 82: I'), lookedUp=True)
        result = self.compare([row(8, 'Various Artists'), row(9, 'Bergen Philharmonic Orchestra'), row(10, 'Dina Falk & Oslo Philharmonic Orchestra')])
        self.assertEqual({'itunes-us-8', 'itunes-us-9'}, {a['id'] for a in result['albums'] if a['direction'] == 'conductor'})
        self.assertEqual((4, 2), (result['diagnostics']['confirmed'], result['diagnostics']['no_conductor']))

    def test_whose_performance(self):
        def row(title, credit):
            return dict(title=title, artists=credit)
        for album_row, direction, comparing, missing in (
                (row('Rachmaninoff: Piano Concerto No. 2', 'Alba Orr & London Symphony Orchestra'), '지휘자별로', True, True),
                (row('Rachmaninoff: Piano Concerto No. 2', 'Alba Orr & London Symphony Orchestra'), '여러 연주', True, False),
                (row('Rachmaninoff: Piano Concerto No. 2', 'Alba Orr, Bela Nagy & London Symphony Orchestra'), '지휘자별로', True, False),
                (row('Mahler: Symphony No. 5', 'Vienna Philharmonic'), '말러 음반', False, False),
                (row('Sibelius: Symphony No. 5', 'Jean Sibelius & Oslo Philharmonic'), '여러 연주', True, True),
                (row('Beethoven: String Quartet No. 14', 'Budapest String Quartet'), '여러 연주', True, False)):
            self.assertEqual(missing, no_conductor(album_row, direction, comparing), (album_row, direction))

    def test_another_version_of_the_work_is_shown_apart(self):
        """The 1915 version of the symphony is other music; it was once counted among the usual performances."""
        early = dict(album(8, 'Sibelius: Symphony No. 5', 'Dina Falk & Oslo Philharmonic Orchestra', 'Symphony No. 5 in E-Flat Major, Op. 82 (1915 Version): III. Allegro'), lookedUp=True)
        result = self.compare([early])
        self.assertEqual({'itunes-us-8'}, {a['id'] for a in result['albums'] if a['direction'] == 'version'})
        self.assertEqual((3, 1), (result['diagnostics']['confirmed'], result['diagnostics']['other_version']))
        self.assertIn('작품의 다른 판본 1장', album_counts(result))
        asked = self.compare([early], '시벨리우스 교향곡 5번 1915년 판본과 다른 연주를 비교하고 싶어요')
        self.assertFalse(any(a['direction'] == 'version' for a in asked['albums']))

    def test_version_or_remaster(self):
        for title, version in (('Symphony No. 5 (1915 Version): I', '1915 Version'), ('La Mer (2004 Remastered Version)', ''), ('Symphony No. 5 (Final 1919 version)', ''),
                               ('Symphony No. 8 (2nd Version 1890)', '2nd Version'), ('Imagine (Live Version)', ''), ('Symphony No. 4 (Original Version)', 'Original Version')):
            self.assertEqual(version, work_version(dict(title=title)), title)

    def test_one_recording_has_no_target(self):
        row = album(1, 'Bach: Goldberg Variations (1981 Recording)', 'Glenn Gould', 'Goldberg Variations, BWV 988: Aria')
        lead = search('Glenn Gould', 'x', composer='Bach', workAliases=['Goldberg Variations'])
        result, _ = run([lead], 'exact_album', '글렌 굴드가 1981년에 녹음한 바흐 골드베르크 변주곡', {'Glenn Gould': [row]})
        self.assertEqual((1, True, None), tuple(result['diagnostics'][k] for k in ('confirmed', 'one_recording', 'target')))
        self.assertEqual((False, 6), tuple(self.compare()['diagnostics'][k] for k in ('one_recording', 'target')))


class AppleLimitTests(unittest.TestCase):
    def test_answers_are_remembered_and_the_minute_is_shared(self):
        """One gate for the whole app: two requests in one minute share the twenty questions."""
        gate, answer = music.AppleGate(limit=3), Mock(ok=True, status_code=200)
        answer.json.return_value = {'results': []}
        with patch('requests.get', return_value=answer) as get:
            with music.discovery_budget(gate=gate):
                for query in ('a', 'b', 'a'):
                    music.apple_search(query, 'album')
                self.assertEqual((2, 2), (get.call_count, music.catalogue_calls()))
            with music.discovery_budget(gate=gate):
                music.apple_search('c', 'album')
                self.assertRaises(music.AppleLimit, music.apple_search, 'd', 'album')
                self.assertEqual([], music.apple_search('b', 'album'))
            self.assertEqual((0, True), (gate.wait_for(0), 55 < gate.wait_for(1) <= 60))
        self.assertEqual(3, get.call_count)

    def test_a_refused_answer_is_not_remembered(self):
        gate, refused = music.AppleGate(), Mock(ok=False, status_code=403)
        with music.discovery_budget(gate=gate), patch('requests.get', return_value=refused) as get:
            for _ in range(2):
                self.assertRaises(music.CatalogueRefused, music.apple_search, 'a', 'album')
        self.assertEqual(2, get.call_count)

    def test_the_last_call_of_a_request(self):
        answer = Mock(ok=True, status_code=200)
        answer.json.return_value = {'results': []}
        with music.discovery_budget(), patch('requests.get', return_value=answer) as get:
            for n in range(music.REQUEST_CALLS):
                music.apple_search(str(n), 'album')
            self.assertRaises(music.AppleLimit, music.apple_search, 'one more', 'album')
        self.assertEqual(music.REQUEST_CALLS, get.call_count)

    def test_one_request_stops_at_its_own_limit(self):
        """Refusals and repeats count too. Nothing is asked in parallel."""
        leads = [search(f'Name{n}', f'x{n}', composer='Mahler', workAliases=[f'Symphony No. {n}']) for n in range(1, 10)]

        def refuse(*_):
            music._DISCOVERY.get()['calls'] += 1
            raise music.CatalogueRefused('403')
        with music.discovery_budget(), patch.object(music, 'discover_album', side_effect=refuse), patch.object(music, 'plan_searches') as more:
            result = select_recordings(dict(scope='discovery', summary='', searches=leads * 3), dict(direction='대편성 관현악', genre='', goals=[], include_heard=True),
                                       [], [], {}, False, [], 0, [], '', '', lambda note: {})
        self.assertLessEqual(result['diagnostics']['calls'], music.REQUEST_CALLS)
        more.assert_not_called()

    def test_a_search_by_the_listener_shares_the_limit(self):
        gate, answer = music.AppleGate(limit=3), Mock(ok=True, status_code=200)
        answer.json.return_value = {'results': []}
        with patch('requests.get', return_value=answer) as get:
            with music.discovery_budget(gate=gate):
                music.apple_search('a', 'album')
                music.apple_search('b', 'album')
            with music.shared_limit(gate):
                music.apple_albums('c')
                music.apple_albums('a')  # Answered before: no question to Apple.
                with self.assertRaisesRegex(music.AppleLimit, '초쯤 뒤'):
                    music.apple_albums('d')
            with music.discovery_budget(gate=gate):
                self.assertFalse(music.lookups_ready(1))
                self.assertRaises(music.AppleLimit, music.apple_search, 'e', 'album')
        self.assertEqual(3, get.call_count)

    def test_the_ai_is_not_asked_twice_when_nothing_can_be_looked_up(self):
        for left, asked in ((20, 1), (0, 0)):
            gate = music.AppleGate(limit=20)
            for _ in range(20 - left):
                gate.take()
            with music.discovery_budget(gate=gate), patch.object(music, 'discover_album', return_value=[]), \
                    patch.object(music, 'plan_searches', return_value=dict(searches=[], summary='')) as more:
                select_recordings(dict(scope='discovery', summary='', searches=[search('Nobody', 'x')]), dict(direction='차분한 음악', genre='', goals=[], include_heard=True),
                                  [], [], {}, False, [], 0, [], '', '', lambda note: {})
            self.assertEqual(asked, more.call_count, left)

    def test_a_named_work_is_still_looked_up_when_every_performer_is_refused(self):
        """Rehearsal of the last paid check: refused questions about single performers left none for the work itself."""
        rows = [album(n, 'Sibelius: Symphony No. 5', f'{name} & {name.split()[1]} Symphony Orchestra', 'Symphony No. 5 in E-Flat Major, Op. 82: I')
                for n, name in enumerate(('Alba Orr', 'Bela Nagy', 'Carlo Rossi'), 1)]

        def refuse(*_):
            music._DISCOVERY.get()['calls'] += 1
            raise music.CatalogueRefused('403')
        leads = [search(f'Nobody {n}', 'Sibelius Symphony No. 5') for n in range(20)]
        with music.discovery_budget(), patch.object(music, 'discover_album', side_effect=refuse), patch.object(music, 'catalogue_recordings', return_value=rows), \
                patch.object(music, 'apple_search', side_effect=refuse), patch.object(music, 'track_lengths', return_value={}), patch.object(music, 'plan_searches') as more:
            result = select_recordings(dict(scope='work_comparison', summary='', searches=leads), dict(direction='시벨리우스 교향곡 5번의 서로 다른 녹음을 비교해서 듣고 싶어.', genre='클래식', goals=[], include_heard=True),
                                       [], [], {}, False, [], 0, [], '', '', lambda note: {})
        self.assertEqual(3, result['diagnostics']['confirmed'])
        more.assert_not_called()
