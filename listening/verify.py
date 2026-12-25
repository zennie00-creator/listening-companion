"""Does a catalogue row really hold the work and the performer that the user asked for?

The request is read on its own and compared with the track title, the credits and the
release title. What the planner says about a lead is no evidence here. Every answer is
'match', 'other' or 'unknown'; only 'match' may be shown as the requested work."""
import re
import unicodedata

# Latin surnames as releases print them, and the Korean forms that requests use.
_COMPOSERS = {
    'Bach': (r'bach', '바흐'), 'Bartók': (r'bart[oó]k', '바르톡|버르토크'), 'Beethoven': (r'beethoven', '베토벤'),
    'Berlioz': (r'berlioz', '베를리오즈'), 'Brahms': (r'brahms', '브람스'), 'Britten': (r'britten', '브리튼'),
    'Bruch': (r'bruch', '브루흐'), 'Bruckner': (r'bruckner', '브루크너'), 'Chopin': (r'chopin', '쇼팽'),
    'Debussy': (r'debussy', '드뷔시'), 'Dvořák': (r'dvo[rř][aá]k', '드보르[자작][크]?'), 'Elgar': (r'elgar', '엘가'),
    'Franck': (r'franck', '프랑크'), 'Grieg': (r'grieg', '그리그'), 'Handel': (r'h(?:a|ä|ae)ndel', '헨델'), 'Haydn': (r'haydn', '하이든'),
    'Liszt': (r'liszt', '프란츠 리스트'), 'Mahler': (r'mahler', '말러'), 'Mendelssohn': (r'mendelssohn', '멘델스존'),
    'Mozart': (r'mozart', '모차르트'), 'Nielsen': (r'nielsen', '닐센'), 'Paganini': (r'paganini', '파가니니'),
    'Prokofiev': (r'prokofi?j?e(?:v|w|ff)', '프로코피예프|프로코피에프'),
    'Rachmaninoff': (r'ra[ck]h?maninn?o(?:ff|v|w)', '라흐마니노[프브]'), 'Ravel': (r'ravel', '모리스 라벨'),
    'Saint-Saëns': (r'saint[- ]sa[eë]ns', '생상스'), 'Schubert': (r'schubert', '슈베르트'), 'Schumann': (r'schumann', '슈만'),
    'Scriabin': (r's[ck]rj?iabin|skrjabin', '스크[랴리]빈'), 'Shostakovich': (r's?ch?ostako(?:v|w)i(?:ch|tch|tsch)', '쇼스타코비치'),
    'Sibelius': (r'sibelius', '시벨리우스'), 'Strauss': (r'strauss', '슈트라우스'), 'Stravinsky': (r'stra[vw]insky', '스트라빈스키'),
    'Tchaikovsky': (r't?s?ch?aiko[vw]sky', '차이코[프브]스키|차이콥스키'), 'Vivaldi': (r'vivaldi', '비발디'),
}
_FORMS = {  # Most specific first: 'Piano Concerto' also contains 'Concerto'.
    'Piano Concerto': (r'(?:piano concert(?:o|i|os)|klavierkonzerte?|concert(?:o|os|i)? pour piano|concerto for piano(?: and orchestra)?)', r'피아노\s*(?:협주곡|콘체르토)'),
    'Violin Concerto': (r'(?:violin concert(?:o|i|os)|violinkonzerte?|concerto for violin(?: and orchestra)?)', r'바이올린\s*(?:협주곡|콘체르토)'),
    'Cello Concerto': (r'(?:cello concert(?:o|i|os)|cellokonzerte?|concerto for cello(?: and orchestra)?)', r'첼로\s*(?:협주곡|콘체르토)'),
    'Piano Sonata': (r'(?:piano sonatas?|klaviersonaten?)', r'피아노\s*소나타'),
    'Violin Sonata': (r'violin sonatas?', r'바이올린\s*소나타'), 'Cello Sonata': (r'cello sonatas?', r'첼로\s*소나타'),
    'String Quartet': (r'(?:string quartets?|streichquartette?)', r'현악\s*(?:사중주|4중주)'),
    'Piano Trio': (r'(?:piano trios?|klaviertrios?)', r'피아노\s*(?:삼중주|3중주)'),
    'Cello Suite': (r'(?:cello suites?|suites? for (?:solo cello|(?:unaccompanied )?cello(?: solo)?))', r'첼로\s*모음곡'),
    'Symphony': (r'(?:symphon(?:y|ies|ie|ien)|sinfoni(?:e|en|a|as))', r'(?:교향곡|심포니)'),
}
_KOREAN_NUMBER = r'\s*((?:제\s*)?\d+\s*번(?:\s*(?:과|와|하고|및|,|·)\s*(?:제\s*)?\d+\s*번)*)'
_NUMBER = r'\s*(?:no|nr|nos|nrs|#)?\s*[.#]?\s*'
# Nicknames that settle one numbered work. 비창 is left out: it names a symphony and a sonata.
_NICKNAMES = {
    ('Mozart', 'Symphony', 41): r'jupiter|주피터', ('Mahler', 'Symphony', 1): r'titan|거인', ('Mahler', 'Symphony', 2): r'resurrection|auferstehung|부활',
    ('Beethoven', 'Symphony', 3): r'eroica|영웅\s*교향곡|교향곡\s*영웅', ('Beethoven', 'Symphony', 5): r'운명\s*교향곡|교향곡\s*운명',
    ('Beethoven', 'Symphony', 6): r'pastoral[e]?|전원\s*교향곡|교향곡\s*전원', ('Beethoven', 'Symphony', 9): r'choral|합창\s*교향곡|교향곡\s*합창',
    ('Beethoven', 'Piano Concerto', 5): r'emperor|황제', ('Beethoven', 'Piano Sonata', 14): r'moonlight|월광',
    ('Dvořák', 'Symphony', 9): r'new world|신세계',
}
# Opus or Köchel numbers of works that share their number with another work. A coupling
# can print two 'Piano Concerto No. 1' tracks; the opus tells whose it is.
_OPUS = {
    ('Rachmaninoff', 'Piano Concerto'): {1: (1,), 2: (18,), 3: (30,), 4: (40,)}, ('Rachmaninoff', 'Symphony'): {1: (13,), 2: (27,), 3: (44,)},
    ('Tchaikovsky', 'Piano Concerto'): {1: (23,), 2: (44,), 3: (75,)},
    ('Tchaikovsky', 'Symphony'): {1: (13,), 2: (17,), 3: (29,), 4: (36,), 5: (64,), 6: (74,)},
    ('Brahms', 'Symphony'): {1: (68,), 2: (73,), 3: (90,), 4: (98,)}, ('Brahms', 'Piano Concerto'): {1: (15,), 2: (83,)},
    ('Beethoven', 'Symphony'): {1: (21,), 2: (36,), 3: (55,), 4: (60,), 5: (67,), 6: (68,), 7: (92,), 8: (93,), 9: (125,)},
    ('Beethoven', 'Piano Concerto'): {1: (15,), 2: (19,), 3: (37,), 4: (58,), 5: (73,)},
    ('Prokofiev', 'Piano Concerto'): {1: (10,), 2: (16,), 3: (26,), 4: (53,), 5: (55,)}, ('Prokofiev', 'Violin Concerto'): {1: (19,), 2: (63,)},
    ('Shostakovich', 'Piano Concerto'): {1: (35,), 2: (102,)}, ('Shostakovich', 'Violin Concerto'): {1: (77, 99), 2: (129,)},
    ('Shostakovich', 'Cello Concerto'): {1: (107,), 2: (126,)},
    ('Mendelssohn', 'Piano Concerto'): {1: (25,), 2: (40,)}, ('Chopin', 'Piano Concerto'): {1: (11,), 2: (21,)},
    ('Chopin', 'Piano Sonata'): {1: (4,), 2: (35,), 3: (58,)},
    ('Saint-Saëns', 'Piano Concerto'): {1: (17,), 2: (22,), 3: (29,), 4: (44,), 5: (103,)},
    ('Dvořák', 'Symphony'): {7: (70,), 8: (88,), 9: (95,)},
}


