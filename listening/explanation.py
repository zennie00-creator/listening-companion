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


def _movement(reason, track):
    """'confirmed' if the cue's movement is the verified track, else 'unconfirmed'."""
    named = {int(n) for n in re.findall(r'(\d+)\s*악장', reason)}
    if not named:
        return ''
    numeral = re.search(r':\s*([ivIV]{1,3})\s*[.:]', track)
    return 'confirmed' if numeral and _ROMAN.get(numeral[1].lower()) in named else 'unconfirmed'


_SPOT = re.compile(r'\d\s*악장|[〈<《]|피날레|도입|서주|첫머리|클라이맥스|종결|코다|주제|전개부|재현부|프레이즈|독주|솔로|악구|구절|\btheme\b')


def listening_spot(listen, album):
    """The plan's hint on where to listen in the composition. It may stand beside any performance of that composition,
    so it is dropped when it names a performer, judges a sound, or points at no particular place."""
    text = unrated(_supported(listen))
    if not text or performers_in(text) or not _SPOT.search(text):
        return ''
    text = _voices(_same_composer(text, album), album)
    return '' if _other_work(text, album.get('matchedTrack') or album['title']) else text


def explain(album, reason, audio, orchestral, listen=None):
    """Return the card fields for one selected album without changing its identity.

    reason says why the album fits, listen where to listen. A plan without 'listen' mixed both in its reason."""
    track = album.get('matchedTrack') or ''
    spot = listening_spot(listen, album) if listen else ''
    text = music.listening_cue(reason) if audio and listen is None else unrated(_supported(reason))
    text = _voices(_same_performers(_same_composer(text, album), album), album) if text else text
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

    elif track and not spot and (not text or listen is not None):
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
        suggestion=dict(text=spot or text, origin='ai', movement=_movement(spot or text, track)) if spot or text else
        dict(text=card.get('listeningPoint', ''), origin='rule' if track else 'reference', movement=''),
        review_covers_track=covers, unverified=unverified + ['playback'])
    return card
