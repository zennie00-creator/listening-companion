"""Engine boundaries with synthetic catalogue rows. No AI, no network."""
import json
import time
import unittest
from unittest.mock import MagicMock, patch

from listening import music
from listening.candidates import Candidate, compare_local
from listening.discovery import choose, lead_identity, select_recordings
from listening.explanation import explain
from listening.identity import edition_keys, recorded_year, shared_edition, soloists, work_keys
from listening.query import catalogue_english, search_terms
from scripts.qa_roon import album_observations

SOUND = '새로운 대편성 관현악의 타격감과 잔향'


def album(ident, title, credits, track='', **extra):
    return dict(dict(id=f'itunes-us-{ident}', title=title, artists=credits, matchedTrack=track, matchedArtists=credits,
                     provider='Apple Music', country='US', url=f'https://music.apple.com/us/album/{ident}'), **extra)


def search(artist, term, **extra):
    return dict(dict(term=term, artist=artist, reason='', basisIds=[]), **extra)


def entry(row, artist='Conductor', composer='Beethoven', aliases=('Symphony No. 9',), lead=None):
    lead = lead or lead_identity(search(artist, 'x', composer=composer, workAliases=list(aliases)))
    return dict(album=row, lead=lead, search=search(artist, 'x'))


def run(searches, scope, direction='비교', found=None, notes=(), include_heard=True, remaining=10.5, metadata=None, local=None, lengths=None, **extra):
    request = dict(direction=direction, genre='클래식', goals=[], include_heard=include_heard)
    with music.discovery_budget() as trace, patch.object(music, 'remaining_discovery_time', return_value=remaining), \
            patch.object(music, 'work_recordings', side_effect=lambda term, artist, *_: found.get(artist, [])), \
            patch.object(music, 'work_tracks', side_effect=lambda term, artist, *_: {a['id']: a for a in found.get(artist, [])}), \
            patch.object(music, 'open_work_tracks', side_effect=lambda term, artist, *_: {a['id']: a for a in found.get(artist, [])}), \
            patch.object(music, 'apple_search', return_value=[]), patch.object(music, 'track_lengths', return_value=lengths or {}), \
            patch.object(music, 'collection_metadata', side_effect=metadata or (lambda rows: list(rows.values()))), \
            patch.object(music, 'discover_album', side_effect=lambda title, artist, *_: found.get(artist, [])), \
            patch.object(music, 'release_track', return_value={}):
        result = select_recordings(dict(scope=scope, searches=searches, summary='', **extra), request, list(notes), [], {}, False,
                                   [], 0, [], '', '', lambda note: note['album'], local=local)
    return result, trace


class IdentityTests(unittest.TestCase):
    def test_composer_prefix_does_not_merge_different_works(self):
        fifth = album(1, 'Beethoven: No. 5', 'Karajan & BPO', 'Beethoven: Symphony No. 5: I. Allegro')
        ninth = album(2, 'Beethoven: No. 9', 'Karajan & BPO', 'Beethoven: Symphony No. 9: IV. Finale')
        self.assertFalse(shared_edition(edition_keys(fifth), edition_keys(ninth)))
        self.assertFalse(work_keys('', ['Strauss: Don Juan']) & work_keys('', ['Strauss: Also sprach Zarathustra']))

    def test_one_work_in_several_spellings(self):
        for composer, names in {
            'Dvořák': ['Symphony No. 9 "From the New World"', 'Symphony No.9 in E Minor, Op. 95: I', 'Sinfonie Nr. 9', '교향곡 9번 E단조'],
            'Igor Stravinsky': ['The Rite of Spring', 'Le Sacre du printemps: Part I', 'Stravinsky: Rite of Spring'],
        }.items():
            keys = [work_keys(composer, [name]) for name in names]
            self.assertTrue(all(k and k == keys[0] for k in keys), keys)
        self.assertEqual(work_keys('Gustav Mahler', ['Symphony No. 2']), work_keys('말러', ['교향곡 2번 C단조 부활']))

    def test_numbered_suites_and_keys_stay_separate(self):
        self.assertFalse(work_keys('Bach', ['Cello Suite No. 1']) & work_keys('Bach', ['Cello Suite No. 2']))
        self.assertFalse(work_keys('Schubert', ['String Quartet in A Minor']) & work_keys('Schubert', ['String Quartet in C']))
        self.assertFalse(work_keys('Beethoven', ['Op. 27 No. 1']) & work_keys('Beethoven', ['Op. 27 No. 2']))

    def test_recording_year_needs_performance_wording(self):
        for title, year in [('Symphony (Recorded October 1962)', '1962'), ('Symphony (Live in Tokyo, 1977)', '1977'),
                            ('Symphony (1977 Recording)', '1977'), ('Symphony (Live) [2019 Remaster]', ''),
                            ('Symphony (Recorded 1961-1962)', ''), ('The 1955 & 1981 Recordings', ''),
                            ('1812 Overture (Live)', ''), ('Symphony (1977)', '')]:
            self.assertEqual(recorded_year(dict(title=title)), year, title)

    def test_missing_year_is_unknown_not_a_new_session(self):
        track = 'Symphony No. 9: IV. Finale'
        dated = edition_keys(album(1, 'Nine (Recorded 1962)', 'Karajan & BPO', track))
        undated = edition_keys(album(2, 'Best of Nine', 'BPO & Karajan', track))
        later = edition_keys(album(3, 'Nine (Recorded 1977)', 'Karajan & BPO', track))
        self.assertEqual(shared_edition(dated, undated), 'unknown')
        self.assertEqual(shared_edition(dated, later), '')
        self.assertEqual(shared_edition(dated, dated), 'same')

    def test_shared_orchestra_is_not_a_shared_conductor(self):
        self.assertFalse(soloists('Karajan & Berliner Philharmoniker') & soloists('Claudio Abbado, Berliner Philharmoniker'))
        self.assertTrue(soloists('Karajan & Berliner Philharmoniker') & soloists('Wiener Philharmoniker & Karajan'))


