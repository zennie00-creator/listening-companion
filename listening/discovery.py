"""Catalogue verification, selection and explanation without Streamlit state.

    leads (plan) -> verify_lead -> choose -> explain -> cards + diagnostics

verify_lead is the only step that asks a catalogue. choose is a pure function over
the verified pool, so the same pool always gives the same cards."""
import re
from collections import Counter
from . import music
from .candidates import Candidate, local_group
from .ensemble import PIANO_GROUPS, ensemble_requested, ensemble_verdict
from .experience import album_identity
from .explanation import explain, shared_spot
from .identity import catalogue_words, composer_key, edition_keys, performer_key, reference_work_keys, shared_edition, soloists, work_keys
from .links import MusicError
from .query import catalogue_english, composers_in
from .requested import (about_the_music, asks_period, claims_session, named_work, only_names_work, recorded_span, requested_count, requested_years, supported_reason, undated_lead, without_interpretation, work_version,
                        year_fits)
from .store import now
from .verify import another_composer, asked_performers, asked_work, asked_works, check_work, composers_named, credited, excluded_names, names_nothing, title_of

# Shown under headings of their own, never counted as recommendations.
APART = ('session', 'condition', 'alternative', 'conductor', 'version', 'unsure', 'reference')
_EDITION = re.compile(r'(?:\s+[(\[]?(?:(?:19|20)\d\d|remaster(?:ed)?)[)\]]?)+\s*$', re.I)
_NUMBERED = re.compile(r'\b(?:symphony|(?:piano |violin |cello )?concerto|(?:piano |violin |cello )?sonata|string quartet)\s+no[.]?\s*\d+\b', re.I)
TARGET = 3  # The least a catalogue failure may leave, and the size of a precise comparison.
NORMAL = 6  # The usual aim of an open request or a named work: 6 to 9 verified albums.
EACH = 3  # Cards in one direction, and doubtful candidates in one separate section.
MAX_CALLS = music.REQUEST_CALLS - 2  # No new lead after this many. The last two are for release credits and movement lengths.
REJECTIONS = {'excluded': 'excluded release', 'excluded version': 'same performance as an excluded release',
              'same edition': 'duplicate edition', 'session unknown': 'same credits, recording session unverified',
              'same principal': 'repeated principal', 'same work': 'same verified work'}


def exclusions(request, notes, reactions, seen, prior_keys, note_to_album):
    """Release ids and edition keys that must not appear again."""
    ids, keys = set(seen), set(prior_keys)
    if not request['include_heard']:
        for item in notes + [r for r in reactions if r.get('action') in ('skip', 'heard', 'known')]:
            if item.get('albumId'):
                ids.add(album_identity(item['albumId']))
                keys.update(edition_keys(note_to_album(item) or {}))
    return ids, keys


def catalogue_lead(search):
    """The same lead in catalogue spelling. Korean without a known form is kept."""
    lead = dict(search)
    for field in ('term', 'albumTitle', 'composer'):
        if lead.get(field):
            lead[field] = catalogue_english(lead[field]) or lead[field]
    # Plans add a year to separate sessions. No catalogue credit contains it.
    lead['artist'] = _EDITION.sub('', lead['artist']) or lead['artist']
    if lead.get('workAliases'):
        lead['workAliases'] = list(dict.fromkeys(catalogue_english(a) or a for a in lead['workAliases']))
    elif 'editorialReference' not in lead and 'recording' not in lead:
        _numbered_work(lead)
        if not lead.get('workAliases'):
            _titled_work(lead)
    return lead


def _numbered_work(lead):
    """'Symphony No. 4' names a different work for each composer. Find the composer in
    the lead. If nothing names one, the album can still be shown, but not the reason:
    it may describe another composer's work."""
    title = _EDITION.sub('', lead.get('albumTitle') or lead['term'])
    match = _NUMBERED.search(title)
    if not match:
        return
    stated = composers_in(title) or composers_in(lead['term']) or ({composer_key(lead['composer'])} if lead.get('composer') else set())
    known = {*catalogue_words(lead['artist']), *stated, 'in', 'major', 'minor', 'flat', 'sharp', 'op', 'the'}
    rest = [w for w in catalogue_words(title.replace(match[0], ' ')) if w not in known and len(w) > 1 and not w.isdigit()]
    # A nickname in the title identifies the work without its composer.
    named = stated or (set() if rest else composers_in(lead.get('reason')))
    if len(named) == 1:
        composer = lead.get('composer') or next(iter(named)).title()
        lead.update(composer=composer, workAliases=[match[0]], term=f'{composer} {match[0]}')
    elif not named and not rest:
        lead.update(vague=True, reason='')


# Composers whose name in front of a title marks a work: 'Elgar Enigma Variations', 'Richard Strauss: Ein Heldenleben'.
_WRITERS = (r'Adams|Alfvén|Bach|Barber|Bartók|Bax|Beethoven|Berlioz|Bernstein|Bizet|Borodin|Brahms|Britten|Bruch|Bruckner|Chausson|Copland|Debussy|Delius|'
            r'Dukas|Dutilleux|Dvořák|Elgar|Falla|Fauré|Florence Price|Franck|Gershwin|Glazunov|Glière|Grieg|Handel|Haydn|Hindemith|Holst|Honegger|Ives|Janáček|'
            r'Kodály|Korngold|Liszt|Lutosławski|Lyadov|Mahler|Martin[uů]|Mendelssohn|Messiaen|Mozart|M[uo]ssorgsky|Mussorgsky|Myaskovsky|Nielsen|Orff|Poulenc|Prokofiev|Rachmanino(?:ff|v)|'
            r'Ravel|Respighi|Rimsky-Korsakov|Roussel|Saint-Saëns|Satie|Schmitt|Schoenberg|Schubert|Schumann|Scriabin|Shostakovich|Sibelius|Smetana|'
            r'Strauss|Stravinsky|Suk|Szymanowski|Takemitsu|Tchaikovsky|Vaughan Williams|Vivaldi|Wagner|Walton|Webern|Weill|Weinberg')


