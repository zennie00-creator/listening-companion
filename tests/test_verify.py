"""The request and the catalogue row are compared on their own words. No network, no AI."""
import unittest

from listening.requested import shares_disc
from listening.verify import another_composer, asked_performers, asked_work, check_work, credited, names_nothing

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

    def test_every_wording_of_a_numbered_work(self):
        forms = ('{c} {f} {n}번', '{c} {n}번 {f}', '{c}의 {n}번 {f} 추천해줘', '{c} {f} 제{n}번', '{f} {n}번 {c}', '{n}번 {f} {c}', '{c} {f} no.{n}',
                 '{c}{f}{n}번', '{c} {f} {n}', '{c} {f} #{n}', '{c} 제 {n} {f}', '{c} {n} 번 {f}', '{c} {f} {n}번 음반 3장')
        for korean, form, number, work in (
                ('라흐마니노프', '피아노 협주곡', 1, RACH1), ('쇼스타코비치', '현악 사중주', 8, ('Shostakovich', 'String Quartet', 8)),
                ('모차르트', '피아노협주곡', 20, ('Mozart', 'Piano Concerto', 20)), ('바흐', '무반주 첼로 모음곡', 1, ('Bach', 'Cello Suite', 1))):
            for wording in forms:
                text = wording.format(c=korean, f=form, n=number)
                self.assertEqual(work, asked_work(text), text)
        for text, work in (('라피협 2번', RACH2), ('라흐마니노프 1번 협주곡', RACH1), ('라흐마니노프 첫번째 피아노 협주곡', RACH1),
                           ('Rachmaninoff 1st piano concerto', RACH1), ('말러 5번', ('Mahler', 'Symphony', 5))):
            self.assertEqual(work, asked_work(text), text)
        for text in ('베토벤 교향곡 3장 추천', '베토벤 교향곡 2악장이 좋은 것', '베토벤 교향곡 1962년 녹음', '말러 5번 들었어요',
                     '베토벤 교향곡 5번 피아노 협주곡 3번', '라흐마니노프 1번'):
            self.assertIsNone(asked_work(text), text)

    def test_a_named_performer_is_required(self):
        for text, names in (('카라얀의 베토벤 교향곡 9번', {'karajan'}), ('카라얀이 녹음한 베토벤 교향곡 9번', {'karajan'}), ('유자 왕의 라피협 3번', {'wang'}),
                            ('Gilbert Kaplan Mahler Symphony No. 2', {'kaplan'}), ('카라얀 말고 번스타인의 베토벤 9번', {'bernstein'}), ('Mahler 5 like Bernstein', set()),
                            ('카라얀이 녹음한 베토벤 9번. 같은 녹음은 한 번만', {'karajan'}), ('카라얀 연주 말고 베토벤 9번', set()), ('카라얀을 좋아하는데 말러 5번', set())):
            self.assertEqual(names, asked_performers(text), text)
        self.assertTrue(credited(dict(artists='Herbert von Karajan & Philharmonia'), {'karajan'}))
        self.assertFalse(credited(dict(artists='Daniel Barenboim & Staatskapelle Berlin'), {'karajan'}))

    def test_a_wording_that_is_not_read_still_rejects_another_composer(self):
        tchaikovsky = dict(title='Tchaikovsky: Piano Concerto No. 1')
        self.assertTrue(another_composer(tchaikovsky, '라흐마니노프 1번이랑 2번 협주곡'))
        self.assertFalse(another_composer(dict(title='Rachmaninov: Piano Concertos'), '라흐마니노프 1번이랑 2번 협주곡'))
        self.assertFalse(another_composer(tchaikovsky, '라흐마니노프 협주곡 같은 다른 곡'))
        self.assertFalse(another_composer(dict(title='Kind of Blue'), '라흐마니노프 1번이랑 2번 협주곡'))

    def test_an_album_without_any_sign_of_the_work_is_not_a_doubtful_match(self):
        self.assertTrue(names_nothing(dict(title='Kind of Blue'), RACH1))
        self.assertFalse(names_nothing(dict(title='Rachmaninoff: Concertos'), RACH1))
        self.assertFalse(names_nothing(dict(title='The Piano Concertos', matchedTrack='Piano Concerto No. 1: I. Vivace'), RACH1))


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
        self.check('other', ('Mahler', 'Symphony', 5), 'Shostakovich: Symphony No. 5', 'Symphony No. 5: I.')
        self.check('match', ('Rachmaninoff', 'Piano Concerto', 3), 'Rachmaniñov: Piaño Concerto No. 3')
        self.check('unknown', JUPITER, 'Holst: The Planets', 'Jupiter, the Bringer of Jollity')

    def test_other_music_on_the_disc_is_named_for_any_composer(self):
        mahler = ('Mahler', 'Symphony No. 2')
        self.assertTrue(shares_disc('Mahler: Symphony No. 2 & Brahms: Symphony No. 2', mahler))
        self.assertFalse(shares_disc('Mahler: Symphony No. 2 "Resurrection"', mahler))


if __name__ == '__main__':
    unittest.main()