class SelectionTests(unittest.TestCase):
    def test_choose_is_repeatable_and_keeps_earlier_choices(self):
        pool = [entry(album(i, f'A{i}', f'Conductor {i}', 'Symphony No. 9: I')) for i in range(5)]
        full, _ = choose(pool, False)
        self.assertEqual(len(full), 3)
        self.assertEqual(choose(pool[:2], False)[0], full[:2])
        self.assertEqual(choose(pool, False)[0], full)

    def test_reissue_without_a_session_is_reported_not_counted(self):
        track = 'Symphony No. 9: IV. Finale'
        rows = [album(1, 'Nine (Recorded 1962)', 'Karajan & BPO', track), album(2, 'Best of Nine', 'Karajan & BPO', track),
                album(3, 'Nine (Recorded 1977)', 'Karajan & BPO', track)]
        leads = [search('Karajan', 'Nine', composer='Beethoven', workAliases=['Symphony No. 9']) for _ in range(3)]
        result, trace = run(leads, 'artist_focus', found={'Karajan': rows})
        self.assertEqual([(a['recordedYear'], a.get('direction')) for a in result['albums']], [('1962', None), ('1977', None), ('', 'session')])
        self.assertEqual((2, 1), (result['diagnostics']['confirmed'], result['diagnostics']['unconfirmed_sessions']))
        self.assertEqual([a['metadata']['session_basis'] for a in result['albums']][:2], ['catalogue text'] * 2)
        self.assertTrue(any('session unverified' in e.get('reason', '') for e in trace))

    def test_possible_sessions_are_labelled_and_never_counted(self):
        track = 'Symphony No. 9: IV. Finale'
        rows = [album(i, 'Nine', 'Karajan & BPO', track, trackReleaseYear=year)
                for i, year in enumerate(('1984', '1984', '1977', '1963'), 1)]
        rows = [dict(row, title=f'Nine {row["id"]}') for row in rows]
        lead = search('Karajan', 'Nine', composer='Beethoven', workAliases=['Symphony No. 9'])
        result, _ = run([lead, dict(lead)], 'artist_focus', found={'Karajan': rows})
        # A release year neither adds a candidate nor hides one: 1984 stands beside 1984.
        self.assertEqual([(a['trackReleaseYear'], a.get('direction')) for a in result['albums']],
                         [('1984', None), ('1984', 'session'), ('1977', 'session'), ('1963', 'session')])
        self.assertEqual((1, 3), (result['diagnostics']['confirmed'], result['diagnostics']['unconfirmed_sessions']))
        self.assertFalse(any(a['metadata']['session'] for a in result['albums']))
        note = dict(id='n', albumId=rows[0]['id'], album=rows[0])
        result, _ = run([lead], 'artist_focus', found={'Karajan': rows}, notes=[note], include_heard=False)
        self.assertEqual(result['albums'], [])

    def test_heard_work_does_not_hide_other_works_by_the_same_performers(self):
        heard = album(1, 'Beethoven 5', 'Karajan & BPO', 'Beethoven: Symphony No. 5: I. Allegro')
        other = album(2, 'Beethoven 9', 'Karajan & BPO', 'Beethoven: Symphony No. 9: IV. Finale')
        note = dict(id='n', albumId=heard['id'], album=heard)
        lead = search('Karajan', 'Nine', composer='Beethoven', workAliases=['Symphony No. 9'])
        result, _ = run([lead], 'artist_focus', found={'Karajan': [other]}, notes=[note], include_heard=False)
        self.assertEqual([a['id'] for a in result['albums']], [other['id']])

    def test_broad_discovery_rejects_a_conductor_repeated_through_the_orchestra(self):
        found = {'Karajan': [album(1, 'One', 'Karajan & Berliner Philharmoniker')],
                 'Wiener Philharmoniker': [album(2, 'Two', 'Wiener Philharmoniker & Karajan')],
                 'Abbado': [album(3, 'Three', 'Abbado & Berliner Philharmoniker')]}
        result, _ = run([search(a, t) for a, t in [('Karajan', 'One'), ('Wiener Philharmoniker', 'Two'), ('Abbado', 'Three')]],
                        'discovery', found=found)
        self.assertEqual([a['title'] for a in result['albums']], ['One', 'Three'])
        self.assertEqual(result['diagnostics']['rejected'], {'same principal': 1})
        self.assertIn('supplemental plan skipped', result['diagnostics']['shortage'])

    def test_every_route_carries_the_contract_and_references_are_not_live(self):
        result, _ = run([search('Nobody', 'Missing')], 'discovery', SOUND, found={})
        self.assertEqual(len(result['albums']), 3)
        self.assertEqual((result['diagnostics']['live'], result['diagnostics']['reference']), (0, 3))
        for card in result['albums']:
            self.assertEqual((card['catalogueOrigin'], card['metadata']['evidence']), ('reference', 'reference'))
            self.assertEqual(card['metadata']['observed_at'], '')
            self.assertTrue(card['metadata']['checked_at'])

    def test_reference_shelf_prefers_a_work_not_already_shown(self):
        live = album(9, 'Mahler 2', 'Someone New', 'Symphony No. 2 in C Minor: I', verifiedComposer='mahler')
        lead = search('Someone New', 'Mahler 2', composer='Mahler', workAliases=['Symphony No. 2'])
        result, _ = run([lead], 'discovery', SOUND, found={'Someone New': [live]})
        self.assertEqual([a['catalogueOrigin'] for a in result['albums']], ['live', 'reference', 'reference'])
        self.assertIn('4번', result['albums'][1]['referenceWork'])

    def test_provider_outage_and_empty_search_are_different_shortages(self):
        result, _ = run([search('Nobody', 'Missing')], 'discovery', found={})
        self.assertIn('no catalogue match', result['diagnostics']['shortage'])
        with patch.object(music, 'discover_album', side_effect=music.MusicError('down')), \
                patch.object(music, 'remaining_discovery_time', return_value=10.5):
            result = select_recordings(dict(scope='discovery', searches=[search('A', 'B')]),
                                       dict(direction='x', genre='', goals=[], include_heard=True), [], [], {}, False,
                                       [], 0, [], '', '', lambda n: {})
        self.assertIn('provider error', result['diagnostics']['shortage'])
        self.assertNotIn('no catalogue match', result['diagnostics']['shortage'])


