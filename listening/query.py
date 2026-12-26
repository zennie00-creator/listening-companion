"""Korean search text in the spelling that US catalogues and Roon list.

This is a table of canonical names, not a translation. If any Korean word is not in
the table the English form stays empty, because half-translated text finds the wrong
music. Callers search the English form first and may retry the original once."""
import re
import unicodedata
from .identity import _COMPOSERS, _SPELLINGS, _SURNAMES, _TITLES, catalogue_words, composer_key

HANGUL = re.compile('[가-힣]')

_NAMES = {'라흐마니노프': 'Rachmaninoff', '림스키코르사코프': 'Rimsky-Korsakov', '생상스': 'Saint-Saëns',
          '드보르작': 'Dvořák', '드보르자크': 'Dvořák', '야나체크': 'Janáček', '바르톡': 'Bartók',
          '차이코프스키': 'Tchaikovsky', '차이콥스키': 'Tchaikovsky', '라흐마니노브': 'Rachmaninoff',
          '무소르그스키': 'Mussorgsky', '리하르트 슈트라우스': 'Richard Strauss', '요한 슈트라우스': 'Johann Strauss'}
PERFORMERS = {
    '길버트 카플란': 'Gilbert Kaplan', '카를로스 클라이버': 'Carlos Kleiber',
    '이반 피셔': 'Iván Fischer', '사이먼 래틀': 'Simon Rattle',
    '게오르그 솔티': 'Georg Solti', '세르지우 첼리비다케': 'Sergiu Celibidache',
    '헤르베르트 폰 카라얀': 'Herbert von Karajan', '카라얀': 'Karajan', '레너드 번스타인': 'Leonard Bernstein',
    '번스타인': 'Bernstein', '클라우디오 아바도': 'Claudio Abbado', '아바도': 'Abbado', '래틀': 'Rattle',
    '솔티': 'Solti', '첼리비다케': 'Celibidache', '카플란': 'Kaplan', '오스모 벤스케': 'Osmo Vänskä',
    '빌헬름 푸르트벵글러': 'Wilhelm Furtwängler', '푸르트벵글러': 'Furtwängler', '마리스 얀손스': 'Mariss Jansons',
    '베르나르트 하이팅크': 'Bernard Haitink', '하이팅크': 'Haitink', '피에르 불레즈': 'Pierre Boulez',
    '글렌 굴드': 'Glenn Gould', '빌 에반스': 'Bill Evans', '키스 자렛': 'Keith Jarrett', '마일스 데이비스': 'Miles Davis',
    '임윤찬': 'Yunchan Lim', '비킹구르 올라프손': 'Víkingur Ólafsson', '머레이 페라이어': 'Murray Perahia',
    '베아트리체 라나': 'Beatrice Rana', '랑랑': 'Lang Lang', '세묜 비치코프': 'Semyon Bychkov',
    '야닉 네제-세겡': 'Yannick Nézet-Séguin',
    '불레즈': 'Boulez', '바렌보임': 'Barenboim', '다니엘 바렌보임': 'Daniel Barenboim', '얀손스': 'Jansons', '잔송스': 'Jansons',
    '리히터': 'Richter', '아쉬케나지': 'Ashkenazy', '아슈케나지': 'Ashkenazy', '짐머만': 'Zimerman', '지메르만': 'Zimerman',
    '빈 필하모닉': 'Wiener Philharmoniker', '빈 필': 'Wiener Philharmoniker',
    '베를린 필하모닉': 'Berliner Philharmoniker', '베를린 필': 'Berliner Philharmoniker',
}
_FORMS = {'피아노 협주곡': 'Piano Concerto', '바이올린 협주곡': 'Violin Concerto', '첼로 협주곡': 'Cello Concerto',
          '피아노 소나타': 'Piano Sonata', '바이올린 소나타': 'Violin Sonata', '첼로 소나타': 'Cello Sonata',
          '현악 사중주': 'String Quartet', '현악사중주': 'String Quartet', '피아노 삼중주': 'Piano Trio',
          '무반주 첼로 모음곡': 'Cello Suite', '교향곡': 'Symphony'}