def _titled_work(lead):
    """Read the composer and the work out of the lead, so the work can be checked on a track and
    looked up without its performer. A composer credited as the performer names no performer."""
    title = _EDITION.sub('', lead.get('albumTitle') or lead['term'])
    composer = lead.get('composer') or ''
    named = re.match(rf"(?:[^\W\d_][\w.'’-]*\s+){{0,2}}?({_WRITERS})(?:\s*[:,–-]\s*|\s+)(.+)$", title, re.I)
    credit = re.search(rf'(?:^|\s)({_WRITERS})$', lead['artist'], re.I)
    if named:
        composer, title = composer or named[1], named[2]
    elif credit and not composer:
        composer = lead['artist']
    # A collection or a disc of several works is an album, not one work.
    if not composer or re.search(r'\b(?:symphonies|concert(?:os|i)|serenades|sonatas|quartets|suites|dances|songs|works|nos\.?)\b|[&/;]', title, re.I) and not re.search(r'symphonic dances', title, re.I):
        return
    alias = re.sub(r'\s*["“„(].*', '', re.split(r',|\s+in\s+[A-G]\b|\s+op\b', title, maxsplit=1, flags=re.I)[0]).strip()
    if re.search(r'[^\W\d_]{3}', alias):
        lead.update(composer=composer, workAliases=[alias], term=f'{composer} {alias}')


def _proposals(plan):
    """What the AI itself proposed. Later rounds send this back instead of any catalogue data."""
    return [dict(term=s['term'], artist=s['artist']) for s in plan['searches'] if s['artist']]


def lead_identity(search):
    composer, aliases = music.classical_work(search)
    artist = music.catalogue_credit(search)
    return dict(artist=artist, artist_key=music.normalize(artist or search['artist']), composer=composer, aliases=aliases,
                works=work_keys(composer, aliases or [search.get('albumTitle') or search['term']]))


def _spent(reserve=0):
    return music.catalogue_calls() >= MAX_CALLS - reserve


def no_conductor(album, direction, comparing):
    """An orchestral album that credits no person, when the request compares performances or speaks of conductors.
    The credit may be 'Various Artists', an orchestra alone, or a concerto's soloist with an orchestra."""
    asks = '지휘' in direction
    if not (asks or comparing):
        return False
    credit = album.get('matchedArtists') or album['artists']
    text = f"{album.get('title')} {album.get('matchedTrack') or ''} {credit}"
    composers = tuple(music.normalize(name) for name in composers_named(credit))
    people = {name for name in soloists(credit) if music.normalize(name) != music.normalize('Various Artists') and not (composers and music.normalize(name).endswith(composers))}
    if music.normalize('Various Artists') in music.normalize(credit) and not people:
        return True
    if not re.search(r'orche?st|philharm|symphon|sinfon|staatskapelle|concerto', text, re.I):
        return False
    return len(people) < (2 if asks and re.search('concerto', text, re.I) else 1)


def _one_title(plan):
    """(composer, aliases) when several performers are proposed for one work known by a title, not a number."""
    leads = [lead_identity(catalogue_lead(s)) for s in plan['searches']]
    if plan.get('scope') != 'work_comparison' or len({music.normalize(s['artist']) for s in plan['searches']}) < 2 or not leads[0]['composer']:
        return None
    first, aliases = leads[0], leads[0]['aliases']
    titles = [alias for alias in aliases if not re.search(r'\d', alias)]
    same = all(composer_key(lead['composer']) == composer_key(first['composer']) and lead['works'] & first['works'] for lead in leads)
    if not same or not titles or any(re.search(r'\bno\W*\d', alias, re.I) for alias in aliases):
        return None
    return first['composer'], titles + [alias for alias in aliases if alias not in titles]


def _composers(album):
    """Whose music the matched track is, or else the whole album."""
    return composers_named(album.get('matchedTrack')) or composers_named(str(album.get('verifiedComposer') or '')) or composers_named(album.get('title'))


