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
    'Debussy': (r'debussy', '드뷔시'), 'Dvořák': (r'dvorak', '드보르[자작][크]?'), 'Elgar': (r'elgar', '엘가'),
    'Franck': (r'franck', '프랑크'), 'Grieg': (r'grieg', '그리그'), 'Handel': (r'h(?:a|ä|ae)ndel', '헨델'), 'Haydn': (r'haydn', '하이든'),
    'Liszt': (r'liszt', r'프란츠 리스트|리스트(?=의?\s*(?:\d+\s*번\s*)?피아노)'), 'Mahler': (r'mahler', '말러'), 'Mendelssohn': (r'mendelssohn', '멘델스존'),
    'Mozart': (r'mozart', '모차르트'), 'Nielsen': (r'nielsen', '닐센'), 'Paganini': (r'paganini', '파가니니'),
    'Prokofiev': (r'prokofi?j?e(?:v|w|ff)', '프로코피예프|프로코피에프'),
    'Rachmaninoff': (r'ra[ck]h?maninn?o(?:ff|v|w)', '라흐마니노[프브]'), 'Ravel': (r'ravel', '모리스 라벨'),
    'Saint-Saëns': (r'saint[- ]sa[eë]ns', '생상스'), 'Schubert': (r'schubert', '슈베르트'), 'Schumann': (r'schumann', '슈만'),
    'Scriabin': (r's[ck]rj?iabin|skrjabin', '스크[랴리]빈'), 'Shostakovich': (r's?c?h?ostako(?:v|w)i(?:ch|tch|tsch)', '쇼스타코비치'),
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
    'Cello Suite': (r'(?:cello suites?|suites? for (?:solo cello|(?:unaccompanied )?cello(?: solo)?))', r'(?:무반주\s*)?첼로\s*모음곡'),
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
    ('Brahms', 'Violin Sonata'): {1: (78,), 2: (100,), 3: (108,)}, ('Schumann', 'Violin Sonata'): {1: (105,), 2: (121,)},
    ('Schumann', 'Symphony'): {1: (38,), 2: (61,), 3: (97,), 4: (120,)}, ('Mendelssohn', 'Symphony'): {3: (56,), 4: (90,), 5: (107,)},
    ('Prokofiev', 'Violin Sonata'): {1: (80,), 2: (94,)}, ('Brahms', 'Cello Sonata'): {1: (38,), 2: (99,)},
    ('Saint-Saëns', 'Cello Concerto'): {1: (33,), 2: (119,)}, ('Bruch', 'Violin Concerto'): {1: (26,), 2: (44,), 3: (58,)},
    ('Mendelssohn', 'Piano Trio'): {1: (49,), 2: (66,)}, ('Brahms', 'Piano Trio'): {1: (8,), 2: (87,), 3: (101,)},
    ('Shostakovich', 'Symphony'): {1: (10,), 5: (47,), 6: (54,), 7: (60,), 8: (65,), 9: (70,), 10: (93,)},
    ('Shostakovich', 'String Quartet'): {8: (110,)}, ('Sibelius', 'Symphony'): {1: (39,), 2: (43,), 3: (52,), 4: (63,), 5: (82,), 7: (105,)},
    ('Dvořák', 'Symphony'): {7: (70,), 8: (88,), 9: (95,)},
}


def _plain(text):
    """Latin letters without accents, so 'Rachmaniñov' and 'Dvorák' are read too. Korean stays joined."""
    text = unicodedata.normalize('NFC', text or '')
    return ''.join(unicodedata.normalize('NFD', char)[0] if '\u00c0' <= char <= '\u024f' else char for char in text)


def _clean(text):
    """Accents joined, 'on a Theme of Paganini' removed: a theme's author is not the composer."""
    text = _plain(text)
    return re.sub(r'\b(?:themes? (?:of|by|from)|hommage à|homage to|after)\s+(?:[a-z.]+\s+){0,2}?[^\W\d_]+', ' ', text, flags=re.I)


def _mentions(text):
    """[(start, end, composer)] in order of appearance."""
    text = _plain(text)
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


_KOREAN_FORMS = '|'.join(korean for _, korean in _FORMS.values())
_LATIN_FORMS = '|'.join(latin for latin, _ in _FORMS.values())
_SHORT = ((r'라\s*피협', '라흐마니노프 피아노 협주곡'), (r'(?<![가-힣])라흐(?!마)', '라흐마니노프'), (r'차이콥(?!스키)', '차이콥스키'),
          (r'쇼스타(?!코)', '쇼스타코비치'), (r'피협', '피아노 협주곡'), (r'바협', '바이올린 협주곡'), (r'첼협', '첼로 협주곡'))
_ORDINALS = (('첫', 'first', '1st'), ('두', 'second', '2nd'), ('세', 'third', '3rd'), ('네', 'fourth', '4th'), ('다섯', 'fifth', '5th'),
             ('여섯', 'sixth', '6th'), ('일곱', 'seventh', '7th'), ('여덟', 'eighth', '8th'), ('아홉', 'ninth', '9th'))
