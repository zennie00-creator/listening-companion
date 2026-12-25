"""Catalogue verification, selection and explanation without Streamlit state."""
from . import music
from .candidates import Candidate
from .experience import album_identity
from .links import MusicError
from .store import now


def select_recordings(plan, request, notes, reactions, previous, more, seen, round_index, history,
                      api_key, model, note_to_album):
    albums, errors = [], []
    heard = {album_identity(n.get('albumId')) for n in notes if n.get('albumId')}
    skipped = {album_identity(r.get('albumId')) for r in reactions if r.get('action') in ('skip', 'heard', 'known')}
    excluded = set(seen)
    prior_keys = set(previous.get('seenEditions', [])) if more else set()
    excluded_keys = prior_keys.copy()
    if not request['include_heard']:
        for item in notes + [r for r in reactions if r.get('action') in ('skip', 'heard', 'known')]:
            if item.get('albumId'):
                excluded_keys.update(music.edition_keys(note_to_album(item) or {}))
        excluded.update(heard | skipped)
    guide = {a['id']: a for a in music.recording_options(request['direction'], excluded)
             if not music.edition_keys(a) & excluded_keys}
    broad = not guide and music.broad_discovery(request['direction'], plan)
    audio = music.sound_requested(request['direction'], request['goals'])
    artist_keys, credit_keys, selected_works = set(), set(), set()

    def live_catalogue(query, provider):
        return music.apple_albums(query) if provider == 'Apple Music' else music.brainz_albums(query)

    def resolve(searches):
        ordered = music.varied_searches(searches, broad)
        for search in sorted(ordered, key=lambda lead: 'editorialReference' in lead or 'recording' in lead):
            if len(albums) >= 3:
                break
            if music.remaining_discovery_time() < 1:
                errors.append('추천 검색 시간 한도에 도달했습니다. 확인된 후보만 표시합니다.')
                break
            artist = music.catalogue_credit(search)
            composer, aliases = music.classical_work(search)
            work = music.work_keys(composer, aliases or [search.get('albumTitle') or search['term']])
            if broad and work & selected_works:
                music.discovery_event('repeated composition', term=search['term'])
                continue
            artist_key = music.normalize(artist)
            if broad and artist_key in artist_keys:
                music.discovery_event('repeated principal', artist=search['artist'])
                continue
            try:
                music.discovery_event('lead', term=search['term'], artist=search['artist'],
                                title=search.get('albumTitle'), aliases=search.get('workAliases', []))
                if not artist and broad:
                    music.discovery_event('unresolved catalogue credit', artist=search['artist'])
                    continue
                if broad and 'editorialReference' in search and not aliases:
                    # Dated references are applied only after live leads have run.
                    music.discovery_event('editorial lead deferred')
                    continue
                elif not broad and 'editorialReference' in search:
                    candidates = [search['editorialReference']]
                elif 'recording' in search:
                    candidates = [search['recording']]
                elif aliases:
                    tracks = music.work_recordings(search['term'], artist or search['artist'], aliases, composer)
                    candidates = sorted(tracks, key=lambda a: a['id'] not in guide)
                elif search.get('albumTitle'):
                    candidates = music.discover_album(search['albumTitle'], artist or search['artist'], live_catalogue)
                else:
                    candidates = music.discover_album(search['term'], artist or search['artist'], live_catalogue)
                # If the catalogue also lists an excluded pressing, keep that
                # performance out of the comparison even under another release ID.
                excluded_versions = [(music.performer_key(a.get('matchedArtists') or a['artists']),
                                      music.recorded_year(a)) for a in candidates
                                     if album_identity(a['id']) in excluded and a.get('matchedTrack')]
                for album in candidates:
                    ident = album_identity(album['id'])
                    credit = music.performer_key(album.get('matchedArtists') or album['artists'])
                    year = music.recorded_year(album)
                    if ident in excluded or any(credit == prior and not (year and other and year != other)
                                                for prior, other in excluded_versions):
                        continue
                    keys = music.edition_keys(album)
                    if keys & excluded_keys or any(a['id'] == album['id'] for a in albums) or (broad and credit and credit in credit_keys):
                        music.discovery_event('duplicate edition or performer')
                        continue
                    if (audio and not album.get('matchedTrack') and album.get('country') == 'US'
                            and album.get('provider') == 'Apple Music' and not album.get('referenceOnly')):
                        album = dict(album, **music.release_track(album, artist))
                    verified_work = music.work_keys(composer, [album['matchedTrack']]) if album.get('matchedTrack') else set()
                    if broad and verified_work & selected_works:
                        music.discovery_event('same verified work', id=ident)
                        continue
                    selected_works.update(work | verified_work)
                    excluded_keys.update(keys)
                    artist_keys.add(artist_key)
                    credit_keys.add(credit)
                    candidate = dict(album | guide.get(album['id'], {}), basisIds=search['basisIds'],
                                     reason=music.listening_cue(search['reason']) if audio else search['reason'])
                    if audio:
                        candidate['soundRequested'] = True
                        if candidate.get('matchedTrack') and not candidate.get('listeningPoint'):
                            candidate['listeningPoint'] = '청취 실험 · ' + music.track_experiment(candidate['matchedTrack'])
                        evidence = music.recording_evidence(candidate)
                        if evidence:
                            candidate['recordingEvidence'] = evidence
                    candidate['catalogueOrigin'] = 'reference' if 'recording' in search or candidate.get('referenceOnly') else 'live'
                    music.discovery_event('accepted', origin=candidate['catalogueOrigin'], id=ident)
                    candidate['metadata'] = Candidate.catalogue(candidate, now() if candidate['catalogueOrigin'] == 'live' else '').fields()
                    albums.append(candidate)
                    break
            except MusicError as error:
                errors.append(str(error))

    resolve(plan['searches'])
    wants_more = (broad and len(albums) < 3) or (len(albums) < 2 and not any(s.get('workAliases') for s in plan['searches']))
    if wants_more and not guide and music.remaining_discovery_time() >= 16:
        tried = ', '.join(s['artist'] + ' / ' + s['term'] for s in plan['searches'])
        direction = request['direction'] + '\n같은 조건에서 앞서 검색한 다음 음반 이외의 후보를 골라주세요: ' + tried
        if broad:
            direction += '\n앞서 시도한 작품을 제외하고 서로 다른 작품을 하나씩 제시하세요. 같은 작품의 모음곡과 전곡은 한 작품으로 셉니다. 지휘자·악단도 바꿔 주세요.'
        try:
            music.discovery_event('supplemental plan requested')
            alternatives = music.plan_searches(api_key, model, direction, request['genre'], request['goals'], history,
                                          round_index=round_index + 1, exclude=seen)
            resolve(alternatives['searches'])
        except MusicError as error:
            errors.append(str(error))
    elif wants_more and not guide:
        music.discovery_event('supplemental plan skipped', reason='less than 16 seconds remaining')
    if not albums and guide:
        albums = [dict(album, provider='Apple Music', country='US', userProvided=False) for album in guide.values()]
        plan = dict(plan, summary='요청에 언급된 작품을 수록한 참고 음반입니다. 발매본별 연주자와 감상 포인트를 비교해 보세요.')
    if len(albums) < 3 and not guide and audio:
        # When the live catalogue fails, provide dated editorial references only
        # for a compatible broad orchestral request. No additional network/API
        # call or manufactured claim; preserve all heard/seen exclusions.
        refs = music.broad_editorial_fallback(request['direction'], request['genre'], request['goals'], plan)
        added = 0
        for candidate in refs:
            if len(albums) >= 3:
                break
            ident = album_identity(candidate['id'])
            keys = music.edition_keys(candidate)
            credit = music.performer_key(candidate['artists'])
            if ident in excluded or keys & excluded_keys or credit in credit_keys or any(album_identity(a['id']) == ident for a in albums):
                continue
            albums.append(candidate)
            excluded_keys.update(keys)
            credit_keys.add(credit)
            added += 1
        if added:
            plan = dict(plan, summary=('실시간 검색 후보와 기존 검증 자료의 참고 음반을 함께 표시합니다.'
                                      if len(albums) > added else
                                      '실시간 검색에서 확인한 음반이 없어 기존 검증 자료의 참고 음반을 표시합니다.'))
    return {'plan': plan, 'albums': albums[:3], 'errors': list(dict.fromkeys(errors)),
        'request': request, 'round': round_index,
        'seenEditions': sorted(prior_keys.union(*(music.edition_keys(a) for a in albums[:3]))), 'seen': (seen + [album_identity(a['id']) for a in albums[:3]])[-200:]}
