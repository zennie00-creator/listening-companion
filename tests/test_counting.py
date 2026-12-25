"""Live finds, stored references and unconfirmed albums are counted apart. Synthetic rows; no AI, no network."""
import unittest
from unittest.mock import patch

from listening import music
from listening.discovery import album_counts
from listening.explanation import GENERAL, explain, listening_spot
from listening.requested import asks_period, year_fits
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
