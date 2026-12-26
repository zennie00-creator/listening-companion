"""Explain an already selected card: verified facts, listening suggestion, unknowns.

The plan's reason was written before any catalogue lookup, so it is checked against
the verified track here and never promoted to a fact."""
import re
from . import music
from .query import composers_in, performers_in
from .verify import composers_named

_VERDICT = re.compile(r'최고|탁월|우수|뛰어난|극찬|훌륭|명확하게\s*들리|잘\s*들리|\b(?:best|excellent|superb|outstanding)\b', re.I)
_SOUND = re.compile(r'음질|녹음|음향|사운드|마스터|잔향|해상도|선명도|합성|\b(?:recording|sound|mastering)\b', re.I)
GENERAL = '일반 듣기 안내 · '  # Built from the track title alone; it would fit any recording.
_ROMAN = {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4, 'v': 5, 'vi': 6}


_ACTION = re.compile(r'들어\s*(?:보|봐)|따라가|비교|귀\s*(?:를\s*)?기울|살펴|확인해|짚어|느껴\s*보', re.I)


def unrated(text):
    """Drop sentences that present a sound quality as found, such as '잔향이 돋보이는 음반'. An invitation to listen stays."""
    sentences = re.split(r'(?<=[.!?。])\s+', (text or '').strip())
    return ' '.join(s for s in sentences if not _SOUND.search(s) or _ACTION.search(s) and not _VERDICT.search(s))


def _supported(reason):
    """Drop sentences that rate a recording. No one has listened to this release."""
    sentences = re.split(r'(?<=[.!?。])\s+', (reason or '').strip())
    return ' '.join(s for s in sentences if not (_VERDICT.search(s) and _SOUND.search(s)))


def _same_composer(reason, album):
    """Drop sentences about composers this album does not show. Some plans pair a cue
    for one composer's symphony with another composer's album."""
    shown = composers_in(' '.join(str(album.get(field) or '') for field in
                                  ('title', 'artists', 'matchedTrack', 'verifiedComposer', 'verifiedWork')))
    sentences = re.split(r'(?<=[.!?。])\s+', reason)
    kept = [s for s in sentences if not (shown and composers_in(s) and not shown & composers_in(s))]
    if len(kept) < len(sentences):
        music.discovery_event('listening cue names another composer', id=album['id'])
    return ' '.join(kept)


def _same_performers(reason, album):
    """Drop sentences that name a performer who is not on this album, such as one from the user's own notes."""
    credit = set(music.catalogue_words(' '.join(str(album.get(field) or '') for field in ('title', 'artists', 'matchedArtists'))))
    sentences = re.split(r'(?<=[.!?。])\s+', reason)
    kept = [s for s in sentences if performers_in(s) <= credit]
    if len(kept) < len(sentences):
        music.discovery_event('listening cue names another performer', id=album['id'])
    return ' '.join(kept)


def _other_work(reason, track):
    named = set(re.findall(r'(?:교향곡|협주곡|소나타|사중주)\s*(?:제\s*)?(\d+)\s*번', reason))
    named |= set(re.findall(r'\b(?:symphony|concerto|sonata|quartet)\s+no[.]?\s*(\d+)', reason, re.I))
    actual = set(re.findall(r'\b(?:symphony|concerto|sonata|quartet)\s+no[.]?\s*(\d+)', track, re.I))
    return bool(named and actual and not named & actual)


_VOICES = re.compile(r'합창|독창|성악|가수|소프라노|메조|테너|바리톤|\b(?:choir|chorus|choral|soprano)\b', re.I)
# Among these composers' numbered symphonies, the ones with singers. Other composers are not judged.
_SUNG = {'Mahler': {2, 3, 4, 8}, 'Beethoven': {9}, 'Mendelssohn': {2}, 'Shostakovich': {2, 3, 13, 14}, 'Bruckner': set(), 'Brahms': set(),
         'Tchaikovsky': set(), 'Dvořák': set(), 'Schubert': set(), 'Schumann': set(), 'Sibelius': set(), 'Mozart': set(), 'Rachmaninoff': set()}


def _voices(reason, album):
    """Drop sentences about singers on an album whose symphonies have none, such as Mahler 9."""
    text = f"{album.get('title')} {album.get('matchedTrack') or ''}"
    composer = composers_named(text)
    numbers = {int(n) for n in re.findall(r'\bsymphon\w*\s+no[.]?\s*(\d+)', text, re.I)}
    if len(composer) != 1 or not numbers or not composer <= set(_SUNG) or numbers & _SUNG[next(iter(composer))]:
        return reason
    if re.search(r'\b(?:symphonies|choir|chorus|chor)\b', f"{text} {album.get('artists')}", re.I):
        return reason
    kept = [s for s in re.split(r'(?<=[.!?。])\s+', reason) if not _VOICES.search(s)]
    return ' '.join(kept)