def verify_lead(search, lead, broad, audio, guide):
    """Ask the catalogues about one lead. Return only releases whose text matches it."""
    def live_catalogue(query, provider):
        if provider != 'Apple Music' and search.get('groupKnown'):
            return []  # The group itself is looked up next, which finds more than a second catalogue.
        return music.apple_albums(query) if provider == 'Apple Music' else music.brainz_albums(query)

    artist = lead['artist'] or search['artist']
    origin = 'live'
    if 'editorialReference' in search and not broad:
        found, origin = [search['editorialReference']], 'reference'
    elif search.get('named'):
        found = music.catalogue_recordings(*search['named'])
    elif 'titled' in search:
        found = music.titled_recordings(*search['titled'])
    elif 'group' in search:
        found = group_albums(search['group'], artist)
    elif 'recording' in search:
        found, origin = [search['recording']], 'reference'
        try:
            # The app's own list says which release this is. Only the live catalogue says that it is still there.
            current = music.collection_metadata({search['recording']['id']: search['recording']})
            found, origin = current or found, 'live' if current else 'reference'
        except MusicError:
            music.discovery_event('stored recording not confirmed live', id=album_identity(search['recording']['id']))
    elif lead['aliases'] and broad:
        # Release credits for all chosen cards are fetched together afterwards.
        found = list((music.open_work_tracks if lead['composer'] else music.work_tracks)(
            search['term'], '' if composer_key(artist) == composer_key(lead['composer']) and not music.is_performer(artist) else artist,
            lead['aliases'], lead['composer']).values())
    elif lead['aliases']:
        found = sorted(music.work_recordings(search['term'], artist, lead['aliases'], lead['composer'], *filter(None, [search.get('year')])),
                       key=lambda a: a['id'] not in guide)
    else:
        found = music.discover_album(search.get('albumTitle') or search['term'], artist, live_catalogue, lead['composer'])
    verified = []
    for album in found:
        if (audio and not album.get('matchedTrack') and album.get('country') == 'US'
                and album.get('provider') == 'Apple Music' and origin == 'live'):
            album = dict(album, **music.release_track(album, artist, (search.get('albumTitle'), search['term'])))
        year, basis = music.session_year(album)
        verified.append(dict(album, catalogueOrigin='reference' if album.get('referenceOnly') else origin,
                             recordedYear=year, recordedBasis=basis))
    return verified


def group_name(artist, ensemble):
    """'Bill Evans' led a trio, so a plan that names only him still points to one."""
    if re.search(ensemble[1], artist, re.I):
        return artist
    leader = next((name for name in PIANO_GROUPS if music.normalize(name) == music.normalize(artist)), None)
    return f'{leader} Trio' if leader and ensemble[0] == 3 else ''


def group_albums(ensemble, artist):
    """Real albums by a group that the plan named with a title no catalogue has."""
    leader = re.sub(rf"(?:\bthe\b|{ensemble[1]})", ' ', artist, flags=re.I).strip()
    if not leader:
        return []
    return [dict(album, lookedUp=True) for album in music.apple_albums(artist)
            if music.contains_name(album.get('artists') or '', leader) and ensemble_verdict(album, ensemble) == 'match'
            and not re.search(r'\b(?:best|essential|anthology|greatest|collection|complete|hits|classics|playlist|tribute|single|ep)\b', album['title'], re.I)][:1]


def _verdict(entry, pool, accepted, broad, excluded_ids, excluded_keys, performances=False):
    """'' if this verified candidate may join the accepted cards, else the reason."""
    album, lead = entry['album'], entry['lead']
    ident = album_identity(album['id'])
    if ident in excluded_ids:
        return 'excluded'
    credit, year = performer_key(album.get('matchedArtists') or album['artists']), album.get('recordedYear')
    # If the catalogue also lists an excluded pressing, keep that performance out
    # of the comparison even under another release ID.
    for other in pool:
        other_album = other['album']
        if (other['lead'] is lead and other_album.get('matchedTrack') and album_identity(other_album['id']) in excluded_ids
                and performer_key(other_album.get('matchedArtists') or other_album['artists']) == credit
                and not (year and other_album.get('recordedYear') and year != other_album['recordedYear'])):
            return 'excluded version'
    keys = edition_keys(album)
    if shared_edition(keys, excluded_keys):
        return 'excluded version'
    relation = shared_edition(keys, set().union(*(edition_keys(a['album']) for a in accepted)))
    if relation or any(album_identity(a['album']['id']) == ident for a in accepted):
        return 'session unknown' if relation == 'unknown' else 'same edition'
    if any(music.same_coupling(album, other['album']) for other in accepted):
        return 'same edition'
    if performances and any(music.same_performers(album, other['album']) for other in accepted):
        return 'same principal'
    if broad:
        names = soloists(album.get('matchedArtists') or album['artists'])
        for other in accepted:
            other_credit = other['album'].get('matchedArtists') or other['album']['artists']
            if (credit and credit == performer_key(other_credit)) or names & soloists(other_credit):
                return 'same principal'
        works = _works(entry)
        if any(works & _works(other) for other in accepted):
            return 'same work'
    return ''


def _works(entry):
    track = entry['album'].get('matchedTrack')
    return entry['lead']['works'] | (work_keys(entry['lead']['composer'], [track]) if track else set())


def choose(pool, broad, excluded_ids=(), excluded_keys=(), limit=TARGET, fill=False, performances=False):
    """Pick cards from verified candidates, in order, at most one for each lead.

    Pure and prefix-stable: adding candidates never changes earlier choices.
    With fill, leads that found several releases then supply the remaining places."""
    accepted, rejected, spare = [], [], []
    for entry in pool:
        if len(accepted) >= limit:
            break
        if any(entry['lead'] is other['lead'] for other in accepted):
            spare.append(entry)
            continue
        reason = _verdict(entry, pool, accepted, broad, excluded_ids, excluded_keys, performances)
        if reason:
            rejected.append((entry, reason))
        else:
            accepted.append(entry)
    for entry in spare if fill else ():
        reason = _verdict(entry, pool, accepted, broad, excluded_ids, excluded_keys, performances)
        if reason:
            rejected.append((entry, reason))
        elif len(accepted) < limit:
            accepted.append(entry)
    return accepted, rejected


