"""What the request itself settles: which work it names and which recording period."""
import re

from .query import PERFORMERS, performers_in
from .verify import asked_work, composers_named, without_work

_FORM = re.compile(r'교향곡|심포니|협주곡|콘체르토|소나타|사중주|삼중주|오중주|콰르텟|트리오|모음곡|랩소디|광시곡|발라드|스케르초|녹턴|야상곡|'
                   r'에튀드|연습곡|전주곡|왈츠|미사|서곡|작품\s*번호|symphon|concerto|sonata|quartet|trio|quintet|suite|rhapsod|ballade|scherzo|'
                   r'nocturne|prelude|waltz|\bop\b|\bk\s*\.?\s*\d|bwv', re.I)
_SYMPHONY, _PIANO, _VIOLIN, _CELLO, _SONATA = '교향곡', '피아노 협주곡', '바이올린 협주곡', '첼로 협주곡', '피아노 소나타'
# Numbers that listeners use for more than one well-known work of the same composer.
# A number missing here (Mahler 2, Beethoven 9) is left to the planner.
_SHARED = (
    (r'라흐마니노[프브]|rachmanino(?:ff|v|w)', {1: (_PIANO, _SYMPHONY), 2: (_PIANO, _SYMPHONY), 3: (_PIANO, _SYMPHONY)}),
    (r'차이코[프브]스키|차이콥스키|tchaikovsky', {1: (_PIANO, _SYMPHONY), 2: (_PIANO, _SYMPHONY), 3: (_PIANO, _SYMPHONY)}),
    (r'브람스|brahms', {1: (_SYMPHONY, _PIANO), 2: (_SYMPHONY, _PIANO)}),
    (r'베토벤|beethoven', {n: (_SYMPHONY, _PIANO) for n in range(1, 6)}),
    (r'프로코피예프|프로코피에프|prokofiev', {**{n: (_PIANO, _SYMPHONY) for n in range(1, 6)}, 1: (_SYMPHONY, _PIANO, _VIOLIN), 2: (_PIANO, _SYMPHONY, _VIOLIN)}),
    (r'쇼스타코비치|shostakovich', {1: (_SYMPHONY, _PIANO, _VIOLIN, _CELLO), 2: (_SYMPHONY, _PIANO, _VIOLIN, _CELLO)}),
    (r'생상스|saint[- ]sa[eë]ns', {n: (_PIANO, _VIOLIN, _SYMPHONY) for n in range(1, 4)}),
    (r'멘델스존|mendelssohn', {1: (_SYMPHONY, _PIANO), 2: (_SYMPHONY, _PIANO)}),
    (r'쇼팽|chopin', {n: (_PIANO, _SONATA) for n in (1, 2)}),
    (r'바르톡|버르토크|bart[oó]k', {1: (_PIANO, _VIOLIN, '현악 사중주'), 2: (_PIANO, _VIOLIN, '현악 사중주'), 3: (_PIANO, '현악 사중주')}),
    (r'프란츠 리스트|liszt', {n: (_PIANO, '헝가리 랩소디') for n in (1, 2)}),
    (r'모차르트|mozart', {n: (_PIANO, _SYMPHONY) for n in range(20, 28)}),
)


_ENGLISH = {_SYMPHONY: 'Symphony', _PIANO: 'Piano Concerto', _VIOLIN: 'Violin Concerto', _CELLO: 'Cello Concerto',
            _SONATA: 'Piano Sonata', '현악 사중주': 'String Quartet'}
_LATIN = ('Rachmaninoff', 'Tchaikovsky', 'Brahms', 'Beethoven', 'Prokofiev', 'Shostakovich', 'Saint-Saëns', 'Mendelssohn', 'Chopin',
          'Bartók', 'Liszt', 'Mozart')


def named_work(direction):
    """(composer, title) in catalogue English when the request itself settles one of the works above, else None.
    These works exist, so a question from the model about them is not needed."""
    found = set()
    for latin, (composer, numbers) in zip(_LATIN, _SHARED):
        if not re.search(composer, direction, re.I):
            continue
        for number, forms in numbers.items():
            for form in forms:
                if form in _ENGLISH and re.search(rf'{form.replace(" ", chr(92) + "s*")}\s*(?:제\s*)?{number}\s*번|'
                                                  rf'{_ENGLISH[form]}\s*(?:no\.?\s*|#\s*)?{number}(?!\d)', direction, re.I):
                    found.add((latin, f'{_ENGLISH[form]} No. {number}'))
    return found.pop() if len(found) == 1 else None


