"""Failures seen in the real-AI run of 2026-12-25, rebuilt with synthetic rows."""
import unittest
from unittest.mock import patch

from listening import music
from listening.discovery import catalogue_lead
from listening.explanation import explain
from listening.identity import edition_keys, shared_edition
from listening.query import composers_in
from tests.test_engine import album, run, search


class RealPlanTests(unittest.TestCase):
    def test_cue_about_another_composer_is_dropped(self):
        brahms = album(1, 'Brahms: Symphony No. 4 (Live)', 'Los Angeles Philharmonic & Gustavo Dudamel')
        self.assertEqual('', explain(brahms, '듀다멜이 지휘한 말러 교향곡 4번의 활기찬 해석입니다.', False, True)['reason'])
        mahler = album(2, 'Mahler: Symphony No. 7', 'The Cleveland Orchestra & Pierre Boulez')
        self.assertEqual('', explain(mahler, '부레즈 지휘의 쇼스타코비치 7번 심포니 정교한 연주.', False, True)['reason'])
        cue = '베토벤을 의식한 브람스의 마지막 악장을 들어 보세요.'
        self.assertEqual(cue, explain(brahms, cue, False, True)['reason'])

    def test_prose_names_composers_without_reading_ordinary_words(self):
        self.assertEqual({'mahler', 'bach'}, composers_in('말러의 곡과 Bach'))
        self.assertEqual(set(), composers_in('라벨 표기와 리스트를 보세요. 피아니스트의 연주'))

    def test_numbered_work_without_a_composer(self):
        lead = catalogue_lead(search('Gustavo Dudamel', 'Symphony No. 4', reason='말러 교향곡 4번입니다.'))
        self.assertEqual(('Mahler', ['Symphony No. 4'], 'Mahler Symphony No. 4'), (lead['composer'], lead['workAliases'], lead['term']))
        self.assertTrue(catalogue_lead(search('Claudio Abbado', 'Symphony No. 9')).get('vague'))
        self.assertNotIn('vague', catalogue_lead(search('Seiji Ozawa', "Symphony No. 9 'From the New World'")))
        self.assertNotIn('vague', catalogue_lead(search('Taylor Swift', '1989')))
        result, _ = run([search('Claudio Abbado', 'Symphony No. 9', reason='느린 악장을 들어 보세요.')], 'discovery',
                            found={'Claudio Abbado': [album(1, 'Bruckner: Symphony No. 9', 'Claudio Abbado')]}, remaining=5)
        self.assertEqual([('Bruckner: Symphony No. 9', '')], [(a['title'], a['reason']) for a in result['albums']])

    def test_year_in_a_credit_is_not_searched(self):
        lead = catalogue_lead(search('Herbert von Karajan 1962 remaster', 'Beethoven Symphony No. 9 Karajan 1962'))
        self.assertEqual(('Herbert von Karajan', 'Beethoven Symphony No. 9'), (lead['artist'], lead['term']))

    def test_one_lead_can_fill_a_comparison(self):
        track = 'Symphony No. 9 in D Minor, Op. 125: I. Allegro'
        rows = [album(1, 'Nine', 'Karajan & BPO', track, trackReleaseYear='1963'),
                album(2, 'Nine again', 'Karajan & BPO', track, trackReleaseYear='1963'),
                album(3, 'Nine digital', 'Karajan & BPO', track, trackReleaseYear='1984'),
                album(4, 'Nine in Vienna', 'Karajan & Philharmonia', track, trackReleaseYear='1955')]
        lead = search('Karajan', 'Nine', composer='Beethoven', workAliases=['Symphony No. 9'])
        result, _ = run([lead], 'work_comparison', found={'Karajan': rows})
        self.assertEqual([('Nine', None), ('Nine in Vienna', None), ('Nine again', True), ('Nine digital', True)],
                         [(a['title'], a.get('sessionUnconfirmed')) for a in result['albums']])
        self.assertEqual(1, len(run([lead], 'exact_album', found={'Karajan': rows[:1]})[0]['albums']))

    def test_extra_singers_on_a_finale_are_not_another_performance(self):
        rows = [album(1, 'Nine', 'Karajan & BPO', 'Symphony No. 9: I. Allegro', trackReleaseYear='1984'),
                album(2, 'Box', 'Karajan & BPO', 'Symphony No. 9: IV. Presto', trackReleaseYear='1984',
                      matchedArtists='Karajan, BPO, Janet Perry & Wiener Singverein'),
                album(3, 'Other', 'Karajan & BPO', 'Symphony No. 9: IV. Presto', trackReleaseYear='1977',
                      matchedArtists='Karajan, BPO, Anna Tomowa-Sintow & Wiener Singverein')]
        lead = search('Karajan', 'Nine', composer='Beethoven', workAliases=['Symphony No. 9'])
        result, _ = run([lead], 'work_comparison', found={'Karajan': rows})
        self.assertEqual([('Nine', None), ('Box', True), ('Other', True)], [(a['title'], a.get('sessionUnconfirmed')) for a in result['albums']])
        self.assertFalse(shared_edition(edition_keys(rows[0]), edition_keys(album(4, 'V', 'Karajan & Philharmonia', 'Symphony No. 9: I'))))

    def test_requested_ensemble(self):
        found = {'Keith Jarrett': [album(1, 'The Köln Concert', 'Keith Jarrett')],
                 'Oscar Peterson Trio': [album(2, 'We Get Requests', 'Oscar Peterson Trio')],
                 'Art Tatum': [album(3, 'Piano Starts Here', 'Art Tatum')],
                 'Bill Evans': [album(4, 'Waltz for Debby', 'Bill Evans')]}
        leads = [search('Keith Jarrett', 'The Köln Concert'),
                 search('Oscar Peterson Trio', 'We Get Requests', reason='베이스 솔로를 들어 보세요.'),
                 search('Art Tatum', 'Piano Starts Here', reason='트리오 대신 솔로 피아노로 즐겨 보세요.'),
                 search('Bill Evans', 'Waltz for Debby')]
        result, _ = run(leads, 'discovery', direction='늦은 밤에 피아노 트리오를 듣고 싶어', found=found, remaining=5)
        # A solo album is no answer to a trio request. A leader's name alone settles nothing, so that one is not counted.
        self.assertEqual([('We Get Requests', None, None), ('Waltz for Debby', True, 'unsure')],
                         [(a['title'], a.get('ensembleUnconfirmed'), a.get('direction')) for a in result['albums']])
        self.assertEqual((1, 1), (result['diagnostics']['confirmed'], result['diagnostics']['unconfirmed_request']))
        plain, _ = run(leads[:1], 'discovery', direction='늦은 밤 재즈', found=found, remaining=5)
        self.assertNotIn('ensembleUnconfirmed', plain['albums'][0])

    def test_a_real_group_with_an_invented_title_is_looked_up_by_name(self):
        rows = [album(1, 'The Best of the Trio', 'Tord Gustavsen Trio'), album(2, 'Tord Alone', 'Tord Gustavsen'),
                album(3, 'Opening', 'Tord Gustavsen Trio')]
        leads = [search('Tord Gustavsen Trio', 'No Such Album'), search('Art Tatum', 'No Such Album Either')]
        with patch.object(music, 'apple_albums', return_value=rows) as lookup:
            result, _ = run(leads, 'discovery', direction='늦은 밤 피아노 트리오', found={}, remaining=5)
            self.assertEqual([('Opening', 'group', '')], [(a['title'], a['direction'], a['reason']) for a in result['albums']])
            self.assertEqual(['Tord Gustavsen Trio'], [c.args[0] for c in lookup.call_args_list])
            self.assertEqual([], run(leads, 'discovery', direction='늦은 밤 재즈', found={}, remaining=5)[0]['albums'])

    def test_summary_without_searches_is_an_explanation(self):
        with patch.object(music, 'ai_json', return_value=dict(summary='교향곡 99번은 없습니다.', searches=[])):
            plan = music.plan_searches('k', 'm', '모차르트 교향곡 99번', '', [], [])
        self.assertEqual(('교향곡 99번은 없습니다.', True), (plan['summary'], plan['clarification']))

    def test_refused_lead_is_asked_once_more(self):
        asked = []

        def refuse_once(title, artist, *_):
            asked.append(title)
            if title == 'A' and asked.count('A') == 1:
                raise music.CatalogueRefused('refused')
            return [album(len(asked), title, artist)]
        request = dict(direction='재즈', genre='재즈', goals=[], include_heard=True)
        from listening.discovery import select_recordings
        with music.discovery_budget(), patch.object(music, 'discover_album', side_effect=refuse_once), \
                patch.object(music, 'remaining_discovery_time', return_value=10.5):
            result = select_recordings(dict(scope='discovery', summary='', searches=[search('X Trio', 'A'), search('Y', 'B'), search('Z', 'C')]),
                                       request, [], [], {}, False, [], 0, [], '', '', lambda note: {})
        self.assertEqual(['A', 'A', 'B', 'C'], sorted(asked))
        self.assertEqual('A', asked[-1])
        self.assertEqual({'A', 'B', 'C'}, {a['title'] for a in result['albums']})
        self.assertEqual([], result['errors'])


class NamedPerformerTests(unittest.TestCase):
    def test_a_cue_may_name_only_performers_on_the_album(self):
        from listening.explanation import explain
        album = dict(id='itunes-us-1', title='Rachmaninov: Piano Concertos No. 1-4', provider='Apple Music',
                     artists='Vladimir Ashkenazy, André Previn & London Symphony Orchestra')
        for reason, kept in (('아쉬케나지의 음색을 들어 보세요. 피에르 불레즈, 래틀, 바렌보임과는 다른 느낌을 줍니다.', '아쉬케나지의 음색을 들어 보세요.'),
                             ('빈 필과 다른 현의 색을 들어 보세요.', '빈 필과 다른 현의 색을 들어 보세요.'),
                             ('2악장의 선율을 들어 보세요.', '2악장의 선율을 들어 보세요.')):
            self.assertEqual(kept, explain(album, reason, False, False)['reason'])


if __name__ == '__main__':
    unittest.main()