def complete_credits(entries):
    """Fetch release credits for the chosen cards in one call. Return entries, complete."""
    waiting = {e['album']['id']: e['album'] for e in entries if e['album'].get('verifiedWork') and e['album']['catalogueOrigin'] == 'live'}
    if not waiting:
        return entries, True
    try:
        found = {album['id']: album for album in music.patiently(music.collection_metadata, waiting)}
    except MusicError:
        # The track match stands. Only the credit of the whole release is unknown.
        return [dict(e, album=dict(e['album'], releaseCreditUnconfirmed=e['album']['id'] in waiting)) for e in entries], False
    return [dict(e, album=found.get(e['album']['id'], e['album'])) for e in entries
            if e['album']['id'] not in waiting or e['album']['id'] in found], True


def by_direction(searches):
    """Alternate directions, so a time or call limit cannot remove a whole group."""
    rank, counts = {}, Counter()
    for index, search in enumerate(searches):
        rank[index] = counts[search.get('direction')]
        counts[search.get('direction')] += 1
    return [searches[i] for i in sorted(rank, key=lambda i: (rank[i], i))]


def possible_sessions(accepted, rejected):
    """Releases by performers already shown, whose session the catalogue does not settle.
    Nothing here says that they differ, a release year least of all, so they are kept
    apart from the confirmed recordings and never counted with them."""
    extra = {}
    for entry, reason in rejected:
        if reason == 'session unknown':
            extra.setdefault(entry['album']['id'], entry)
    shown = {entry['album']['id'] for entry in accepted}
    return [entry for ident, entry in extra.items() if ident not in shown][:EACH]


def _finish(card, origin):
    """Attach the provider contract to a card from any route."""
    card = dict(card, catalogueOrigin=origin)
    return dict(card, metadata=Candidate.catalogue(card, now() if origin == 'live' else '').fields())


def album_counts(result):
    """What is on screen, each kind counted by itself. Only the first number is recommendations."""
    kinds = Counter(a.get('direction') if a.get('direction') in APART else 'live' for a in result['albums'])
    return ' · '.join([f"실시간으로 확인한 적합 음반 {kinds['live']}장"] + [f'{label} {kinds[kind]}장' for kind, label in (
        ('reference', '참고 음반'), ('condition', '요청한 녹음 시기 미확인'), ('unsure', '작품·편성 미확인'), ('session', '녹음 세션 미확인'),
        ('alternative', '요청과 다른 연주자'), ('conductor', '지휘자 미확인'), ('version', '작품의 다른 판본')) if kinds[kind]])


