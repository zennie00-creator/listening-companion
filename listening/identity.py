"""Pure text rules for works, performers and recordings. No network, no Streamlit.

Every rule here compares catalogue text. None of it proves a recording session:
when the text does not say when a performance was recorded, the answer is unknown.
"""
import re
import unicodedata


# Letters that Unicode does not decompose, as US listings print them.
_LETTERS = str.maketrans({'ł': 'l', 'ø': 'o', 'đ': 'd', 'æ': 'ae', 'œ': 'oe'})


def normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text).casefold().translate(_LETTERS) if c.isalnum())


def fold(text):
    folded = unicodedata.normalize('NFKD', text.casefold()).translate(_LETTERS)
    return ''.join(c for c in folded if not unicodedata.combining(c))


def catalogue_words(text):
    return re.findall(r'[^\W\d_]+|\d+', fold(text))


def contains_name(text, name):
    phrase = ' '.join(catalogue_words(name))
    return bool(phrase) and f' {phrase} ' in (' ' + ' '.join(catalogue_words(text)) + ' ')


# Surnames used to separate "Composer: Work" from "Work: Movement" when a track
# listing gives no composer, and to compare Korean references with US listings.
_COMPOSERS = {
    '바흐': 'bach', '바르톡': 'bartok', '베토벤': 'beethoven', '베를리오즈': 'berlioz', '브람스': 'brahms',
    '브리튼': 'britten', '브루크너': 'bruckner', '쇼팽': 'chopin', '코플런드': 'copland', '드뷔시': 'debussy',
    '드보르자크': 'dvorak', '엘가': 'elgar', '헨델': 'handel', '하이든': 'haydn', '홀스트': 'holst',
    '야나체크': 'janacek', '리스트': 'liszt', '말러': 'mahler', '멘델스존': 'mendelssohn', '모차르트': 'mozart',
    '무소륵스키': 'mussorgsky', '닐센': 'nielsen', '프로코피예프': 'prokofiev', '라흐마니노프': 'rachmaninoff',
    '라벨': 'ravel', '레스피기': 'respighi', '림스키코르사코프': 'korsakov', '생상스': 'saens',
    '쇤베르크': 'schoenberg', '슈베르트': 'schubert', '슈만': 'schumann', '쇼스타코비치': 'shostakovich',
    '시벨리우스': 'sibelius', '슈트라우스': 'strauss', '스트라빈스키': 'stravinsky', '차이콥스키': 'tchaikovsky',
    '비발디': 'vivaldi', '바그너': 'wagner',
}
# Releases print these surnames in more than one Latin spelling.
_SPELLINGS = {variant: name for name, variants in {
    'rachmaninoff': ('rachmaninov', 'rachmaninow', 'rakhmaninov'),
    'tchaikovsky': ('tchaikowsky', 'tschaikowsky', 'chaikovsky'),
    'prokofiev': ('prokofieff', 'prokofjew'), 'shostakovich': ('schostakowitsch', 'chostakovitch'),
    'mussorgsky': ('moussorgsky', 'musorgsky'), 'scriabin': ('skriabin', 'skrjabin'), 'stravinsky': ('strawinsky',),
    'handel': ('haendel',), 'glazunov': ('glazounov', 'glasunow'), 'korsakov': ('korsakow', 'korsakoff'),
    'schoenberg': ('schonberg',),
}.items() for variant in variants}
_SURNAMES = set(_COMPOSERS.values())


def composer_key(name):
    """Surname, so 'Gustav Mahler', 'Mahler' and '말러' name the same composer."""
    korean = _COMPOSERS.get(unicodedata.normalize('NFC', name or '').strip())
    if korean:
        return korean
    words = [w for w in catalogue_words(name or '') if w not in ('jr', 'sr', 'ii', 'iii')]
    return _SPELLINGS.get(words[-1], words[-1]) if words else ''


def names_composer(text, composer):
    key = composer_key(composer)
    group = [key, *(variant for variant, name in _SPELLINGS.items() if name == key)]
    # A first name adds nothing for these surnames: 'Sergey' has variants too.
    return any(contains_name(text, name) for name in (group if len(group) > 1 else (composer,)))