# Titles that catalogues print as nicknames beside the numbered work.
_NICKNAMES = {'부활': 'Resurrection', '월광': 'Moonlight', '주피터': 'Jupiter', '신세계로부터': 'New World',
              '신세계': 'New World', '합창': 'Choral', '영웅': 'Eroica', '전원': 'Pastoral', '비창': 'Pathétique',
              '거인': 'Titan', '운명 교향곡': 'Symphony No. 5', '황제': 'Emperor', '사계': 'Four Seasons', '마태 수난곡': 'St. Matthew Passion'}


def _names():
    table = {korean: _NAMES.get(korean, latin.title()) for korean, latin in _COMPOSERS.items()}
    return {**table, **_NAMES, **PERFORMERS, **_NICKNAMES}


_TABLE = _names()


def _is_word(text, start, end):
    """A name must stand alone: '리스트' is not the end of '피아니스트'."""
    return (start == 0 or not HANGUL.match(text[start - 1])) and (end == len(text) or not HANGUL.match(text[end]))


# '라벨' is also a record label and '리스트' a list, so prose cannot name them.
_PROSE = {korean: composer_key(latin) for korean, latin in {**_COMPOSERS, **_NAMES}.items() if korean not in ('라벨', '리스트')}
_PARTICLE = r'(?=[^가-힣]|$|의|가|는|은|이|을|를|와|과|도|에)'


def composers_in(text):
    """Surnames of the composers that a sentence or a title names."""
    text = unicodedata.normalize('NFC', text or '')
    found = {_SPELLINGS.get(word, word) for word in catalogue_words(text)} & _SURNAMES
    return found | {key for korean, key in _PROSE.items() if re.search(r'(?<![가-힣])' + re.escape(korean) + _PARTICLE, text)}


def performers_in(text):
    """Surnames of the people that a Korean sentence names. Orchestras are left out: their names vary by language."""
    text = unicodedata.normalize('NFC', text or '')
    return {catalogue_words(latin)[-1] for korean, latin in PERFORMERS.items() if '필' not in korean
            and re.search(r'(?<![가-힣])' + re.escape(korean) + r'(?=[^가-힣]|$|의|가|는|은|이|을|를|와|과|도|에|보다|처럼)', text)}


def _replace(text, korean, english):
    pattern = re.compile(r'\s*'.join(map(re.escape, korean.split())))
    return pattern.sub(lambda m: f' {english} ' if _is_word(text, *m.span()) else m[0], text)


def catalogue_english(text):
    """Canonical English form, the text itself if it has no Korean, or '' if unsure."""
    text = unicodedata.normalize('NFC', text or '').strip()
    if not HANGUL.search(text):
        return text
    for pattern, title in _TITLES:
        if re.search('[가-힣]', pattern):
            text = re.sub(pattern, f' {title} ', text, flags=re.I)
    for korean in sorted(_FORMS, key=len, reverse=True):
        # The number belongs to the form: 교향곡 2번, 교향곡 제2번.
        text = re.sub(r'\s*'.join(map(re.escape, korean.split())) + r'\s*(?:제\s*)?(\d+)\s*번',
                      rf' {_FORMS[korean]} No. \1 ', text)
        text = _replace(text, korean, _FORMS[korean])
    for korean in sorted(_TABLE, key=len, reverse=True):
        text = _replace(text, korean, _TABLE[korean])
    return '' if HANGUL.search(text) else ' '.join(text.split())


def search_terms(text):
    """Queries to try in order for every provider: canonical English, then the original."""
    original = (text or '').strip()
    return list(dict.fromkeys(filter(None, (catalogue_english(original), original))))


def roon_text(album):
    """Short search text for Roon: catalogue title and at most two performers, or ''.

    Unknown Korean names are left out, never guessed. Nothing here contacts Roon."""
    title = re.sub(r'\([^()]*\)|\[[^\[\]]*\]', ' ', album.get('title') or '')
    title = catalogue_english(re.sub(r'\s-\s(?:Single|EP)\s*$', '', title)) or title
    credit = album.get('matchedArtists') or album.get('artists') or ''
    names = [catalogue_english(name) for name in re.split(r'\s*(?:,|;|&|·)\s*', credit)]
    names = [name for name in dict.fromkeys(names) if name and name.casefold() != 'various artists']
    return ' '.join(' '.join([title, *names[:2]]).replace(':', ' ').split())
