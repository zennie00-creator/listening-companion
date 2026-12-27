import unittest

from listening.apple_badge import artwork, badge, linked_artwork, store_page

ALBUM = dict(title='A "quoted" <title>', url='https://music.apple.com/us/album/1', artwork='https://is1-ssl.mzstatic.com/a/600x600bb.jpg')


class AppleBadgeTests(unittest.TestCase):
    def test_artwork_always_comes_with_a_badge_that_links_to_the_album(self):
        page = linked_artwork(ALBUM)
        self.assertEqual(2, page.count('href="https://music.apple.com/us/album/1"'))
        self.assertIn(badge(ALBUM), page)
        self.assertIn('height="40"', page)
        self.assertNotIn('<title>', page)

    def test_artwork_without_its_store_page_is_not_shown(self):
        for change in (dict(url=''), dict(url=None), dict(url='https://example.com/album/1'), dict(url='http://music.apple.com/us/album/1'),
                       dict(url='https://music.apple.com.example.com/us/album/1'), dict(url='https://music.apple.com/us/browse'),
                       dict(artwork=''), dict(artwork='https://example.com/a.jpg'), dict(artwork='http://is1-ssl.mzstatic.com/a.jpg')):
            self.assertEqual('', artwork(dict(ALBUM, **change)), change)
        self.assertEqual('', store_page({}))


if __name__ == '__main__':
    unittest.main()