# Composers whose numbered concertos are for one instrument, and those numbered in symphonies only.
_ONE_CONCERTO = dict.fromkeys(('Rachmaninoff', 'Tchaikovsky', 'Chopin', 'Liszt', 'Beethoven', 'Brahms'), '피아노 협주곡')
_SYMPHONISTS = ('Mahler', 'Bruckner')


def spelled_out(direction):
    """The request with every way to name a numbered work turned into '피아노 협주곡 1번'."""
    text = unicodedata.normalize('NFC', direction or '')
    for short, full in _SHORT:
        text = re.sub(short, full, text)
    for number, (korean, *latin) in enumerate(_ORDINALS, 1):
        text = re.sub(rf'{korean}\s*번째\s*(?={_KOREAN_FORMS})', f'{number}번 ', text)
        text = re.sub(rf"\b(?:{'|'.join(latin)})\s+({_LATIN_FORMS})\b", rf'\1 No. {number}', text, flags=re.I)
    composers = {name for *_, name in _mentions(text)}
    composer = next(iter(composers)) if len(composers) == 1 else ''
    if composer in _ONE_CONCERTO:
        # '협주곡 1번' and 'Concerto No. 1 for piano' leave the instrument out or put it last.
        text = re.sub(r'(?<!피아노)(?<!피아노 )(?<!바이올린)(?<!바이올린 )(?<!첼로)(?<!첼로 )협주곡', _ONE_CONCERTO[composer], text)
        text = re.sub(r'(?<!piano )(?<!violin )(?<!cello )\bconcerto\s+(?=(?:no\.?\s*|#\s*)?\d)', 'Piano Concerto ', text, flags=re.I)
    # '제 1 피아노 협주곡', '피아노 협주곡 no. 1', '피아노 협주곡 1'. A count, a year or a movement is no number of a work.
    text = re.sub(rf'제\s*(\d+)\s*(?={_KOREAN_FORMS})', r'\1번 ', text)
    text = re.sub(rf'({_KOREAN_FORMS})\s*(?:no\.?|nr\.?|#|제)?\s*(\d{{1,3}})(?![\d.%년월일장개곡분대종]|\s*(?:번|악장|가지|장|개))', r'\1 \2번', text, flags=re.I)
    for match in reversed(list(re.finditer(rf'(?<!\d)(\d+)\s*번\s*({_KOREAN_FORMS})', text))):
        # '1번 피아노 협주곡', unless that number belongs to the form before it or another one follows.
        if not re.search(rf'(?:{_KOREAN_FORMS})\s*(?:제\s*)?$', text[:match.start()]) and not re.match(r'\s*(?:제\s*)?\d+\s*번', text[match.end():]):
            text = text[:match.start()] + f'{match[2]} {match[1]}번' + text[match.end():]
    if composer in _SYMPHONISTS and not re.search(rf'{_KOREAN_FORMS}|{_LATIN_FORMS}', text, re.I):
        text = re.sub(r'(?<!\d)(\d{1,2})\s*번(?!\s*(?:째|들|반복|정도|연속))', r'교향곡 \1번', text)
    return text


# Surnames as catalogues print them, and the Korean forms that requests use. Not complete: a
# performer missing here is left to the AI, and the album is shown without this check.
_PERFORMERS = {
    'abbado': '아바도', 'argerich': '아르헤리치', 'ashkenazy': '아쉬케나지|아슈케나지', 'barenboim': '바렌보임', 'bernstein': '번스타인', 'bohm': '뵘',
    'boulez': '불레즈', 'brendel': '브렌델', 'bychkov': '비치코프', 'celibidache': '첼리비다케', 'cho': '조성진', 'davis': '데이비스', 'dudamel': '두다멜',
    'evans': '에반스', 'fischer': '피셔', 'furtwangler': '푸르트벵글러', 'gilels': '길렐스', 'gould': '굴드', 'haitink': '하이팅크', 'heifetz': '하이페츠',
    'horowitz': '호로비츠', 'jansons': '얀손스|잔송스', 'jarrett': '자렛', 'kaplan': '카플란', 'karajan': '카라얀', 'kempff': '켐프', 'kleiber': '클라이버',
    'klemperer': '클렘페러', 'lang': '랑랑', 'lim': '임윤찬', 'mravinsky': '므라빈스키', 'oistrakh': '오이스트라흐', 'olafsson': '올라프손', 'perahia': '페라이어',
    'perlman': '펄만', 'pollini': '폴리니', 'rana': '라나', 'rattle': '래틀', 'richter': '리히터', 'rostropovich': '로스트로포비치',
    'seguin': r'네제\s*-?\s*세[겡갱]', 'solti': '솔티', 'toscanini': '토스카니니', 'vanska': '벤스케', 'walter': '발터', 'wang': r'유자\s*왕',
    'zimerman': '짐머만|지메르만',
}
_AFTER = (r'\s*(?:이나|의?|을|를|은|는|이|가|와|과)?\s*(?:(?:피아노|바이올린|첼로|현악|제?\s*\d+\s*번?)\s*){0,3}(?:연주|녹음|음반|작품|곡|협주곡|교향곡|소나타|사중주)?\s*(?:제?\s*\d+\s*번)?(?:은|는|을|를)?\s*'
          r'(?:말고|제외|빼고|외에|이외|대신|아닌|처럼|같은|비슷|좋아|즐겨|다음|except)')
