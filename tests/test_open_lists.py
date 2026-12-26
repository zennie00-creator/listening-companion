"""Faults found by replaying the saved replies of the final paid test. Synthetic rows; no AI, no network."""
import unittest
from unittest.mock import patch

from listening import music
from listening.discovery import _titled_work, group_name
from listening.ensemble import ensemble_requested
from listening.explanation import explain, unrated
from listening.requested import ambiguous_work, no_such_work, without_count
from listening.verify import asked_works
from tests.test_engine import album, run, search


def row(title, artist, collection='', **extra):
    return dict(dict(kind='song', trackName=title, artistName=artist, collectionName=collection, collectionId=1), **extra)


class TrackTests(unittest.TestCase):
    def test_same_title_by_another_composer_is_not_the_work(self):
        serenade = 'Serenade for Strings'
        self.assertTrue(music.names_track(row(f'{serenade} in E Major, Op. 22', 'Prague Chamber Orchestra', 'Dvořák: Serenade'), 'Dvořák', [serenade]))
        self.assertTrue(music._one_composer(row(f'{serenade} in E Major', 'Prague Chamber Orchestra', 'Dvořák: Serenade'), 'Dvořák', [serenade]))
        self.assertFalse(music._one_composer(row(f'{serenade} in C Major', 'Berlin Philharmonic', 'Dvořák & Tchaikovsky: Serenades'), 'Dvořák', [serenade]))

    def test_chamber_symphony_is_another_series(self):
        weinberg = row('Chamber Symphony No. 4, Op. 153: I. Lento', 'Kremerata Baltica', 'Weinberg: Chamber Symphonies')
        self.assertIsNone(music.names_track(weinberg, 'Weinberg', ['Symphony No. 4']))
        self.assertTrue(music.names_track(weinberg, 'Weinberg', ['Chamber Symphony No. 4']))

    def test_altered_recordings_are_not_the_work(self):
        self.assertIsNone(music.names_track(row('Symphony No. 5: IV. Adagietto (Slowed Remix)', 'Someone', 'Mahler: Adagietto'), 'Mahler', ['Symphony No. 5']))

    def test_equal_movement_lengths_mean_one_recording(self):
        def album_of(*lengths):
            return [(f'Symphony No. 5: {numeral}. Allegro', seconds) for numeral, seconds in zip(('I', 'II', 'III', 'IV'), lengths)]
        first = album_of(900, 640, 1010, 1500)
        self.assertTrue(music.same_lengths(first, album_of(901, 641, 1012, 1495)))
        self.assertFalse(music.same_lengths(first, album_of(930, 640, 1010, 1500)))
        self.assertFalse(music.same_lengths(first, first[:3]))

    def test_two_players_are_not_an_orchestra(self):
        for credit, duo in (('Vladimir Ashkenazy & André Previn', True), ('Miriam Kramer & Nicholas Durcan', True), ('Sir Georg Solti', False), ('I Musici', False),
                            ('Freiburger Barockorchester & René Jacobs', False), ('Carlos Kleiber & Vienna Philharmonic', False)):
            self.assertEqual(duo, music.two_players(dict(artists=credit)), credit)