def work_choices(direction, genre=''):
    """(name, {work: request with that work written in}) when a composer and a number fit several works, else None.
    Which one is better known does not settle it (Jay): the listener says which work is meant."""
    if _FORM.search(f'{direction} {genre}'):
        return None
    for composer, numbers in _SHARED:
        # '2번 들었어요' and '2번째' count something else.
        for match in re.finditer(r'(?<![가-힣a-z])(' + composer + r')의?\s*,?\s*(?:제\s*(\d+)\s*번|(\d+)\s*번|(?:no\.?|#)\s*(\d+)(?!\d)|(\d+)(?![\d.%년월일장개곡]|\s*번))'
                                 r'(?!\s*(?:째|들었|들어\s*봤|반복|정도|연속))', direction, re.I):
            number = int(next(filter(None, match.groups()[1:])))
            if number in numbers:
                works = [f'{form} {number}번' for form in numbers[number]]
                return f'{match[1]} {number}번', {work: f'{direction[:match.start()]}{match[1]} {work}{direction[match.end():]}' for work in works}
    return None


def ambiguous_work(direction, genre=''):
    """The question for such a request, else ''."""
    found = work_choices(direction, genre)
    return f"{found[0]}은 {', '.join(found[1])} 가운데 어느 작품인가요?" if found else ''


def only_names_work(direction):
    """The request asks for one numbered work and nothing else: no performer, album, period or sound.
    The planner may still label it as an album or performer search."""
    work = asked_work(direction)
    if not work:
        return False
    rest = without_work(direction, work)
    rest = re.sub(r'추천\s*(?:해|부탁)?\s*(?:줘|주세요|드려요|드립니다|합니다|할게요)?(?:요)?|찾아\s*(?:줘|주세요)(?:요)?|(?:듣고|들어\s*보고)\s*(?:싶어|싶습니다|싶은)(?:요)?|'
                  r'들려\s*(?:줘|주세요)(?:요)?|(?:음반|앨범|명반|녹음|연주|음악|곡)(?:들)?|좋은|다른|여러|(?:좀|의|을|를|은|는|이|가|로|으로)(?![가-힣])|'
                  r'\b(?:please|recommend|recordings?|albums?|of|the|a|by|find|me|some|good)\b', ' ', rest, flags=re.I)
    return not re.search(r'\w', rest)


def shares_disc(title, work):
    """The release title names music besides the requested work."""
    others = composers_named(title) - {work[0]}
    forms = re.findall(r'concert[oi]|symphon(?:y|ies|ic)|sonata|quartet|rhapsod|variations|dances|preludes?|études?|etudes?|vocalise', title or '', re.I)
    return bool(others or len(forms) > 1 or re.search(r'\bnos\.?\s*\d|\bno\.?\s*\d+\s*(?:[-–&,]|and)\s*\d', title or '', re.I))


_COUNTS = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9}


def requested_count(direction):
    """How many albums the request asks for ('녹음 3개', '두 장만'), or None."""
    match = re.search(r'(?:음반|앨범|녹음|연주|버전|판본|후보|추천)\s*(?:을|를)?\s*([1-9]|[한두세네]|다섯|여섯|일곱|여덟|아홉)\s*(?:개|장|가지)(?![가-힣]*\s*(?:장르|분위기))|'
                      r'(?<![제\d가-힣])([1-9]|[한두세네]|다섯|여섯|일곱|여덟|아홉)\s*(?:장(?!르)|(?:개|가지)의?\s*(?:음반|앨범|녹음|연주|버전|판본|후보))', direction or '')
    return (_COUNTS.get(match[1] or match[2]) or int(match[1] or match[2])) if match else None


_NOT_ASKED = r'말고|제외|빼고|외에|이외|대신|아닌|처럼|같은|비슷|좋아하|즐겨|들었|들어\s*봤|except|other than|besides|instead of|\blike\b'