def select_recordings(plan, request, notes, reactions, previous, more, seen, round_index, history,
                      api_key, model, note_to_album, local=None):
    errors, pool, rejected = [], [], []
    if not any('named' in s for s in plan['searches']):
        plan = dict(plan, summary='')  # The AI's own line may praise a sound nobody has checked. The app writes this line.
    prior_keys = set(previous.get('seenEditions', [])) if more else set()
    shown_before = previous.get('shown', []) if more else []
    excluded_ids, excluded_keys = exclusions(request, notes, reactions, seen, prior_keys, note_to_album)
    guide = {a['id']: a for a in music.recording_options(request['direction'], excluded_ids)
             if not shared_edition(edition_keys(a), excluded_keys)}
    broad = not guide and music.broad_discovery(request['direction'], plan)
    audio = music.sound_requested(request['direction'], request['goals'])
    orchestral = any(music.normalize(word) in music.normalize(request['direction'] + ' ' + request['genre'])
                     for word in ('관현악', '대편성', 'orchestra'))
    asked, several = asked_work(request['direction']), asked_works(request['direction'])
    work = title_of(asked) if asked else None if guide else named_work(request['direction'])
    # Only a request for a work can be checked against a performer; elsewhere a name may just set the mood.
    wanted = asked_performers(request['direction']) - {asked[0].lower() if asked else ''} if work else set()
    performers = [music.normalize(s['artist']) for s in plan['searches'] if s['artist']]
    # The request names a work but no particular recording of it: any performance may be shown.
    open_work = bool(work and not broad and not wanted and not requested_years(request['direction']) and not claims_session(request['direction'])
                     # The planner sometimes labels a request that names only the work as an album or performer search.
                     and (only_names_work(request['direction']) or plan.get('scope') not in ('exact_album', 'artist_focus')
                          and not (len(performers) > 1 and len(set(performers)) == 1)))
    # Someone the request names as performer. In an open request a name such as '라흐마니노프' is more likely the composer.
    named = wanted or {name for name in asked_performers(request['direction']) if not composers_named(name)}
    if not named and not only_names_work(request['direction']):
        # The app's own list is short. For anyone else, take the planner's reading of the request.
        alone = {s['artist'] for s in plan['searches']} if plan.get('scope') in ('artist_focus', 'exact_album') else ()
        reading = plan.get('requestedPerformer') or (alone.pop() if len(alone) == 1 else '')
        if not composers_named(reading):
            named = set(music.catalogue_words(catalogue_english(reading) or reading)[-1:])
    period = bool(requested_years(request['direction'])) or asks_period(request['direction'])
    titled = None if work or several or broad or named or requested_years(request['direction']) or claims_session(request['direction']) else _one_title(plan)
    open_work = open_work or bool(titled)
    comparing = bool(open_work or work and not broad and plan.get('scope') == 'work_comparison')
    count = requested_count(request['direction'])
    limit = min(count or music.WIDE, music.WIDE) if count or broad or open_work else TARGET
    normal = min(NORMAL, limit)
    accepted, aside, shortage = [], [], ['plan time'] if plan.get('partial') else []
    ensemble = ensemble_requested(request['direction'])
    wanted_years = requested_years(request['direction'])
    dated_request = bool(wanted_years) or claims_session(request['direction'])
    searched, refused = set(), []
    barred = excluded_names(request['direction'])

    def sift(found, original, lead, search):
        """Compare each album with the request itself. Doubtful ones wait in 'aside'; wrong ones are dropped."""
        kept = []
        for album in found:
            each = {'other' if names_nothing(album, one) else check_work(album, one) for one in several}
            holds = (next(verdict for verdict in ('match', 'unknown', 'other') if verdict in each) if each
                     else check_work(album, asked) if asked else 'other' if another_composer(album, request['direction']) else 'match')
            if asked and holds == 'unknown' and names_nothing(album, asked):
                holds = 'other'
            group = ensemble_verdict(album, ensemble, original.get('reason')) if ensemble else 'match'
            text = f"{album.get('title')} {album.get('matchedTrack') or ''}"
            # A mixed album whose title names neither the composer nor the piece holds one movement of it.
            mixed = music.normalize(album.get('artists') or '') == music.normalize('Various Artists') and lead['composer'] and not music.names_composer(album.get('title') or '', lead['composer'])
            fault = ('sampler' if mixed else 'excluded by the request' if credited(album, barred[1]) or _composers(album) and _composers(album) <= barred[0] else 'altered or reduced version' if orchestral and (music.REDUCED.search(text) or music.two_players(album)) else 'another work' if holds == 'other' else 'another performer' if wanted and not credited(album, wanted)
                     else 'other ensemble' if group == 'mismatch' else '')
            if fault:
                shortage.append(fault)
                music.discovery_event(fault, id=album_identity(album['id']))
            elif 'unknown' in (holds, group):
                flags = {'workUnconfirmed': holds == 'unknown', 'ensembleUnconfirmed': group == 'unknown'}
                music.discovery_event('request not confirmed', id=album_identity(album['id']), work=holds, ensemble=group)
                aside.append(dict(album=dict(album, **{k: v for k, v in flags.items() if v}), lead=lead, search=search))
            else:
                kept.append(album)
        return kept

    def prepared(original):
        search = catalogue_lead(original)
        if broad and ensemble and re.search(ensemble[1], search['artist'], re.I):
            search['groupKnown'] = True
        return search, lead_identity(search)

    def needless(search, lead):
        """Why selection would reject whatever this lead finds, as (event, fields), or None."""
        if broad and search.get('direction') and sum(e['search'].get('direction') == search['direction'] for e in accepted) >= EACH:
            return 'direction is full', dict(direction=search['direction'])
        if broad and any(lead['works'] & _works(entry) for entry in accepted):
            return 'repeated composition', dict(term=search['term'])
        if broad and lead['artist_key'] in {entry['lead']['artist_key'] for entry in accepted}:
            return 'repeated principal', dict(artist=search['artist'])
        return None

    def resolve(searches, again=False):
        nonlocal accepted, rejected
        ordered = music.varied_searches(by_direction(searches) if broad else searches, broad)
        ordered = sorted(ordered, key=lambda lead: 'editorialReference' in lead or 'recording' in lead)
        for original in ordered:
            if len(accepted) >= limit:
                break
            # One question about the whole work finds more than a performer at a time. Keep room for it.
            if _spent(4 if open_work and 'named' not in original else 0):
                shortage.append('call limit')
                music.discovery_event('catalogue call limit', calls=music.catalogue_calls())
                break
            if music.remaining_discovery_time() < 1:
                shortage.append('time budget')
                errors.append('추천 검색 시간 한도에 도달했습니다. 확인된 후보만 표시합니다.')
                break
            search, lead = prepared(original)
            if search != original:
                music.discovery_event('catalogue spelling', original=original['term'], term=search['term'])
            if search.get('vague'):
                music.discovery_event('composer missing, reason dropped', term=search['term'], artist=search['artist'])
            if music.rejects_itself(search.get('reason')):
                shortage.append('lead rejects itself')
                music.discovery_event('lead rejects itself', term=search['term'], artist=search['artist'])
                continue
            if ensemble and ensemble_verdict({}, ensemble, search.get('reason')) == 'mismatch':
                shortage.append('other ensemble')
                music.discovery_event('other ensemble', term=search['term'], artist=search['artist'])
                continue
            question = (music.normalize(search.get('albumTitle') or search['term']), lead['artist_key'], search.get('year'))
            if question in searched and 'recording' not in search and 'editorialReference' not in search:
                music.discovery_event('repeated lead', term=search['term'], artist=search['artist'])
                continue
            skip = needless(search, lead)
            if skip:
                music.discovery_event(skip[0], **skip[1])
                continue
            music.discovery_event('lead', term=search['term'], artist=search['artist'],
                                  title=search.get('albumTitle'), aliases=search.get('workAliases', []))
            if not lead['artist']:
                # One lookup with the original Korean credit; it can only match a
                # release that is itself credited in Korean.
                music.discovery_event('unresolved catalogue credit', artist=search['artist'])
            if broad and 'editorialReference' in search and not lead['aliases']:
                # Dated references are applied only after live leads have run.
                music.discovery_event('editorial lead deferred')
                continue
            try:
                found = verify_lead(search, lead, broad, audio, guide)
            except music.AppleLimit as error:
                shortage.append('apple minute limit')
                errors.append(str(error))
                break
            except MusicError as error:
                if again or not isinstance(error, music.CatalogueRefused):
                    shortage.append('provider error')
                    errors.append(str(error))
                else:
                    refused.append(original)
                continue
            searched.add(question)
            other = [album for album in found if wanted_years and album.get('recordedYear') and album['recordedYear'] not in wanted_years]
            for album in other:
                music.discovery_event('other recording year', id=album_identity(album['id']), year=album['recordedYear'])
            found = [album for album in found if album not in other]
            found = sift(found, original, lead, search)
            if open_work and shown_before:
                # Another release of a performance already on screen is not another candidate.
                repeats = [album for album in found if any(music.same_performers(album, a) for a in shown_before)]
                for album in repeats:
                    music.discovery_event('performance already shown', id=album_identity(album['id']))
                found = [album for album in found if album not in repeats]
            if wanted_years:
                # A title such as 'Recordings from 1961-62' is the closest evidence a release may offer.
                spans = {album['id']: recorded_span(album) for album in found}
                found.sort(key=lambda album: not (spans[album['id']] and any(
                    spans[album['id']][0] <= int(year) <= spans[album['id']][1] for year in wanted_years)))
            # An album that names its conductor goes before one that does not.
            found.sort(key=lambda album: no_conductor(album, request['direction'], comparing))
            if not found and not any(entry['lead'] is lead for entry in aside):
                shortage.append('no catalogue match' if lead['artist'] else 'unresolved credit')
            before = len(accepted)
            if 'named' in search:
                # Each performance of the work stands for itself, not for one lead. A soloist or conductor appears once.
                names, fresh = set().union(*(soloists(e['album'].get('matchedArtists') or e['album']['artists']) for e in accepted)), []
                for album in found:
                    credit = soloists(album.get('matchedArtists') or album['artists'])
                    if not credit & names:
                        names |= credit
                        fresh.append(dict(album, lookedUp=True))
                found = fresh
            pool.extend(dict(album=dict(album, sessionAsked=True) if dated_request or album.get('sessionClaimed')
                             or undated_lead(original, album.get('title')) else album,
                             lead=dict(lead) if 'named' in search else lead, search=search) for album in found)
            accepted, rejected = choose(pool, broad, excluded_ids, excluded_keys, limit, performances=open_work)
            for entry, reason in rejected:
                if entry['lead'] is lead:
                    music.discovery_event('rejected', reason=REJECTIONS[reason], id=album_identity(entry['album']['id']))
            for entry in accepted[before:]:
                music.discovery_event('accepted', origin=entry['album']['catalogueOrigin'],
                                      id=album_identity(entry['album']['id']))

    def resolve_twice(searches):
        """Apple refuses some requests at random. Ask those once more, after the others."""
        resolve(searches)
        waiting = refused[:]
        refused.clear()
        if waiting and len(accepted) < limit:
            music.discovery_event('asking refused leads again', count=len(waiting))
            resolve(waiting, again=True)

    leads = plan['searches'][:]
    proposed = previous.get('proposed', []) + _proposals(plan) if more else _proposals(plan)
    resolve_twice(plan['searches'])
    if wanted_years and not accepted and not broad:
        # The first answer may hold only another year's album. Ask for the year itself.
        resolve_twice([dict({k: v for k, v in s.items() if k not in ('editorialReference', 'recording', *([] if s.get('workAliases') else ['albumTitle']))},
                            term=re.sub(r'\s*\([^)]*\)', '', s['term']) or s['term'], year=year)
                       for s in plan['searches'][:2] for year in sorted(wanted_years)[:1]])

    def resolve_groups(searches):
        """Plans often pair a real trio with an album title it never made. Look the group itself up."""
        if not (broad and ensemble) or len(accepted) >= normal:
            return
        names = dict.fromkeys(group_name(s['artist'], ensemble) for s in searches if group_name(s['artist'], ensemble))
        resolve_twice([dict(term=name, artist=name, reason='', basisIds=[], group=ensemble) for name in names])

    resolve_groups(plan['searches'])
    wants_more = ((broad and len(accepted) < normal)
                  or (len(accepted) < 2 and not any(s.get('workAliases') for s in plan['searches'])))
    # For a named work the catalogue lists more performances without another answer from the AI.
    if (wants_more and not guide and not open_work and not any('named' in s for s in plan['searches'])
            # The AI is asked again only when its answer can still be looked up.
            and not _spent() and music.lookups_ready(4) and music.remaining_discovery_time() >= 11):
        tried = ', '.join(s['artist'] + ' / ' + s['term'] for s in plan['searches'])
        direction = request['direction'] + '\n같은 조건에서 앞서 검색한 다음 음반 이외의 후보를 골라주세요: ' + tried
        if broad:
            direction += '\n앞서 시도한 작품을 제외하고 서로 다른 작품을 하나씩 제시하세요. 같은 작품의 모음곡과 전곡은 한 작품으로 셉니다. 지휘자·악단도 바꿔 주세요.'
            direction += f'\n이번에는 searches를 {normal - len(accepted) + 3}개만 제시하세요.'
        direction += music.ALREADY_SEARCHED.get(model, '')
        try:
            music.discovery_event('supplemental plan requested')
            alternatives = music.plan_searches(api_key, model, direction, request['genre'], request['goals'], history,
                                                round_index=round_index + 1, exclude=seen, proposed=proposed)
            proposed += _proposals(alternatives)
            leads += alternatives['searches']
            resolve_twice(alternatives['searches'])
            resolve_groups(alternatives['searches'])
        except MusicError as error:
            errors.append(str(error))
    elif wants_more and not guide and not open_work and not any('named' in s for s in plan['searches']):
        shortage.append('supplemental plan skipped')
        music.discovery_event('supplemental plan skipped', reason='no time or lookups left')
    if (work or titled) and not wanted_years and (not accepted or open_work and len(accepted) < limit) and not any('named' in s for s in plan['searches']):
        # Too few of the proposed performers could be verified; the catalogue may list more recordings of the work.
        from_plan = len(accepted)
        music.discovery_event('named work looked up', work=' '.join(work or (titled[0], titled[1][0])))
        resolve_twice([dict(term=' '.join(work), artist='', reason='', basisIds=[], named=work) if work else
                       dict(term=f'{titled[0]} {titled[1][0]}', artist='', reason='', basisIds=[], named=None, titled=titled)])
        if accepted and not from_plan:
            broad, plan = False, dict(plan, scope='work_comparison', summary='AI가 제안한 음반을 확인하지 못해 같은 작품의 녹음을 카탈로그에서 직접 찾았습니다.'
                                      + ('' if open_work else ' 요청에 적은 연주자나 다른 조건과 맞는지는 확인하지 않았습니다.'))

    if not broad and plan.get('scope') != 'exact_album':
        before, accepted, rejected = len(accepted), *choose(pool, broad, excluded_ids, excluded_keys, limit if not open_work else max(len(accepted), TARGET), fill=True, performances=open_work)
        for entry in accepted[before:]:
            music.discovery_event('accepted', origin=entry['album']['catalogueOrigin'], id=album_identity(entry['album']['id']))
        for entry, reason in rejected:
            music.discovery_event('rejected', reason=REJECTIONS[reason], id=album_identity(entry['album']['id']))
    if broad:
        accepted, complete = complete_credits(accepted)
        # Release titles and credits can reveal a repeat that track credits hid.
        accepted, repeats = choose(accepted, broad, excluded_ids, excluded_keys, limit)
        rejected = rejected + repeats
        if not complete:
            shortage.append('release credits')
    albums, distinct = [], len(accepted)
    extra = [] if broad or open_work else possible_sessions(accepted, rejected)
    if extra:
        # Pressings of one recording have the same movement lengths. Only equal lengths say anything; others stay undecided.
        lengths, kept = music.track_lengths([e['album'] for e in accepted + extra]), []
        for entry in extra:
            if any(music.same_lengths(lengths.get(entry['album']['id'], ()), lengths.get(other['album']['id'], ())) for other in accepted + kept):
                music.discovery_event('same movement lengths', id=album_identity(entry['album']['id']))
            else:
                kept.append(entry)
        extra = kept
    # Doubtful albums pass the same checks against repeats, but never take a confirmed place.
    unsure = []
    for entry in aside:
        if len(unsure) < EACH and not _verdict(entry, aside, accepted + extra + unsure, broad, excluded_ids, excluded_keys, open_work):
            unsure.append(entry)
    if broad:
        unsure = complete_credits(unsure)[0]
    accepted = accepted + extra + unsure
    # A place to listen for belongs to one composition: leads about another work, or an album looked up by its group, get none of these.
    subject = work_keys(*((work[0], [work[1]]) if work else titled)) if work or titled else set()
    spots = list(dict.fromkeys(s['listen'] for s in leads if s.get('listen') and lead_identity(catalogue_lead(s))['works'] & subject))
    comparison = {}
    if comparing and distinct > 1:
        # Every album holds the same work, so they are heard at the same place. Nothing is said about how they differ.
        shown = [e['album'] for e in accepted[:distinct]]
        about = (explain(shown[0], about_the_music(s['reason'], s['artist']), False, orchestral, '')['reason'] for s in leads if s.get('reason'))
        comparison = dict(listen=shared_spot(spots, shown), work=next(filter(None, about), ''))
    for index, entry in enumerate(accepted):
        if distinct <= index < distinct + len(extra):
            entry = dict(entry, album=dict(entry['album'], sessionUnconfirmed=True))
        album = dict(entry['album'] | guide.get(entry['album']['id'], {}), basisIds=entry['search']['basisIds'])
        listen = entry['search'].get('listen')
        if spots and album.get('lookedUp') and 'group' not in entry['search']:
            listen = listen or spots[0]
        # What the AI says of a performance is no evidence of it. For a checked work, only words about the composition stay.
        about_work = bool(album.get('verifiedWork') or 'insteadOf' in album or comparing)
        reason = about_the_music(entry['search']['reason'], album.get('insteadOf') or '') if about_work else without_interpretation(entry['search']['reason'])
        card = explain(album, supported_reason(reason, album), audio, orchestral,
                       listen or (None if not any(s.get('listen') for s in leads) else ''))
        card['reasonAbout'] = 'work' if about_work else 'album'
        if comparison:
            card.update(listen=comparison['listen'], reason='')
            card.pop('listeningPoint', None)
        if index >= distinct:
            card['direction'] = 'session' if index < distinct + len(extra) else 'unsure'
        elif 'group' in entry['search']:
            card['direction'] = 'group'
        elif broad and entry['search'].get('direction'):
            card['direction'] = entry['search']['direction']
        elif album.get('lookedUp') or open_work:
            card['direction'] = 'other' if album.get('lookedUp') else 'pick'
        albums.append(_finish(card, entry['album']['catalogueOrigin']))
    if not albums and guide:
        for album in guide.values():
            year, basis = music.session_year(album)
            card = dict(album, provider='Apple Music', country='US', userProvided=False,
                        recordedYear=year, recordedBasis=basis)
            albums.append(_finish(card, 'reference'))
        plan = dict(plan, summary='요청에 언급된 작품을 수록한 참고 음반입니다. 발매본별 연주자와 감상 포인트를 비교해 보세요.')
    if distinct < TARGET and not guide and audio:
        # When the live catalogue fails, provide dated editorial references only
        # for a compatible broad orchestral request. No additional network/API
        # call or manufactured claim; preserve all heard/seen exclusions.
        live = len(albums)
        works = set().union(*(_works(entry) for entry in accepted))
        credits = {performer_key(a.get('matchedArtists') or a['artists']) for a in albums}
        taken = excluded_keys.union(*(edition_keys(a) for a in albums))
        refs = music.broad_editorial_fallback(request['direction'], request['genre'], request['goals'], plan)
        # Prefer a composition that is not on screen yet. The reference shelf is
        # small, so a repeated composition is still better labelled than hidden.
        refs.sort(key=lambda c: bool(reference_work_keys(c['referenceWork']) & works))
        for candidate in refs:
            if len(albums) - len(extra) - len(unsure) >= min(TARGET, limit):
                break
            ident, credit = album_identity(candidate['id']), performer_key(candidate['artists'])
            if (ident in excluded_ids or shared_edition(edition_keys(candidate), taken) or credit in credits
                    or any(album_identity(a['id']) == ident for a in albums)):
                continue
            albums.append(_finish(candidate, 'reference'))
            taken.update(edition_keys(candidate))
            credits.add(credit)
        if len(albums) > live:
            plan = dict(plan, summary=('실시간 검색 후보와 기존 검증 자료의 참고 음반을 함께 표시합니다.' if live else
                                      '실시간 검색에서 확인한 음반이 없어 기존 검증 자료의 참고 음반을 표시합니다.'))

    for album in albums:
        # Only a live catalogue find that meets every stated condition counts as a recommendation.
        if album['catalogueOrigin'] == 'reference':
            album['direction'] = 'reference'
        elif album.get('direction') in ('session', 'unsure'):
            continue
        elif named and not credited(album, named):
            album['direction'] = 'alternative'
        elif no_conductor(album, request['direction'], comparing):
            album['direction'] = 'conductor'
        elif period and not (album.get('recordedYear') and year_fits(request['direction'], album['recordedYear'])):
            album['direction'] = 'condition'
    if comparing and not re.search(r'판본|초판|원전|version|1[6-9]\d\d\s*년', request['direction'], re.I):
        # The 1915 version of Sibelius 5 is other music than the usual one. Bruckner's symphonies all come in versions, so theirs are only labelled.
        counted = [a for a in albums if a.get('direction') not in APART]
        versions = [a for a in counted if work_version(a) and 'Bruckner' not in composers_named(f"{a['title']} {a.get('verifiedWork') or ''}")]
        if len(versions) * 2 < len(counted):
            for album in versions:
                album['direction'] = 'version'
    apart = Counter(a['direction'] for a in albums if a.get('direction') in APART)
    passed = [a for a in albums if a.get('direction') not in APART][:limit]
    confirmed, albums = len(passed), passed + [a for a in albums if a.get('direction') in APART]
    plan = dict(plan, summary=plan['summary'] or (f'카탈로그에서 확인한 음반 {confirmed}장입니다.' if confirmed else '요청에 맞는 음반을 찾아봤습니다.'))
    for album in albums:
        if dated_request and not album.get('recordedYear'):
            album['sessionAsked'] = True
    if any(a.get('sessionAsked') and not a.get('recordedYear') for a in albums):
        plan = dict(plan, summary=(supported_reason(plan['summary'], {}) + ' 원 녹음 시기가 확인되지 않은 음반은 미확인 후보로 표시합니다.').strip())
    movement = re.search(r'(\d+)악장', comparison.get('listen', ''))
    if movement and confirmed > 1 and not _spent() and music.remaining_discovery_time() > 3:
        # The one difference the catalogue does state: how long each performance takes over that movement.
        lengths = music.track_lengths(passed)
        for album in passed:
            seconds = music.movement_length(lengths.get(album['id'], ()), int(movement[1]))
            if seconds:
                album['movementLength'] = dict(movement=int(movement[1]), seconds=round(seconds))
    one_recording = bool(named or period) and not broad and not comparing
    origins = Counter(a['catalogueOrigin'] for a in albums)
    shown = {a['id'] for a in albums}
    # Several leads can return the same release. Count each release once.
    reasons = Counter(reason for _, reason in {(entry['album']['id'], reason) for entry, reason in rejected
                                               if entry['album']['id'] not in shown})
    diagnostics = dict(target=None if one_recording else normal, limit=limit, open_work=open_work, confirmed=confirmed, unconfirmed_request=apart['unsure'] + apart['condition'],
                       other_performer=apart['alternative'], one_recording=one_recording, no_conductor=apart['conductor'], other_version=apart['version'], calls=music.catalogue_calls(), live=origins['live'],
                       unconfirmed_sessions=apart['session'], reference=origins['reference'], spots=sum(bool(a.get('listen')) for a in passed), verified=len(pool),
                       rejected=dict(reasons), shortage=sorted(set(shortage)) if confirmed < limit else [])
    music.discovery_event('selection', **diagnostics)
    return {'plan': plan, 'comparison': comparison if confirmed > 1 else {}, 'albums': albums, 'errors': list(dict.fromkeys(errors)),
            'local': local_group(albums, local), 'personalized': bool(history), 'request': request, 'round': round_index, 'diagnostics': diagnostics,
            'seenEditions': sorted(prior_keys.union(*(edition_keys(a) for a in albums))),
            'proposed': proposed[-60:],
            'shown': shown_before + [{k: a.get(k) for k in ('artists', 'matchedArtists', 'provider')} for a in albums],
            'seen': (seen + [album_identity(a['id']) for a in albums])[-200:]}
