"""The request and the catalogue row are compared on their own words. No network, no AI."""
import unittest

from listening.requested import shares_disc
from listening.verify import asked_work, check_work

RACH1, RACH2 = ('Rachmaninoff', 'Piano Concerto', 1), ('Rachmaninoff', 'Piano Concerto', 2)
TCHAIKOVSKY1, JUPITER = ('Tchaikovsky', 'Piano Concerto', 1), ('Mozart', 'Symphony', 41)
COUPLING = 'Rachmaninov: Piano Concerto No. 2 in C Minor, Op. 18 - Tchaikovsky: Piano Concerto No. 1 in B-Flat Minor, Op. 23'


class RequestTests(unittest.TestCase):
    def test_one_numbered_work_is_read(self):
        for direction, work in (
                ('라흐마니노프 피아노 협주곡 2번', RACH2), ('라흐마니노프 2번 피아노 협주곡 추천해줘', RACH2), ('차이콥스키의 피아노 협주곡 제1번 추천', TCHAIKOVSKY1),
                ('Mozart Jupiter album recommended by audiophiles', JUPITER), ('모차르트 주피터 추천', JUPITER),
                ('말러 교향곡 2번 부활의 서로 다른 녹음 3개', ('Mahler', 'Symphony', 2)),
                ('카라얀의 베토벤 교향곡 9번', ('Beethoven', 'Symphony', 9)),
                ('드보르자크 신세계 교향곡', ('Dvořák', 'Symphony', 9)), ('베토벤 황제', ('Beethoven', 'Piano Concerto', 5))):
            self.assertEqual(work, asked_work(direction), direction)

    def test_anything_less_definite_is_not_guessed(self):
        for direction in ('', '베토벤 5번', '주피터', '홀스트 행성 목성(주피터)', '베토벤 교향곡 5번과 7번', '베토벤 교향곡 5번 피아노 협주곡 3번', '늦은 밤 재즈',
                          '브람스와 말러의 교향곡 1번', '베토벤 비창'):
            self.assertIsNone(asked_work(direction), direction)


class AlbumTests(unittest.TestCase):
    def check(self, expected, work, title, track='', artists=''):
        self.assertEqual(expected, check_work(dict(title=title, matchedTrack=track, artists=artists), work), (title, track))

    def test_a_coupling_is_judged_by_the_track(self):
        self.check('match', RACH2, COUPLING, 'Piano Concerto No. 2 in C Minor, Op. 18: I. Moderato')
        self.check('other', RACH1, COUPLING, 'Piano Concerto No. 1 in B-Flat Minor, Op. 23: I. Allegro')
        self.check('other', RACH1, COUPLING, 'Piano Concerto No. 1: I. Allegro')
        self.check('match', TCHAIKOVSKY1, COUPLING, 'Piano Concerto No. 1: I. Allegro')
        self.check('match', RACH2, 'Prokofiev: Piano Concerto No. 3 & Rachmaninoff: Piano Concerto No. 2', 'Piano Concerto No. 2: I.')
        self.check('other', RACH2, 'Prokofiev: Piano Concerto No. 2; Rachmaninoff: Rhapsody', 'Piano Concerto No. 2: I.')

    def test_undecided_stays_undecided(self):
        self.check('unknown', RACH2, 'Tchaikovsky & Rachmaninoff: Piano Concertos', 'Piano Concerto No. 2: I.')
        self.check('unknown', RACH2, 'Great Concertos', 'Piano Concerto No. 2: I.')
        self.check('unknown', RACH2, 'Piano Concerto No. 2', artists='Benjamin Britten')
        self.check('unknown', JUPITER, 'Mozart: Great Symphonies')

    def test_titles_composers_and_ranges(self):
        self.check('match', RACH2, 'Rachmaninov: Piano Concertos Nos. 1-4 & Rhapsody on a Theme of Paganini', 'Piano Concerto No. 2: I.')
        self.check('match', RACH2, 'Rachmaninov: Piano Concertos Nos. 2 & 3')
        self.check('match', RACH2, 'Piano Concerto No. 2', artists='Sergei Rachmaninoff; Sviatoslav Richter')
        self.check('match', JUPITER, 'Mozart: Symphonies Nos. 38-41')
        self.check('match', JUPITER, 'Mozart: Symphonies Nos. 40 & 41 "Jupiter"', 'Symphony No. 41 in C Major, K. 551: I.')
        self.check('other', RACH2, 'Brahms: Piano Concerto No. 2', 'Piano Concerto No. 2: I.')
        self.check('other', RACH2, 'Rachmaninov: Symphony No. 2', 'Symphony No. 2: I.')
        self.check('unknown', JUPITER, 'Holst: The Planets', 'Jupiter, the Bringer of Jollity')

    def test_other_music_on_the_disc_is_named_for_any_composer(self):
        mahler = ('Mahler', 'Symphony No. 2')
        self.assertTrue(shares_disc('Mahler: Symphony No. 2 & Brahms: Symphony No. 2', mahler))
        self.assertFalse(shares_disc('Mahler: Symphony No. 2 "Resurrection"', mahler))


if __name__ == '__main__':
    unittest.main()
