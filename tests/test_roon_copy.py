import json
from pathlib import Path
import unittest
from listening.copy_button import copy_page
from listening.query import roon_text


class RoonCopyTests(unittest.TestCase):
    def test_title_and_two_performers(self):
        cases = [
            ({'title': 'Mahler: Symphony No. 2 "Resurrection" (Live) [Remastered]',
              'artists': 'New York Philharmonic, Leonard Bernstein, Christa Ludwig'},
             'Mahler Symphony No. 2 "Resurrection" New York Philharmonic Leonard Bernstein'),
            ({'title': 'Kind of Blue', 'artists': 'Miles Davis'}, 'Kind of Blue Miles Davis'),
            ({'title': 'Mozart Hits', 'artists': 'Various Artists', 'matchedArtists': 'Claudio Abbado & Orchestra Mozart'},
             'Mozart Hits Claudio Abbado Orchestra Mozart'),
            ({'title': 'Mozart Hits', 'artists': 'Various Artists'}, 'Mozart Hits'),
            ({'title': 'Mahler: Symphony No. 2', 'artists': '길버트 카플란 · 빈 필하모닉'},
             'Mahler Symphony No. 2 Gilbert Kaplan Wiener Philharmoniker'),
            ({}, '')]
        for album, expected in cases:
            self.assertEqual(roon_text(album), expected)

    def test_unknown_korean_names_are_dropped(self):
        self.assertEqual(roon_text({'title': 'Goldberg Variations', 'artists': '모르는이름 · 피아노'}), 'Goldberg Variations')

    def test_every_curated_album_names_a_performer(self):
        path = Path(__file__).resolve().parents[1] / 'data/curated-albums.json'
        for album in json.loads(path.read_text()):
            both = roon_text({'title': album['album'], 'artists': album['artists']})
            self.assertGreater(len(both), len(roon_text({'title': album['album']})), album['id'])

    def test_text_cannot_leave_its_field(self):
        page = copy_page('</textarea><script>alert(1)</script>')
        self.assertNotIn('<script>alert', page)
        self.assertIn('&lt;/textarea&gt;', page)


if __name__ == '__main__':
    unittest.main()
