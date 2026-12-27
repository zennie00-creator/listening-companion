"""Does an album show the small group that the request names? 'match', 'mismatch' or 'unknown'.

Only a mismatch hides an album. A leader's name alone ('Bill Evans') proves nothing:
trio albums are often credited that way, so such an album stays 'unknown'."""
import re

from .identity import normalize, performer_parts

_SIZES = ((3, r'트리오|삼중주|3중주|\btrios?\b'), (4, r'쿼텟|콰르텟|사중주|4중주|\bquart(?:et|ett|etto)s?\b|\bquatuor\b'),
          (5, r'퀸텟|오중주|5중주|\bquintett?o?s?\b'))
_OTHER = r'\bsolo\b|\balone\b|\bunaccompanied\b|\bduos?\b|\bduets?\b|\bsextett?s?\b|\bseptett?s?\b|\boctett?s?\b|\bbig band\b|\borchestras?\b|philharmoni|symphon'
_LEAD = r'(?:string|guitar|organ|horn|wind|clarinet|violin|vocal|현악|기타|오르간|관악|바이올린)\s*'
# Solo and duo albums whose catalogue text does not say so. Session personnel are no
# matter of taste, but this list is not complete: anything else stays 'unknown'.
_SOLO = {'keith jarrett': ('koln concert', 'facing you', 'melody at night', 'sun bear concerts', 'solo concerts', 'la scala', 'vienna concert',
                           'paris concert', 'radiance', 'testament', 'carnegie hall concert', 'bordeaux concert', 'budapest concert', 'munich 2016'),
         'art tatum': ('piano starts here',), 'bill evans': ('conversations with myself', 'alone', 'undercurrent', 'intermodulation'),
         'thelonious monk': ('thelonious himself', 'alone in san francisco'), 'paul bley': ('open to love',),
         'brad mehldau': ('elegiac cycle', 'live in tokyo', 'after bach')}


# 'X Trio' does not say that there is a piano in it. These groups have one; other leaders,
# guitarists for example, do not. A group in neither list stays 'unknown' for a piano trio.
# Piano trios whose name does not say so.
_NAMED_TRIOS = ('The Bad Plus', 'GoGo Penguin', 'The Three Sounds', 'Phronesis', 'e.s.t.')
PIANO_GROUPS = (
    'Aaron Diehl', 'Aaron Parks', 'Ahmad Jamal', 'Barry Harris', 'Beegie Adair', 'Bill Evans', 'Bobby Timmons', 'Bobo Stenson', 'Brad Mehldau',
    'Bud Powell', 'Cedar Walton', 'Chick Corea', 'Christian Sands', 'Cyrus Chestnut', 'Duke Ellington', 'Enrico Pieranunzi', 'Erroll Garner',
    'Esbjörn Svensson', 'Fred Hersch', 'Gene Harris', 'Geri Allen', 'Hampton Hawes', 'Hank Jones', 'Helge Lien', 'Herbie Hancock', 'Hiromi', 'Horace Parlan',
    'Jacky Terrasson', 'Jason Moran', 'John Taylor', 'Junior Mance', 'Keith Jarrett', 'Kenny Barron', 'Kenny Drew', 'Les McCann', 'Marcin Wasilewski',
    'Marian McPartland', 'McCoy Tyner', 'Michel Petrucciani', 'Monty Alexander', 'Mulgrew Miller', 'Oscar Peterson', 'Paul Bley', 'Phineas Newborn',
    'Ramsey Lewis', 'Ray Bryant', 'Red Garland', 'Sonny Clark', 'Stefano Bollani', 'Thelonious Monk', 'Tommy Flanagan', 'Tord Gustavsen',
    'Toshiko Akiyoshi', 'Vijay Iyer', 'Vince Guaraldi', 'Wynton Kelly', 'Beaux Arts Trio', 'Trio Wanderer', 'Florestan Trio', 'Abegg Trio')
_OTHER_GROUPS = ('Kurt Rosenwinkel', 'Pat Metheny', 'Jim Hall', 'Bill Frisell', 'John Scofield', 'Grant Green', 'Kenny Burrell', 'Wes Montgomery',
                 'Barney Kessel', 'Tal Farlow', 'Julian Lage', 'Jimmy Smith', 'Sonny Rollins', 'Joe Henderson', 'Grumiaux Trio')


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
    if piano and any(normalize(group) in name for group in _OTHER_GROUPS) and not any(normalize(group) in name for group in PIANO_GROUPS):
        return 'mismatch'
    if size == 3 and normalize(album.get('artists') or '') in map(normalize, _NAMED_TRIOS):
        return 'match'
    holds = _size(album, ensemble, credits, title, reason)
    if holds == 'match' and piano and not (re.search(rf'(?:피아노|piano)\s*(?:{pattern})', text, re.I) or any(normalize(group) in name for group in PIANO_GROUPS)):
        return 'unknown'
    return holds


def _size(album, ensemble, credits, title, reason):
    size, pattern, _ = ensemble
    # The credit says who plays; a title can also name a tune.
    if re.search(pattern, credits, re.I) or len(performer_parts(album.get('artists'))) == size and not re.search(_OTHER, credits, re.I):
        return 'match'
    if size == 3 and re.fullmatch(r"[^,&;/]+(?:&| and )[^,&;/]+", album.get('artists') or ''):
        return 'mismatch'  # Two names and no group: a duo, such as Tony Bennett & Bill Evans.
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