def _clean(text):
    """Accents joined, 'on a Theme of Paganini' removed: a theme's author is not the composer."""
    text = unicodedata.normalize('NFC', text or '')
    return re.sub(r'\b(?:themes? (?:of|by|from)|hommage à|homage to|after)\s+(?:[a-z.]+\s+){0,2}?[^\W\d_]+', ' ', text, flags=re.I)


def _mentions(text):
    """[(start, end, composer)] in order of appearance."""
    found = [(m.start(), m.end(), name) for name, (latin, korean) in _COMPOSERS.items()
             for m in re.finditer(rf'(?<![^\W\d_])(?:{latin})(?![^\W\d_])|(?<![가-힣])(?:{korean})', text, re.I)]
    return sorted(found)


def composers_named(text):
    return {name for *_, name in _mentions(_clean(text))}


def _numbers(text):
    """{(form, number)} printed after a form name, with 'Nos. 1-4' and 'Nos. 2 & 3' spelled out."""
    found, taken = set(), []
    for form, (latin, korean) in _FORMS.items():
        for match in re.finditer(rf'\b{latin}{_NUMBER}(\d+(?:\s*(?:-|–|&|,|/|\band\b|\bund\b)\s*(?:no\.?\s*)?\d+(?!\s*(?:in|major|minor)\b))*)|{korean}{_KOREAN_NUMBER}', text, re.I):
            if any(start <= match.start() < end for start, end in taken):
                continue
            taken.append(match.span())
            listed = match[1] or ', '.join(re.findall(r'\d+', match[2]))
            for part in re.split(r'\s*(?:&|,|/|\band\b|\bund\b)\s*', listed, flags=re.I):
                ends = [int(n) for n in re.findall(r'\d+', part)]
                if len(ends) == 2 and ends[0] < ends[1] <= ends[0] + 40:
                    found.update((form, n) for n in range(ends[0], ends[1] + 1))
                else:
                    found.update((form, n) for n in ends)
    # Korean also puts the number first: '2번 피아노 협주곡'. Numbers read above are taken.
    rest = ''.join(' ' if any(start <= i < end for start, end in taken) else char for i, char in enumerate(text))
    for form, (_, korean) in _FORMS.items():
        for match in re.finditer(rf'(?<!\d)(\d+)\s*번\s*{korean}', rest):
            found.add((form, int(match[1])))
    return found