# Titles that catalogues print in more than one language.
_TITLES = [
    (r"l[’']oiseau de feu|불새|(?:the )?firebird", 'Firebird'),
    (r'(?:le )?sacre du printemps|봄의 제전|(?:the )?rite of spring', 'Rite of Spring'),
    (r"tableaux d[’']une exposition|전람회의 그림|pictures (?:at|from) an exhibition", 'Pictures at an Exhibition'),
    (r'환상 ?교향곡|fantastic symphony|symphonie fantastique', 'Symphonie fantastique'),
    (r'thus spoke zarathustra|차라투스트라는 이렇게 말했다|also sprach zarathustra', 'Also sprach Zarathustra'),
    (r"a hero[’']s life|영웅의 생애|ein heldenleben", 'Ein Heldenleben'),
    (r'sch?eherazade|sh[eé]h[eé]razade|세헤라자데|셰에라자드', 'Scheherazade'),
    (r'(?:the )?planets\b|행성', 'Planets'),
    (r'골드베르크 변주곡|goldberg[- ]variation(?:s|en)', 'Goldberg Variations'),
]
_GENERIC_SUITE = re.compile(r'\b(?:cello|violin|lute|keyboard|orchestral|english|french|piano|organ|guitar)\s*$', re.I)


def split_composer(name, composer=''):
    """Return (composer surname, rest), removing only a composer prefix."""
    surname = composer_key(composer)
    prefix, separator, rest = name.partition(':')
    if separator and rest.strip():
        words = {_SPELLINGS.get(w, w) for w in catalogue_words(prefix)}
        if not any(w.isdigit() for w in words):
            if surname and surname in words:
                return surname, rest.strip()
            known = composer_key(prefix)
            if not surname and known in _SURNAMES:
                return known, rest.strip()
    return surname, name.strip()


def work_stem(name):
    """A work title without key, opus, nickname or movement."""
    for pattern, title in _TITLES:
        name = re.sub(pattern, title, name, flags=re.I)
    name = re.sub(r'\b(?:symphony|symphonie|sinfonie|sinfonia)\s*(?:no|nr)?\s*[.#]?\s*(\d+)', r'Symphony No. \1', name, flags=re.I)
    name = re.sub(r'교향곡\s*(?:제\s*)?(\d+)\s*번', r'Symphony No. \1', name)
    stem = re.split(r'[:(]', name)[0]
    ballet = re.split(r'[,\s]*\b(?:suite|ballet)\b', stem, maxsplit=1, flags=re.I)[0]
    if ballet.strip() and not _GENERIC_SUITE.search(ballet):
        stem = ballet
    numbered = re.match(r'(.*?\d+)\s*(?:,|["“”\'‘-]|\bin\b|\bop\b|[A-G]\s*[♭♯#]?\s*[장단]조)', stem, re.I)
    if numbered and not re.match(r'\s*(?:op|k|kv|bwv|d|hob)\b', stem, re.I):
        stem = numbered[1]
    else:
        stem = re.split(r',?\s*\b(?:op|bwv|kv|k)\b[.\s]*\d', stem, maxsplit=1, flags=re.I)[0] or stem
    return ''.join(catalogue_words(stem))


def work_keys(composer, names):
    keys = set()
    for name in names:
        surname, rest = split_composer(name, composer)
        stem = work_stem(rest)
        if stem:
            keys.add((surname, stem))
    return keys


# Orchestras that catalogues print under two names. Extend only with verified pairs.
_ORCHESTRAS = [(r'wiener philharmoniker|vienna philharmonic(?: orchestra)?', 'Vienna Philharmonic'),
               (r'berliner philharmoniker|berlin philharmonic(?: orchestra)?', 'Berlin Philharmonic'),
               (r'bayerisches staatsorchester', 'Bavarian State Orchestra'),
               (r'new york philharmonic(?: orchestra)?|new yorker philharmoniker', 'New York Philharmonic')]