_BEFORE = r'\b(?:except|besides|unlike|like|not|(?:other|rather) than|instead of|similar to)\s+(?:\w+\s+){0,2}$'


def _set_aside(text, start, end):
    """The name at this place is excluded, compared or only mentioned: '카라얀 말고', 'like Bernstein'."""
    return bool(re.match(_AFTER, text[end:], re.I) or re.search(_BEFORE, text[:start], re.I))


def asked_performers(direction):
    """Surnames of the performers whose recording of a work is requested."""
    text, found = _plain(direction), set()
    for latin, korean in _PERFORMERS.items():
        for match in re.finditer(rf'\b{latin}\b|(?<![가-힣])(?:{korean})(?=[^가-힣]|$|의|가|는|은|이|을|를|와|과|도|하고|랑|처럼)', text, re.I):
            if not _set_aside(text, *match.span()):
                found.add(latin)
    return found


def excluded_names(direction):
    """(composers, performers) that the request rules out: '브람스나 슈베르트 말고', '카라얀은 제외하고', 'except Mahler'."""
    text = _plain(direction)
    marks = [(start, end, 0, name) for start, end, name in _mentions(text)]
    marks += [(*m.span(), 1, latin) for latin, korean in _PERFORMERS.items() for m in re.finditer(rf'\b{latin}\b|(?<![가-힣])(?:{korean})', text, re.I)]
    found, following = (set(), set()), None
    for start, end, kind, name in sorted(marks, reverse=True):
        out = (re.match(r'\s*(?:의|은|는|을|를)?\s*(?:(?:음악|작품|곡|연주|녹음|음반)\S?\s*)?(?:말고|제외|빼고|아닌)', text[end:])
               or re.search(r'\b(?:except|excluding|without|not|no)\s+$', text[:start], re.I)
               or following and re.fullmatch(r'\s*(?:이?나|와|과|하고|랑|,|or|and)\s*', text[end:following]))
        following = start if out else None
        if out:
            found[kind].add(name)
    return found


def credited(album, surnames):
    """One of these performers is in the album's credits."""
    credits = _plain(f"{album.get('artists') or ''} {album.get('matchedArtists') or ''}")
    return any(re.search(rf'\b{name}\b', credits, re.I) for name in surnames)


def names_nothing(album, work):
    """No verified track, and the release title gives neither the composer nor the work."""
    title = _clean(album.get('title'))
    return not album.get('matchedTrack') and work[0] not in composers_named(title) and not _named_in(title, work)


def another_composer(album, direction):
    """The request names composers and a numbered work that was not settled, and the album names only others.
    This holds for wordings that asked_work() does not read, so a wrong composer is never let through."""
    text = _plain(spelled_out(direction))
    marks = _mentions(text)
    if any(_set_aside(text, start, end) for start, end, _ in marks):
        return False
    wanted = {name for *_, name in marks}
    if not wanted or not re.search(rf'\d|{_KOREAN_FORMS}|{_LATIN_FORMS}|협주곡|소나타|concerto|sonata', text, re.I):
        return False
    track, title = composers_named(album.get('matchedTrack')), composers_named(album.get('title'))
    return bool(track and not track & wanted or title and not title & wanted)


def asked_work(direction):
    """(composer, form, number) when the request names exactly one numbered work, else None."""
    text = spelled_out(direction)
    composers = {name for *_, name in _mentions(text)}
    works = {(form, number) for form, number in _numbers(text)}
    for (composer, form, number), nickname in _NICKNAMES.items():
        if re.search(rf'(?<![^\W\d_])(?:{nickname})', text, re.I) and composers <= {composer} and works <= {(form, number)}:
            # '주피터' alone could be a planet or a band, so the composer or the form has to be there too.
            if composers or works or re.search(rf'{_FORMS[form][0]}|{_FORMS[form][1]}', text, re.I):
                return composer, form, number
    return (*composers, *works.pop()) if len(composers) == len(works) == 1 else None


def asked_works(direction):
    """Every work of a request such as '라흐마니노프 피아노 협주곡 1번과 슈만 교향곡 2번'. Empty unless each composer is
    followed by one readable work: with any other order it is not clear which number belongs to whom."""
    text = spelled_out(direction)
    marks = _mentions(text)
    if len(marks) < 2 or _numbers(text[:marks[0][0]]):
        return []
    ends = [start for start, *_ in marks[1:]] + [len(text)]
    works = [asked_work(text[start:end]) for (start, *_), end in zip(marks, ends)]
    return works if all(works) and len(set(works)) > 1 else []


def without_work(direction, work):
    """The request with the words that name this work removed."""
    direction = spelled_out(direction)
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