def _movement(spot, album):
    """'confirmed' if the movement or piece a cue names is on the album as far as the catalogue shows, else 'unconfirmed'."""
    named = {int(n) for n in re.findall(r'(\d+)\s*악장', spot)}
    piece = re.search(r'[〈<《]([^〉>》]+)[〉>》]', spot)
    if piece and re.search(r'[a-z]', piece[1], re.I) and music.normalize(piece[1]) not in music.normalize(_catalogue_text(album)):
        return 'unconfirmed'
    if not named:
        return ''
    numeral = re.search(r':\s*([ivIV]{1,3})\s*[.:]', album.get('matchedTrack') or '')
    return 'confirmed' if numeral and _ROMAN.get(numeral[1].lower()) in named else 'unconfirmed'


# What an AI says happens in the music has been wrong too often: it had strings and a horn open Rachmaninoff's second
# concerto, which opens with the piano alone. So only the place and the instruments are kept, as something to listen for.
_WHERE = ((r'도입|서주|첫머리|첫\s*부분|초반|시작', '도입부'), (r'중간|중반', '중간부'), (r'후반|후미|끝부분|마지막\s*부분|종결|코다|피날레', '후반부'))
_ORCHESTRAL = re.compile(r'orche?st|philharm|symphon|sinfon|staatskapelle|concerto|관현악|교향곡|협주곡', re.I)
_INSTRUMENTS = {  # name shown: (as an AI writes it, as a catalogue names a work for it)
    '피아노': (r'피아노', r'\bpiano\b'), '하프시코드': (r'하프시코드|쳄발로', r'harpsichord'), '오르간': (r'오르간', r'\borgan\b'), '기타': (r'기타(?!\s*등)', r'guitar'),
    '색소폰': (r'색소폰', r'\bsax'), '독주 바이올린': (r'독주\s*바이올린|바이올린\s*독주', r'violin concerto'), '바이올린': (r'바이올린', r'\bviolin|(?:piano|string) (?:trio|quartet|quintet)'),
    '비올라': (r'비올라', r'\bviola\b|(?:string|piano) (?:quartet|quintet)'), '첼로': (r'첼로', r'\bcello|(?:piano|string) (?:trio|quartet|quintet)'),
    '플루트': (r'플루트', r'\bflute'), '오보에': (r'오보에', r'\boboe'), '잉글리시 호른': (r'잉글리시\s*호른', r'english horn'), '클라리넷': (r'클라리넷', r'clarinet'),
    '바순': (r'바순|파곳', r'bassoon'), '호른': (r'(?<!잉글리시 )(?<!잉글리시)호른', r'\bhorn (?:concerto|trio|sonata)'), '트럼펫': (r'트럼펫', r'trumpet'),
    '현악': (r'(?<!관)(?:현악|현(?=[과의을은이\s,]))|저현', r'string (?:trio|quartet|quintet|sextet)'), '목관': (r'목관', r'wind quintet'), '금관': (r'금관', r'brass'), '타악기': (r'타악|팀파니|심벌', r'percussion')}
# A symphony or concerto may be asked for these without its title naming them. The others need the title or the credit.
_IN_ORCHESTRA = {'바이올린', '비올라', '첼로', '플루트', '오보에', '잉글리시 호른', '클라리넷', '바순', '호른', '트럼펫', '현악', '목관', '금관', '타악기'}


def _catalogue_text(album):
    return ' '.join(str(album.get(field) or '') for field in ('title', 'matchedTrack', 'verifiedWork', 'artists', 'matchedArtists'))


def _instruments(text, album):
    """The instruments a text names, as far as the kind of work or its credits make them likely."""
    known = _catalogue_text(album)
    orchestral = _ORCHESTRAL.search(known)
    found = [name for name, (korean, english) in _INSTRUMENTS.items()
             if re.search(korean, text) and (re.search(english, known, re.I) or orchestral and name in _IN_ORCHESTRA)]
    return [name for name in found if not (name == '바이올린' and '독주 바이올린' in found)]


def _place(text):
    """Where in the composition a text points: piece, movement, section, part. '' when it points nowhere."""
    piece = re.search(r'[〈<《][^〉>》]+[〉>》]', text)
    rest = text.replace(piece[0], ' ') if piece else text
    quoted = re.search(r"‘[^’]+’|'[^']+'", rest)
    work = re.search(r'(?:교향곡|협주곡|소나타|사중주|삼중주)\s*(?:제\s*)?\d+\s*번', rest)
    movement = re.search(r'\d+\s*악장|(?:느린|마지막)\s*악장', rest)
    variation = re.search(r'변주\s*(\d+)|(\d+)\s*번째\s*변주|\bvariation\s*(\d+)', rest, re.I)
    aria = re.search(r'아리아|\baria\b', rest, re.I)
    part = next((name for pattern, name in _WHERE if re.search(pattern, rest)), '')
    return ' '.join(filter(None, (piece and piece[0], work and work[0], movement and movement[0], quoted and quoted[0],
                                  variation and f"변주 {next(filter(None, variation.groups()))}", not variation and aria and '아리아', part)))


