"""Real Apple titles that group several numbers, which the title check still turns away (seen in the pilot, 2026-12-27).

Dingdot moved the fix to the next version. Remove expectedFailure as each case is fixed."""
import unittest

from listening import music


def found(wanted, artist, title):
    row = dict(id='itunes-us-1', title=title, artists=artist, provider='Apple Music')
    return [a['title'] for a in music.discover_album(wanted, artist, lambda query, provider: [row] if provider == 'Apple Music' else [])]


class GroupedNumberTests(unittest.TestCase):
    @unittest.expectedFailure
    def test_haydn_op_76(self):
        title = 'Haydn: String Quartets, Op. 76 Nos. 1-3'
        self.assertEqual([title], found('Haydn: String Quartets Op.76', 'Takács Quartet', title))

    @unittest.expectedFailure
    def test_beethoven_op_59(self):
        title = "Beethoven: String Quartets Op.59 1 & 3 ' Razumovsky' - Op.95 - Op.102"
        self.assertEqual([title], found('Beethoven: String Quartets Op.59', 'Borodin Quartet', title))

    @unittest.expectedFailure
    def test_shostakovich_no_8(self):
        title = 'Shostakovich: String Quartets Nos.1, 8 & 14'
        self.assertEqual([title], found('Shostakovich: String Quartets No.8', 'Borodin Quartet', title))

    def test_a_sequel_or_another_number_stays_out(self):
        """What the fix must not let in."""
        for wanted, artist, title in (('Black Radio', 'Robert Glasper Experiment', 'Black Radio 2'),
                                      ('Shostakovich: String Quartets No.8', 'Borodin Quartet', 'Shostakovich: String Quartets Nos. 1, 9 & 14'),
                                      ('Haydn: String Quartets Op.76', 'Takács Quartet', 'Haydn: String Quartets, Op. 77 Nos. 1-2')):
            self.assertEqual([], found(wanted, artist, title), title)


if __name__ == '__main__':
    unittest.main()