def performer_parts(credit):
    credit = credit or ''
    for pattern, name in _ORCHESTRAS:
        credit = re.sub(r'\b(?:' + pattern + r')\b', name, credit, flags=re.I)
    credit = re.sub(r'\b(?:sir|dame|the)\s+', '', credit, flags=re.I)
    parts = (normalize(part) for part in re.split(r'\s*(?:&|;|/|,|·|\band\b)\s*', credit, flags=re.I))
    return {part for part in parts if len(part) > 2}


def performer_key(credit):
    return '|'.join(sorted(performer_parts(credit)))


_ENSEMBLE = re.compile(r'orche?st|philharmoni|symphon|sinfoni|staatskapelle|kapelle|ensemble|choir|chorus|singverein|chor\b|consort|academy')


def soloists(credit):
    """Credits other than orchestras and choirs. Two conductors may share an orchestra."""
    return {part for part in performer_parts(credit) if not _ENSEMBLE.search(part)}


_RELEASE_YEAR = re.compile(r'remaster|edition|reissue|deluxe|\bmix\b|release', re.I)


def recorded_year(album):
    """One explicit performance year in catalogue text, or ''. Never a release or remaster year."""
    text = ' '.join(album.get(field) or '' for field in ('matchedTrack', 'title'))
    years = set()
    for part in re.split(r'[()\[\]]', text):
        if _RELEASE_YEAR.search(part):
            continue
        found = re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)', part)
        if re.search(r'\brecorded\b|\blive\b.*\d{4}|\b\d{4} (?:live )?recording\b', part, re.I):
            if re.search(r'\d{4}\s*[-–/]\s*\d{2}', part):
                return ''  # A span covers more than one possible session.
            years.update(found)
    return years.pop() if len(years) == 1 else ''


def edition_keys(album):
    """Conservative text keys for a release, and for a work with the same credits.

    A known composer or recording year is appended as a qualifier. Compare keys with
    shared_edition(), which treats a missing qualifier as unknown.
    """
    title = album.get('title') or ''
    title = re.sub(r'\s*[\[(][^()\[\]]*(?:remaster(?:ed)?|recorded|edition|deluxe|mix)\b[^()\[\]]*[\])]', '', title, flags=re.I)
    credit = normalize(album.get('artists') or '')
    year = album.get('recordedYear') or recorded_year(album)
    recorded = '/recorded/' + year if year else ''
    keys = {'album/' + credit + '/' + normalize(title) + recorded} if credit and title else set()
    performers = performer_key(album.get('matchedArtists') or album.get('artists') or '')
    for composer, stem in work_keys(album.get('verifiedComposer', ''), [album.get('matchedTrack') or '']):
        if performers:
            keys.add('work/' + performers + '/' + stem + ('/by/' + composer if composer else '') + recorded)
    return keys


def _qualified(key):
    base, _, year = key.partition('/recorded/')
    base, _, composer = base.partition('/by/')
    return base, composer, year


def _same_base(base, other):
    """Movements of one performance can list different credits: only the finale of
    Beethoven's Ninth names the singers. One credit inside the other is no difference."""
    if base == other or not (base.startswith('work/') and other.startswith('work/')):
        return base == other
    (_, performers, stem), (_, other_performers, other_stem) = base.split('/', 2), other.split('/', 2)
    first, second = set(performers.split('|')), set(other_performers.split('|'))
    return stem == other_stem and (first <= second or second <= first)


def shared_edition(keys, others):
    """'' when no key matches, 'same' when text identifies one edition or session,
    'unknown' when the same credits perform the same work and no year separates them."""
    relation = ''
    for base, composer, year in map(_qualified, keys):
        for other_base, other_composer, other_year in map(_qualified, others):
            if (not _same_base(base, other_base) or (year and other_year and year != other_year)
                    or (composer and other_composer and composer != other_composer)):
                continue
            if base.startswith('album/') or (year and year == other_year):
                return 'same'
            relation = 'unknown'
    return relation


def reference_work_keys(work):
    """Keys for the '작곡가 · 작품' form used by the dated references."""
    composer, _, title = work.partition(' · ')
    return work_keys(composer, [title]) if title else set()
