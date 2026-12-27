"""Apple's terms for catalogue artwork: show it only next to the store badge, both linked to that album.

The badge file is Apple's own, unaltered (toolbox.marketingtools.apple.com, Korean
'Listen on Apple Music'). It is at least 30 px high with a tenth of its height clear
around it. Artwork without a store page of its own is not shown."""
import base64
import html
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit


@lru_cache(maxsize=None)
def _badge():
    return base64.b64encode((Path(__file__).resolve().parents[1] / 'assets/apple-music-badge-ko-kr.svg').read_bytes()).decode()


def store_page(album):
    """The album's own Apple Music page, or ''."""
    url = urlsplit(str(album.get('url') or ''))
    on_store = url.scheme == 'https' and url.hostname in ('music.apple.com', 'classical.music.apple.com')
    return url.geturl() if on_store and re.search(r'/album/', url.path) else ''


def artwork(album):
    """Artwork that may be shown for this album, or ''."""
    image = urlsplit(str(album.get('artwork') or ''))
    return image.geturl() if store_page(album) and image.scheme == 'https' and (image.hostname or '').endswith('.mzstatic.com') else ''


def badge(album):
    link = html.escape(store_page(album), quote=True)
    return (f'<a href="{link}" target="_blank" rel="noopener noreferrer" style="display:inline-block;padding:6px 6px 6px 0">'
            f'<img src="data:image/svg+xml;base64,{_badge()}" alt="Apple Music 앱에서 듣기" height="40" style="display:block;height:40px"></a>')


def linked_artwork(album):
    """The unaltered cover with the badge directly below it."""
    link = html.escape(store_page(album), quote=True)
    name = html.escape(str(album.get('title') or '음반') + ' 재킷', quote=True)
    return (f'<a href="{link}" target="_blank" rel="noopener noreferrer"><img src="{html.escape(artwork(album), quote=True)}" alt="{name}" '
            f'style="display:block;width:100%;height:auto"></a>{badge(album)}')