def asked_work(direction):
    """(composer, form, number) when the request names exactly one numbered work, else None."""
    text = unicodedata.normalize('NFC', direction or '')
    composers = {name for *_, name in _mentions(text)}
    works = {(form, number) for form, number in _numbers(text)}
    for (composer, form, number), nickname in _NICKNAMES.items():
        if re.search(rf'(?<![^\W\d_])(?:{nickname})', text, re.I) and composers <= {composer} and works <= {(form, number)}:
            # '주피터' alone could be a planet or a band, so the composer or the form has to be there too.
            if composers or works or re.search(rf'{_FORMS[form][0]}|{_FORMS[form][1]}', text, re.I):
                return composer, form, number
    return (*composers, *works.pop()) if len(composers) == len(works) == 1 else None


def without_work(direction, work):
    """The request with the words that name this work removed."""
    form, number = _FORMS[work[1]], work[2]
    patterns = ['|'.join(_COMPOSERS[work[0]]), _NICKNAMES.get(work), '|'.join(form),
                rf'(?:제\s*)?{number}\s*번|(?:no\.?\s*|#\s*)?(?<!\d){number}(?!\d)']
    for pattern in filter(None, patterns):
        direction = re.sub(pattern, ' ', direction, flags=re.I)
    return direction


def title_of(work):
    """('Rachmaninoff', 'Piano Concerto No. 2')"""
    return work[0], f'{work[1]} No. {work[2]}'


def _opus(text):
    return {int(n) for n in re.findall(r'\bop(?:us)?\.?\s*(\d+)', text, re.I)}


def _named_in(text, work):
    """The form and number, or the work's nickname, stand in this text."""
    nickname = _NICKNAMES.get(work)
    return work[1:] in _numbers(text) or bool(nickname and re.search(rf'\b(?:{nickname})\b', text, re.I))


def _by_title(album, work):
    """Which composer's work does the release title list? The text after a name belongs to that name."""
    title = _clean(album.get('title'))
    marks = _mentions(title)
    names = {name for *_, name in marks}
    if not names:
        # MusicBrainz credits composers too. Britten can be Mozart's conductor, so a credit never rejects.
        credited = composers_named(album.get('artists'))
        return 'match' if credited == {work[0]} else 'unknown'
    if names == {work[0]}:
        return 'match'
    if work[0] not in names:
        return 'other'
    parts = {}
    for index, (_, end, name) in enumerate(marks):
        parts.setdefault(name, []).append(title[end:marks[index + 1][0] if index + 1 < len(marks) else None])
    ours = any(_named_in(part, work) for part in parts[work[0]])
    theirs = any(_named_in(part, work) for name, texts in parts.items() if name != work[0] for part in texts)
    return 'match' if ours and not theirs else 'other' if theirs and not ours else 'unknown'


def check_work(album, work):
    """'match' only when catalogue text names the form and number and shows whose work it is."""
    track = _clean(album.get('matchedTrack'))
    title = album.get('title') or ''
    if not track:
        # No track was verified. The release title may still list the work.
        return _by_title(album, work) if _named_in(_clean(title), work) else 'unknown'
    if not _named_in(track, work):
        return 'other' if _numbers(track) else 'unknown'
    composers = {name for *_, name in _mentions(track)}
    if composers:
        return 'match' if work[0] in composers else 'other'
    known, printed = _OPUS.get(work[:2], {}).get(work[2]), _opus(track)
    if known and printed:
        return 'match' if printed & set(known) else 'other'
    return _by_title(album, work)
