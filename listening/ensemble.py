"""Does an album show the small group that the request names? 'match', 'mismatch' or 'unknown'.

Only a mismatch hides an album. A leader's name alone ('Bill Evans') proves nothing:
trio albums are often credited that way, so such an album stays 'unknown'."""
import re

from .identity import normalize, performer_parts

_SIZES = ((3, r'트리오|삼중주|3중주|\btrios?\b'), (4, r'쿼텟|콰르텟|사중주|4중주|\bquart(?:et|ett|etto)s?\b|\bquatuor\b'),
          (5, r'퀸텟|오중주|5중주|\bquintett?o?s?\b'))
_OTHER = r'\bsolo\b|\balone\b|\bunaccompanied\b|\bduos?\b|\bduets?\b|\bsextett?s?\b|\bseptett?s?\b|\boctett?s?\b|\bbig band\b|\borchestras?\b|philharmoni|symphon'
_LEAD = r'(?:string|guitar|organ|horn|wind|clarinet|violin|vocal|현악|기타|오르간|관악|바이올린)\s*'
# Unaccompanied albums whose catalogue text does not say so. Session personnel are no
# matter of taste, but this list is not complete: anything else stays 'unknown'.
_SOLO = {'keith jarrett': ('koln concert', 'facing you', 'melody at night', 'sun bear concerts', 'solo concerts', 'la scala', 'vienna concert',
                           'paris concert', 'radiance', 'testament', 'carnegie hall concert', 'bordeaux concert', 'budapest concert', 'munich 2016'),
         'art tatum': ('piano starts here',), 'bill evans': ('conversations with myself', 'alone'),
         'thelonious monk': ('thelonious himself', 'alone in san francisco'), 'paul bley': ('open to love',),
         'brad mehldau': ('elegiac cycle', 'live in tokyo', 'after bach')}


def ensemble_requested(direction):
    """(size, pattern, only piano groups) of the small group the request names, or None."""
    found = next(((size, pattern) for size, pattern in _SIZES if re.search(pattern, direction or '', re.I)), None)
    return found and (*found, bool(re.search(rf'(?:피아노|piano)\s*(?:{found[1]})', direction, re.I)))


def ensemble_verdict(album, ensemble, reason=''):
    size, pattern, piano = ensemble
    credits = ' '.join(filter(None, (album.get('artists'), album.get('matchedArtists'))))
    title = ' '.join(filter(None, (album.get('title'), album.get('matchedTrack'))))
    # normalize() drops accents and punctuation, so 'The Köln Concert (Live)' is still found.
    plain, name = normalize(album.get('title') or ''), normalize(credits)
    if any(normalize(artist) in name and any(plain.startswith((normalize(t), normalize('the ' + t))) for t in titles) for artist, titles in _SOLO.items()):
        return 'mismatch'
    text = f'{credits} {title}'
    if piano and re.search(rf'{_LEAD}(?:{pattern})', text, re.I) and not re.search(rf'(?:피아노|piano)\s*(?:{pattern})', text, re.I):
        return 'mismatch'
    # The credit says who plays; a title can also name a tune.
    if re.search(pattern, credits, re.I) or len(performer_parts(album.get('artists'))) == size and not re.search(_OTHER, credits, re.I):
        return 'match'
    others = '|'.join([_OTHER] + [other for number, other in _SIZES if number != size])
    if re.search(others, credits, re.I):
        return 'mismatch'
    if re.search(pattern, title, re.I):
        return 'match'
    if re.search(others, title, re.I) or _denies(reason, pattern):
        return 'mismatch'
    return 'unknown'


def _denies(reason, pattern):
    """The plan's own words describe another formation ('트리오 대신 솔로 피아노', '피아노 독주 음반')."""
    reason = reason or ''
    if re.search(pattern, reason, re.I):
        return bool(re.search(r'대신|instead of', reason, re.I))
    return bool(re.search(r'독주(?!자)|솔로\s*(?:피아노|앨범|음반|녹음|연주회|콘서트)|solo (?:piano|album|concert)|듀오\s*(?:앨범|음반|녹음)', reason, re.I))