class WideDiscoveryTests(unittest.TestCase):
    def test_sequel_is_not_the_requested_album(self):
        def rows(*titles):
            return lambda query, provider: [dict(title=t, artists='Robert Glasper') for t in titles]
        self.assertEqual(music.discover_album('Black Radio', 'Robert Glasper', rows('Black Radio 2 (Deluxe)', 'Black Radio III')), [])
        self.assertEqual(music.discover_album('Black Radio', 'Robert Glasper', rows('Black Radio 2', 'Black Radio (Deluxe)'))[0]['title'],
                         'Black Radio (Deluxe)')
        for title, found in [('Black Radio', 'Black Radio Recovered - The Remix EP')]:
            self.assertEqual(music.discover_album(title, 'Robert Glasper', rows(found)), [], found)
        for title, found in [('Mahler: Symphony No. 2', 'Mahler: Symphony No. 2 "Resurrection"'),
                             ('Symphony No. 9', 'Symphony No. 9 in D Minor'), ('The Planets', 'Holst: The Planets'),
                             ('Time Out', 'Time Out (50th Anniversary Legacy Edition)'), ('Respighi', 'Respighi: Pines of Rome')]:
            self.assertTrue(music.discover_album(title, 'Robert Glasper', rows(found)), found)
        self.assertTrue(music.contains_name('Lutosławski: Symphony No. 3', 'Lutoslawski'))

    def leads(self, count=9):
        return [search(f'Performer {i}', f'Album {i}', direction=music.DIRECTIONS[i // 3]) for i in range(count)]

    def found(self, count=9):
        return {f'Performer {i}': [album(i + 1, f'Album {i}', f'Performer {i}')] for i in range(count)}

    def test_open_request_offers_nine_and_precise_request_stays_at_three(self):
        result, _ = run(self.leads(), 'discovery', found=self.found())
        self.assertEqual(len(result['albums']), 9)
        self.assertEqual({d: sum(a['direction'] == d for a in result['albums']) for d in music.DIRECTIONS},
                         dict(close=3, step=3, new=3))
        precise, _ = run(self.leads(), 'artist_focus', found=self.found())
        self.assertEqual(len(precise['albums']), 3)

    def test_count_is_not_filled_with_repeats_or_missing_albums(self):
        found = self.found(4)
        found['Performer 3'] = [album(20, 'Another', 'Performer 0 & Some Orchestra')]
        result, _ = run(self.leads(), 'discovery', found=found)
        self.assertEqual([a['title'] for a in result['albums']], ['Album 0', 'Album 1', 'Album 2'])
        self.assertIn('no catalogue match', result['diagnostics']['shortage'])

    def test_call_limit_keeps_every_direction(self):
        with patch.object(music, 'catalogue_calls', side_effect=[0, 0, 0, 99, 99, 99, 99]):
            result, _ = run(self.leads(), 'discovery', found=self.found())
        self.assertEqual({a['direction'] for a in result['albums']}, set(music.DIRECTIONS))
        self.assertIn('call limit', result['diagnostics']['shortage'])

    def test_release_credits_are_fetched_once_and_recheck_repeats(self):
        names = ['Alpha', 'Beta', 'Gamma']
        leads = [search(n, n, composer=n + 'sky', workAliases=['Symphony No. 1'], direction='close') for n in names]
        found = {n: [album(i, n, n, 'Symphony No. 1', verifiedWork=n)] for i, n in enumerate(names, 1)}
        calls = []

        def metadata(rows):
            calls.append(list(rows))
            return [dict(row, artists='Full ' + row['artists']) for row in rows.values()][:2]
        result, _ = run(leads, 'discovery', found=found, metadata=metadata)
        self.assertEqual(calls, [['itunes-us-1', 'itunes-us-2', 'itunes-us-3']])
        self.assertEqual([a['artists'] for a in result['albums']], ['Full Alpha', 'Full Beta'])
        result, _ = run(leads, 'discovery', found=found, metadata=music.MusicError('down'))
        self.assertEqual([a['releaseCreditUnconfirmed'] for a in result['albums']], [True] * 3)

    def test_plan_keeps_nine_leads_only_for_open_requests(self):
        rows = [dict(term=f'T{i}', artist=f'A{i}', direction='close' if i else 'invented') for i in range(12)]
        for scope, count in (('discovery', 9), ('work_comparison', 4)):
            with patch.object(music, 'ai_json', return_value=dict(scope=scope, searches=rows)):
                plan = music.plan_searches('k', 'm', 'x', '', [], [])
            self.assertEqual(len(plan['searches']), count)
            self.assertNotIn('direction', plan['searches'][0])
            self.assertEqual('direction' in plan['searches'][1], scope == 'discovery')

    def test_roon_finds_stay_in_their_own_group(self):
        def seen(title, credits):
            return Candidate.browse_album(dict(item_key='k', title=title, subtitle=credits), 'now')
        local = [seen('Album 0', '[[4|Performer 0]]'), seen('Local', 'Someone'), seen('Local', 'Someone'), seen('No credit', '')]
        result, _ = run(self.leads(), 'discovery', found=self.found(), local={'q': local})
        self.assertEqual([(g['title'], g['ownership'], g['session']) for g in result['local']], [('Local', 'unverified', 'unverified')])
        self.assertEqual((len(result['albums']), result['diagnostics']['live']), (9, 9))
        without, _ = run(self.leads(), 'discovery', found=self.found())
        self.assertEqual([a['id'] for a in without['albums']], [a['id'] for a in result['albums']])
        self.assertEqual(without['local'], [])
        many = {q: [seen(f'{q}{i}', 'Someone') for i in range(40)] for q in 'ab'}
        result, _ = run(self.leads(), 'discovery', found=self.found(), local=many)
        self.assertEqual([g['title'] for g in result['local'][:4]], ['a0', 'b0', 'a1', 'b1'])
        self.assertEqual((len(result['local']), result['local'][1]['query']), (80, 'b'))


class SlowPlanTests(unittest.TestCase):
    def plan(self, count=9):
        rows = [dict(term=f'T{i}', albumTitle=f'T{i}', artist=f'A{i}', direction=music.DIRECTIONS[i % 3], reason='들어 \\"보세요\\"')
                for i in range(count)]
        return json.dumps(dict(summary='여러 방향', scope='discovery', searches=rows), ensure_ascii=False)

    def ask(self, text, seconds=5, end='response.completed', stall=0, status=200):
        def lines():
            for i in range(0, len(text), 40):
                yield ('data: ' + json.dumps(dict(type='response.output_text.delta', delta=text[i:i + 40]))).encode()
            time.sleep(stall)
            yield ('data: ' + json.dumps(dict(type=end))).encode()
        response = MagicMock(ok=status == 200, status_code=status)
        response.iter_lines = lines
        response.__enter__.return_value = response
        with music.discovery_budget(), patch('requests.post', return_value=response) as post, \
                patch.object(music, 'discovery_timeout', return_value=seconds):
            plan = music.plan_searches('k', 'm', 'x', '', [], [])
        self.assertTrue(post.call_args.kwargs['json']['stream'])
        return plan

    def test_complete_plan_is_not_partial(self):
        plan = self.ask(self.plan())
        self.assertEqual((len(plan['searches']), plan.get('partial')), (9, None))

    def test_deadline_keeps_complete_leads_and_drops_the_open_one(self):
        text = self.plan()
        started = time.monotonic()
        plan = self.ask(text[:text.index('"T5"', text.index('"T5"') + 1) + 8], seconds=.3, stall=1.5)
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual([s['term'] for s in plan['searches']], ['T0', 'T1', 'T2', 'T3', 'T4'])
        self.assertEqual({s['direction'] for s in plan['searches']}, set(music.DIRECTIONS))
        self.assertEqual((plan['partial'], plan['scope'], plan['summary']), (True, 'discovery', '여러 방향'))
        found = {f'A{i}': [album(i + 1, f'T{i}', f'A{i}')] for i in range(9)}
        request = dict(direction='x', genre='', goals=[], include_heard=True)
        with patch.object(music, 'discover_album', side_effect=lambda t, a, *_: found[a]), music.discovery_budget():
            result = select_recordings(plan, request, [], [], {}, False, [], 0, [], '', '', lambda n: {})
        self.assertEqual(len(result['albums']), 5)
        self.assertIn('plan time', result['diagnostics']['shortage'])

    def test_output_limit_keeps_complete_leads(self):
        plan = self.ask(self.plan()[:-60], end='response.incomplete')
        self.assertEqual((len(plan['searches']), plan['partial']), (8, True))

    def test_nothing_usable_is_still_an_error(self):
        for text, status in (('{"summary": "x", "searches": [{"term": "T', 200), ('', 200), ('', 500)):
            with self.assertRaises(music.MusicError):
                self.ask(text, end='response.incomplete', status=status)


class ExplanationTests(unittest.TestCase):
    def test_track_task_names_strings_only_for_orchestral_requests(self):
        for track in ('So What', 'Blue in Green: Andante', 'Finale'):
            self.assertNotRegex(music.track_experiment(track), '현의|현악')
            self.assertRegex(music.track_experiment(track, True), '현의|현악')
        self.assertNotIn('종소리', music.track_experiment('Isabella'))

    def test_cue_for_another_work_is_dropped_and_other_movement_is_marked(self):
        row = album(1, 'Mahler', 'A', 'Symphony No. 2 in C Minor: I. Allegro')
        self.assertEqual(explain(row, '교향곡 5번 4악장 도입부를 비교해 보세요.', True, True)['reason'], '')
        card = explain(row, '4악장 도입부에서 목소리를 따라가 보세요.', True, True)
        self.assertEqual(('', 'unconfirmed'), (card['reason'], card['explanation']['suggestion']['movement']))
        self.assertTrue(card['listen'].startswith('4악장 도입부에서 '))
        first = explain(row, '1악장 도입부에서 저음 현을 따라가 보세요.', True, True)
        self.assertEqual(first['explanation']['suggestion']['movement'], 'confirmed')

    def test_sound_verdict_is_removed_without_a_sound_request(self):
        card = explain(album(1, 'A', 'B'), '피아노 선율이 느린 곡입니다. 최고의 음질로 녹음되었습니다.', False, False)
        self.assertEqual(card['reason'], '피아노 선율이 느린 곡입니다.')

    def test_review_of_another_work_is_not_evidence_for_this_track(self):
        base = album(1387028462, 'Beethoven: Symphonies Nos. 1–9', 'LSO & Haitink', verifiedComposer='beethoven')
        fourth = explain(dict(base, matchedTrack='Symphony No. 4 in B-Flat Major: I'), '', True, True)['explanation']
        ninth = explain(dict(base, matchedTrack='Symphony No. 9 in D Minor: I'), '', True, True)['explanation']
        self.assertIn('review', [f['kind'] for f in fourth['facts']])
        self.assertNotIn('review', [f['kind'] for f in ninth['facts']])
        self.assertIn('sound', ninth['unverified'])
        self.assertEqual(music.session_year(dict(base, matchedTrack='Symphony No. 4: I')), ('2006', 'dated reference'))
        self.assertEqual(music.session_year(dict(base, matchedTrack='Symphony No. 9: I')), ('', ''))

    @patch('requests.get')
    def test_example_track_is_not_proof_of_the_requested_work(self, get):
        rows = [dict(kind='song', collectionId=1, trackName=name, artistName='Orchestra')
                for name in ('The Firebird: Finale', 'The Rite of Spring: Dance')]
        get.return_value.json.return_value = {'results': rows}
        named = music.release_track({'id': 'itunes-us-1'}, 'Orchestra', ('Rite — Orchestra', 'The Rite of Spring'))
        self.assertEqual((named['matchedTrack'], named['trackNamesTitle']), (rows[1]['trackName'], True))
        example = dict(album(1, 'Showpieces', 'Orchestra'), **music.release_track({'id': 'itunes-us-1'}, 'Orchestra', ('Showpieces',)))
        self.assertEqual(Candidate.catalogue(example).evidence, 'release')


class CatalogueLanguageTests(unittest.TestCase):
    def test_known_names_become_catalogue_spelling(self):
        for korean, english in {
            '말러 교향곡 2번': 'Mahler Symphony No. 2', '말러 교향곡 제2번 부활': 'Mahler Symphony No. 2 Resurrection',
            '카라얀 베토벤 교향곡 9번': 'Karajan Beethoven Symphony No. 9', '스트라빈스키 불새': 'Stravinsky Firebird',
            '라흐마니노프 피아노 협주곡 2번': 'Rachmaninoff Piano Concerto No. 2', '바흐 골드베르크 변주곡': 'Bach Goldberg Variations',
        }.items():
            self.assertEqual(catalogue_english(korean), english)
            self.assertEqual(search_terms(korean), [english, korean])
        self.assertEqual(search_terms('Mahler 2'), ['Mahler 2'])

    def test_unknown_korean_is_never_half_translated(self):
        for text in ('모르는가수 교향곡 2번', '피아니스트 연주', '말러를 좋아하는 밤'):
            self.assertEqual(catalogue_english(text), '')
            self.assertEqual(search_terms(text), [text])

    def test_korean_plan_is_searched_and_compared_in_catalogue_spelling(self):
        row = album(1, 'Mahler 2', 'Gilbert Kaplan', 'Symphony No. 2: I')
        lead = search('길버트 카플란', '말러 교향곡 2번', composer='말러', workAliases=['교향곡 2번'])
        with patch.object(music, 'work_recordings', return_value=[row]) as lookup, music.discovery_budget():
            result = select_recordings(dict(scope='work_comparison', searches=[lead]),
                                       dict(direction='말러', genre='', goals=[], include_heard=True), [], [], {}, False,
                                       [], 0, [], '', '', lambda n: {})
        self.assertEqual(lookup.call_args.args, ('Mahler Symphony No. 2', 'Gilbert Kaplan', ['Symphony No. 2'], 'Mahler'))
        self.assertEqual(len(result['albums']), 1)

    def test_unknown_korean_credit_gets_one_original_lookup(self):
        result, _ = run([search('모르는 연주자', 'Album')], 'discovery', found={})
        self.assertIn('unresolved credit', result['diagnostics']['shortage'])
        found = {'모르는 연주자': [album(1, 'Album', '모르는 연주자')]}
        result, _ = run([search('모르는 연주자', 'Album')], 'discovery', found=found)
        self.assertEqual(len(result['albums']), 1)


class ContractTests(unittest.TestCase):
    def test_display_text_cannot_claim_identity(self):
        shown = Candidate.browse_album(dict(item_key='1:2', title='T', subtitle=None), 'now')
        self.assertEqual((shown.id_scope, shown.evidence, shown.credits), ('session', 'display', ''))
        for claim in (dict(recording_id='x'), dict(work='x'), dict(session='1962', session_basis='x')):
            with self.assertRaises(ValueError):
                Candidate('Roon Browse', '1', 'T', 'C', **claim)
        with self.assertRaises(ValueError):
            Candidate('Apple Music', '1', 'T', 'C', evidence='track', session='1962')

    def test_roon_markup_and_known_spellings_still_need_every_name(self):
        card = Candidate.catalogue(album(1, 'Mahler: Symphony No. 2', 'Vienna Philharmonic & Sir Georg Solti'))
        def seen(*credits):
            return [Candidate.browse_album(dict(item_key=str(i), title=card.title, subtitle=c), 'now') for i, c in enumerate(credits)]
        def verdict(*credits):
            row = compare_local([card], seen(*credits))[0]
            return row['roon_display_match'], row['roon_partial_match']
        self.assertEqual(seen('[[12|Georg Solti]] / [[3|Wiener Philharmoniker]]')[0].credits, 'Georg Solti / Wiener Philharmoniker')
        self.assertEqual(verdict('[[12|Georg Solti]] / [[3|Wiener Philharmoniker]]'), (True, False))
        self.assertEqual(verdict('[[12|Georg Solti]]'), (False, True))
        self.assertEqual(verdict('Georg Solti', 'Georg Solti, Vienna Philharmonic, A Singer'), (False, False))
        self.assertEqual(verdict('Wiener Philharmoniker'), (False, False))
        self.assertEqual(verdict('Georg Solti, Chicago Symphony Orchestra'), (False, False))
        self.assertEqual(verdict('Another Conductor'), (False, False))

    def test_honorific_or_orchestra_spelling_is_not_a_new_performance(self):
        track = 'Symphony No. 9: IV'
        self.assertEqual(shared_edition(edition_keys(album(1, 'A', 'Sir Georg Solti & Wiener Philharmoniker', track)),
                                        edition_keys(album(2, 'B', 'Vienna Philharmonic & Georg Solti', track))), 'unknown')

    def test_one_roon_album_found_by_two_queries_is_one_observation(self):
        item = dict(title='Debut', subtitle='Trio', hint='list')
        rows = [dict(query=q, path=['search', 'Albums'], list=dict(title='Albums'), observedAt='now',
                     items=[dict(item, item_key=q)]) for q in ('a', 'b')]
        card = Candidate.catalogue(album(1, 'Debut', 'Trio'))
        self.assertTrue(compare_local([card], album_observations(rows, 'Albums'))[0]['roon_display_match'])
        rows[0]['items'].append(dict(item, item_key='other'))
        self.assertFalse(compare_local([card], album_observations(rows, 'Albums'))[0]['roon_display_match'])
        self.assertTrue(compare_local([card], album_observations(rows, 'Albums', 'b'))[0]['roon_display_match'])
        self.assertIsNone(album_observations(rows, 'Tracks'))