class OpenRequestTests(unittest.TestCase):
    def shown(self, direction, row):
        result, _ = run([search('Conductor', 'x', composer='Rachmaninoff', workAliases=['Symphonic Dances'])], 'broad', direction, {'Conductor': [row]})
        return [card['id'] for card in result['albums']]

    def test_reduced_version_is_dropped_only_for_an_orchestral_request(self):
        pianos = album(1, 'Rachmaninoff: Symphonic Dances for Two Pianos', 'Conductor', 'Symphonic Dances: I')
        duo = album(2, 'Rachmaninoff: The Piano Concertos', 'Vladimir Ashkenazy & André Previn', 'Symphonic Dances: I')
        orchestra = album(3, 'Rachmaninoff: Symphonic Dances', 'Conductor & London Symphony Orchestra', 'Symphonic Dances: I')
        for direction, rows in (('대편성 관현악 추천', [orchestra]), ('라흐마니노프의 깊은 음악 추천', [pianos, duo, orchestra])):
            for each in (pianos, duo, orchestra):
                self.assertEqual([each['id']] if each in rows else [], self.shown(direction, each), (direction, each['title']))

    def test_another_performance_does_not_carry_the_reason_for_the_proposed_one(self):
        stand_in = album(1, 'Rachmaninoff: Symphonic Dances', 'Other Orchestra', 'Symphonic Dances: I', insteadOf='Conductor')
        result, _ = run([dict(search('Conductor', 'x', composer='Rachmaninoff', workAliases=['Symphonic Dances']), reason='지휘자의 느린 해석')],
                        'broad', '대편성 관현악 추천', {'Conductor': [stand_in]})
        self.assertEqual(1, len(result['albums']))
        self.assertNotIn('느린 해석', str(result['albums'][0].get('reason')))

    def test_a_trio_leader_points_to_the_trio(self):
        trio = ensemble_requested('재즈 피아노 트리오')
        self.assertEqual('Bill Evans Trio', group_name('Bill Evans', trio))
        self.assertEqual('', group_name('Miles Davis', trio))

    def test_open_lookup_survives_one_refusal_and_marks_other_performers(self):
        rows = [row('Symphony No. 5 in D Minor, Op. 47: I. Moderato', 'Other Orchestra', 'Shostakovich: Symphony No. 5', artistId=5, trackId=9,
                    collectionViewUrl='https://music.apple.com/us/album/1')]
        with music.discovery_budget(), patch.object(music, 'apple_search', side_effect=[music.CatalogueRefused('403'), rows]):
            found = music.open_work_tracks('Shostakovich 5', 'Conductor', ['Symphony No. 5'], 'Shostakovich')
        self.assertEqual(['Conductor'], [a.get('insteadOf') for a in found.values()])


    def test_two_works_in_one_request_admit_only_those_works(self):
        """Seen in the live app: this request showed Rachmaninoff's second and Tchaikovsky's first concerto."""
        both = '라흐마니노프 1번 피아노 협주곡과 슈만 교향곡 2번'
        rows = [album(1, 'Rachmaninov: Piano Concerto No. 2, Op. 18 - Tchaikovsky: Piano Concerto No. 1, Op. 23', 'Conductor'),
                album(2, 'Rachmaninoff: Piano Concerto No. 1, Op. 1', 'Conductor'), album(3, 'Schumann: Symphony No. 2, Op. 61', 'Conductor')]
        self.assertEqual([('Rachmaninoff', 'Piano Concerto', 1), ('Schumann', 'Symphony', 2)], asked_works(both))
        shown = []
        for each in rows:
            result, _ = run([search('Conductor', 'x')], 'work_comparison', both, {'Conductor': [each]})
            shown += [card['title'] for card in result['albums']]
        self.assertEqual([each['title'] for each in rows[1:]], shown)
        for unclear in ('브람스와 말러의 교향곡 1번', '교향곡 2번 슈만, 교향곡 1번 브람스', '말러 교향곡 5번', '늦은 밤 재즈'):
            self.assertEqual([], asked_works(unclear), unclear)


class WordingTests(unittest.TestCase):
    def test_no_choir_is_promised_where_there_is_none(self):
        """Seen in the live app on Mahler 9."""
        cue = '화려한 관현악과 대합창이 있는 곡입니다.'
        for title, kept in (('Mahler: Symphony No. 9 (Remastered)', False), ('Mahler: Symphony No. 2 "Resurrection"', True), ('Beethoven: Symphony No. 9', True),
                            ('Beethoven: Symphony No. 7', False), ('Beethoven: Symphonies Nos. 1-9', True), ('Fauré: Requiem', True)):
            self.assertEqual(kept, '대합창' in explain(album(1, title, 'Orchestra'), cue, False, False)['reason'], title)

    def test_sound_quality_is_not_claimed_but_listening_may_be_invited(self):
        self.assertEqual('', unrated('잔향이 돋보이는 음반입니다.'))
        self.assertEqual('금관이 들어올 때 잔향을 들어보세요.', unrated('금관이 들어올 때 잔향을 들어보세요.'))

    def test_counts_and_impossible_numbers(self):
        self.assertEqual('천천히 들어보세요.', without_count('아홉 장을 골랐습니다. 천천히 들어보세요.'))
        self.assertIn('99번', no_such_work('모차르트 교향곡 99번'))
        self.assertEqual('', no_such_work('모차르트 교향곡 41번'))
        self.assertIn('교향곡 2번', ambiguous_work('슈만 2번 추천해줘'))