def asked_performers(direction):
    """Surnames of the performers whose recording of a work is requested.
    Empty when the text excludes, compares or only mentions somebody."""
    if re.search(_NOT_ASKED, direction or '', re.I):
        return set()
    words = set(re.findall(r"[^\W\d_]+", (direction or '').lower()))
    latin = {name.split()[-1].lower() for name in PERFORMERS.values() if not re.search('Phil|Orch', name)}
    return performers_in(direction) | (latin & words)


def without_count(summary):
    """The planner writes its summary before any album is looked up, so it cannot say how many there are."""
    parts = re.split(r'(?<=[.!?])\s+', summary or '')
    counted = r'(?<![가-힣\d])(?:\d+|한|두|세|네|다섯|여섯)\s*(?:가지|장|개|종|편|음반|앨범|녹음|연주)'
    return ' '.join(part for part in parts if not re.search(counted, part))


_YEAR = r'(?<!\d)(?:19|20)\d\d(?!\d)'
_SESSION_WORD = r'녹음|실황|세션|연주|버전|판본|recording|recorded|session|live'
_RELEASE_WORD = r'발매|출시|재발매|리마스터|remaster|release|reissue|edition|deluxe|\bmix\b'


def recorded_year(album):
    """One explicit performance year in catalogue text, or ''. Never a release or remaster year."""
    years = set()
    for part in re.split(r'[()\[\]]', ' '.join(album.get(field) or '' for field in ('matchedTrack', 'title'))):
        if re.search(_RELEASE_WORD, part, re.I):
            continue
        if re.search(r'\brecorded\b|\blive\b.*\d{4}|\b\d{4} (?:live )?recording\b', part, re.I):
            if re.search(r'\d{4}\s*[-–/]\s*\d{2}', part):
                return ''  # A span covers more than one possible session.
            years.update(re.findall(_YEAR, part))
    return years.pop() if len(years) == 1 else ''


def recorded_span(album):
    """(first, last) year when the release title itself says it holds recordings of a period, else None.
    It does not date one performance, so the session stays unconfirmed."""
    for part in re.split(r'[()\[\]]', album.get('title') or ''):
        found = re.search(r'((?:19|20)\d\d)\s*[-–/]\s*((?:19|20)?\d\d)(?!\d)', part)
        if found and re.search(r'\brecord(?:ed|ings?)\b', part, re.I) and not re.search(_RELEASE_WORD, part, re.I):
            first, last = int(found[1]), int(found[2] if len(found[2]) == 4 else found[1][:2] + found[2])
            return (first, last) if first <= last else None
    return None


def claims_session(text):
    """The text speaks of when something was recorded, by year, decade or period."""
    return bool(re.search(rf'{_YEAR}.{{0,25}}?(?:{_SESSION_WORD})|(?<!\d)[2-9]0\s*(?:년대|s\b)\D{{0,8}}(?:{_SESSION_WORD})|'
                          r'녹음\s*(?:시기|연도|년도|세션)|시기\S*\s*(?:\S+\s){0,2}?(?:녹음|연주)|원\s*녹음|'
                          r'(?:초기|후기|말년|만년|전성기)\S*\s*(?:녹음|연주)', text or '', re.I))


def undated_lead(search, title):
    """The plan proposed a dated recording, and the release found does not carry that year."""
    years = set(re.findall(_YEAR, search.get('albumTitle') or search['term'])) - set(re.findall(_YEAR, title or ''))
    return bool(years) or claims_session(search.get('reason'))


def requested_years(direction):
    """Years in which the user wants the recording made. Empty when none is exact."""
    if re.search(rf'{_YEAR}\s*년?대?\s*(?:이후|이전|부터|까지|~|-|–|전후|무렵|쯤|경)', direction or ''):
        return set()
    years = set()
    for match in re.finditer(rf'({_YEAR})\s*(년대|s\b)?(?=.{{0,25}}?(?:{_SESSION_WORD}))(?!\s*년?대?에?\s*(?:{_RELEASE_WORD}))', direction or '', re.I):
        first = int(match[1])
        years.update(str(first + n) for n in range(10 if match[2] else 1))
    return years


def supported_reason(reason, album):
    """Drop an explanation that dates the music unless the catalogue states that recording year.
    A release date is no evidence: the same session is released many times."""
    years = set(re.findall(_YEAR, reason or ''))
    if not years and not claims_session(reason):
        return reason
    return reason if years and years == {album.get('recordedYear') or recorded_year(album)} else ''