def invitation(place, instruments=()):
    """Something to try while listening. It states nothing about the music."""
    if len(instruments) > 1:
        return f"{place}에서 {', '.join(instruments)} 소리를 찾아보고, 서로 어떻게 이어지는지 들어보세요."
    if instruments:
        return f'{place}에서 {instruments[0]} 소리를 찾아 들어보세요.'
    return f'{place}에서 귀에 들어오는 소리 하나를 골라, 어떻게 이어지는지 따라가 보세요.'


def listening_spot(listen, album):
    """The plan's hint on where to listen, turned into an invitation. The AI's account of what happens there is left out,
    and the hint is dropped when it names a performer or another work, or points at no particular place."""
    text = unrated(_supported(listen))
    if not text or performers_in(text):
        return ''
    text = _same_composer(text, album)
    place = _place(text)
    if not place or _other_work(text, album.get('matchedTrack') or album['title']):
        return ''
    return invitation(place, _instruments(text, album))


def _is_cue(sentence):
    return bool(_ACTION.search(sentence) or _place(sentence))


_ADDED = re.compile(r'더해진|더한|포함된|포함한|합류한|가세한|편성')


def _known_line_up(reason, album):
    """Drop sentences that say who plays, such as '첼로가 더해진 재즈', unless the catalogue shows that instrument."""
    def unknown(sentence):
        named = {name for name, (korean, _) in _INSTRUMENTS.items() if re.search(korean, sentence)} - {'바이올린'}
        return _ADDED.search(sentence) and named - set(_instruments(sentence, album))
    kept = [s for s in re.split(r'(?<=[.!?。])\s+', reason) if not unknown(s)]
    return ' '.join(kept)


def shared_spot(cues, albums):
    """One place for every album in a comparison: the first usable cue, or else where the work begins."""
    for cue in cues:
        for album in albums:
            spot = listening_spot(cue, album)
            if spot:
                return spot
    numbered = any(re.search(r':\s*[IVX]+\s*[.:]', album.get('matchedTrack') or '') for album in albums)
    return invitation('1악장 도입부' if numbered else '곡의 도입부')


def explain(album, reason, audio, orchestral, listen=None):
    """Return the card fields for one selected album without changing its identity.

    reason says why the album fits, listen where to listen. Sentences about a place in the music never count as a reason."""
    track = album.get('matchedTrack') or ''
    sentences = re.split(r'(?<=[.!?。])\s+', (reason or '').strip())
    if listen is None:
        listen = ' '.join(s for s in sentences if _is_cue(s))
    spot = listening_spot(listen, album)
    text = unrated(_supported(' '.join(s for s in sentences if not _is_cue(s))))
    text = _known_line_up(_voices(_same_performers(_same_composer(text, album), album), album), album) if text else text
    if text and _other_work(text, track or album['title']):
        music.discovery_event('listening cue names another work', id=album['id'])
        text = ''
    card = dict(album, reason=text, listen=spot)
    evidence = album.get('recordingEvidence') or (music.recording_evidence(album) if audio else None)
    covers = music.evidence_covers_track(album, evidence) if evidence else None
    if audio:
        card['soundRequested'] = True
        if track and not spot and not card.get('listeningPoint'):
            card['listeningPoint'] = GENERAL + music.track_experiment(track, orchestral)
        if evidence:
            card['recordingEvidence'] = evidence

    elif track and not spot:
        card['listeningPoint'] = GENERAL + music.track_experiment(track, orchestral)

    facts = [dict(kind='release', value=album['title'], source=album.get('provider', ''))]
    if track:
        facts.append(dict(kind='track', value=track, source=album.get('provider', '')))
    if album.get('recordedYear'):
        facts.append(dict(kind='session', value=album['recordedYear'], source=album['recordedBasis']))
    unverified = [] if album.get('recordedYear') else ['session']
    if evidence and covers is not False:
        facts.append(dict(kind='review', value=evidence.get('work', ''),
                          source=', '.join(s['title'] for s in evidence.get('sources', []))))
    elif audio and not album.get('sourceNote'):
        unverified.append('sound')
    card['explanation'] = dict(
        facts=facts,
        suggestion=dict(text=spot or text, origin='ai', movement=_movement(spot, album)) if spot or text else
        dict(text=card.get('listeningPoint', ''), origin='rule' if track else 'reference', movement=''),
        review_covers_track=covers, unverified=unverified + ['playback'])
    return card
