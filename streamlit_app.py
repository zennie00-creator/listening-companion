"""Listening Companion — independent, single-owner Streamlit app."""
import hashlib
import io
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, quote
import streamlit as st
from PIL import Image
from listening.auth import setting, valid_password, valid_secret_password
from listening.store import Store, Conflict, now
from listening.notion_store import NotionStore, NotionError
from listening.experience import score_rows, IMPRESSIONS, DECISIONS, editorial_selection, reaction_active, album_identity
from listening.music import (MusicError, apple_albums, brainz_albums, manual_album,
                              discover_album, edition_keys, plan_searches, photo_clues, normalize, work_recordings, recording_options, catalogue_recordings,
                              discovery_budget, discovery_event, remaining_discovery_time, broad_discovery, varied_searches,
                              performer_key, sound_requested, listening_cue, recording_evidence, broad_editorial_fallback,
                              rejects_itself, same_performers, same_coupling, ALREADY_SEARCHED)
from listening.verify import another_composer, asked_performers, asked_work, check_work, credited, title_of
from listening.requested import ambiguous_work, claims_session, only_names_work, named_work, recorded_year, requested_years, shares_disc, supported_reason, undated_lead, without_count

st.set_page_config(page_title='Listening Companion', page_icon='🎧', layout='wide')
st.markdown('''<style>
.block-container{max-width:1180px;padding-top:2rem}
h1,h2,h3{letter-spacing:-.035em;font-weight:500}h1{font-size:42px;line-height:1.4}
[data-testid="stForm"],[data-testid="stVerticalBlockBorderWrapper"]{border-color:#dce1e7;border-radius:6px;background:#fff}
.lc-brand{font:italic 34px Georgia,serif;display:flex;align-items:center;gap:16px;padding:12px 0 24px;border-bottom:1px solid #dce1e7}
.lc-brand span{font:11px Arial,sans-serif;letter-spacing:2px}.lc-brand small{font:12px Arial,sans-serif;margin-left:auto;color:#687586}
.lc-intro{padding:38px 0 24px}.lc-intro span{font-size:10px;letter-spacing:2px;color:#697f96;font-weight:bold}.lc-intro p{font-size:15px;color:#667482}
.lc-principles{background:#eaf0f5;padding:28px;border-radius:6px}.lc-principles h2{font-size:26px}.lc-principles div{border-top:1px solid #d5dfe8;padding-top:18px;margin-top:22px}.lc-principles p{font-size:13px;color:#64798c;line-height:1.8}
.st-key-page [role=radiogroup]{gap:24px;border-bottom:1px solid #dce1e7;padding:10px 0 14px}.st-key-page label{padding:8px 0}.st-key-page label>div:first-child{display:none}
.lc-footer{margin-top:48px;border-top:1px solid #dce1e7;padding:24px 0;color:#758191;font-size:11px;letter-spacing:1px}
</style>''', unsafe_allow_html=True)

ROOT = Path(__file__).parent
GOALS = ['편안하게 쉬기', '일·독서에 집중하기', '활기를 느끼기', '음악에 깊이 몰입하기', '위로·여운 느끼기', '새로운 발견', '연주 비교하기', '소리의 아름다움 듣기']
GOAL_IDS = ['relax', 'focus', 'energy', 'immerse', 'reflect', 'discover', 'compare', 'sound']
KINDS = ['감상 대화', '음악성', '녹음 품질', '내 시스템 재생', '취향', '감상 방향', '사진 감상']


@st.cache_resource
def database(url, backend='postgres', notion_token='', notion_root='', reader_version=''):
    return NotionStore(notion_token, notion_root) if backend == 'notion' else Store(url)


@st.cache_data(ttl=21600, show_spinner=False)
def catalogue(query, provider):
    return apple_albums(query) if provider == 'Apple Music' else brainz_albums(query)


def parse(value, default=None):
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value) if value else default
    except (ValueError, TypeError):
        return default


def message(text):
    st.session_state['notice'] = text
    st.rerun()


def photo_bytes(uploaded):
    if not uploaded:
        return None
    data = uploaded.getvalue()
    if len(data) > 4_000_000:
        raise ValueError('사진은 4MB 이하로 선택해 주세요.')
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in ('JPEG', 'PNG') or image.width * image.height > 25_000_000:
            raise ValueError('25MP 이하의 JPG 또는 PNG 사진을 사용해 주세요.')
        image.verify()
        mime = 'image/jpeg' if image.format == 'JPEG' else 'image/png'
    return data, mime


def show_album(album, asked=None):
    if asked:
        st.caption('요청하신 곡')
        st.subheader(': '.join(asked))
        st.write(album.get('matchedArtists') or album.get('artists') or '')
        st.caption('음반 · ' + album['title'] + (' — 요청하신 곡 외에 다른 곡도 함께 실린 음반입니다.' if shares_disc(album['title'], asked) else ''))
    else:
        st.subheader(album.get('title') or album.get('album') or '음반 정보')
        st.write(album.get('artists') or '')
    if album.get('releaseDate'):
        st.caption('발매 정보 · ' + album['releaseDate'])
    if album.get('userProvided'):
        st.caption('직접 입력한 정보 · 카탈로그 대조와 재생 가능 여부는 확인하지 않았습니다.')
    if album.get('url') and urlsplit(album['url']).scheme == 'https':
        if album.get('provider') == 'Apple Music' and album.get('country') == 'US':
            st.caption('미국 Apple Music 카탈로그 · 한국 스토어 제공 여부 미확인')
        st.link_button(album.get('provider', '음반 페이지') + '에서 확인 ↗', album['url'])


def note_album(note):
    details = parse(note.get('albumDetails'), {})
    return dict(details, title=note.get('albumTitle'), artists=note.get('albumArtists')) if note.get('albumTitle') else None


def choose_album(album):
    st.session_state['chosen_album'] = album
    st.session_state['pending_page'] = '감상 기록'
    st.session_state['editor_version'] = st.session_state.get('editor_version', 0) + 1
    st.rerun()


def render_candidate(album, key, choose=True, asked=None):
    holds = check_work(album, asked) if asked else ''
    with st.container(border=True):
        a, b = st.columns([1, 3])
        if album.get('artwork'):
            a.image(album['artwork'], use_container_width=True)
        else:
            a.caption('공식 재킷 미확인')
        with b:
            show_album(album, title_of(asked) if holds == 'match' else None)
            if holds and holds != 'match':
                st.caption('요청하신 곡인지 미확인 · 카탈로그 표기만으로는 이 음반에 요청하신 곡이 실렸는지 알 수 없습니다.')
            if album.get('referenceOnly'):
                st.caption('참고 음반 · 카탈로그 페이지 확인일 ' + album.get('catalogueCheckedAt', '미상') + ' · 현재 제공·재생 여부 미확인')
                st.caption('자료 대상 작품 · ' + album.get('referenceWork', ''))
            if album.get('recordedYear'):
                st.caption('녹음 시기 · ' + album['recordedYear'] + '년 (카탈로그 표기)')
            elif album.get('sessionUnconfirmed'):
                st.caption('미확인 후보 · 원 녹음 시기를 카탈로그에서 확인하지 못했습니다. 발매 날짜는 녹음 연도가 아닙니다.')
            if album.get('lookedUp'):
                st.caption('같은 작품의 다른 녹음 · AI가 고른 음반이 아니라 카탈로그에서 직접 찾았습니다. 요청의 다른 조건과 맞는지는 확인하지 않았습니다.')
            if album.get('matchedTrack'):
                st.caption('수록곡 · ' + album['matchedTrack'])
                if album.get('matchedArtists') and holds != 'match':
                    st.caption('이 수록곡의 연주 · ' + album['matchedArtists'])
            if album.get('sourceNote'):
                st.write(album['sourceNote'])
                for label, url in album['sources'].items():
                    st.link_button(label, url)
            if album.get('listeningPoint'):
                st.write(album['listeningPoint'])
            evidence = album.get('recordingEvidence')
            if evidence:
                with st.expander('녹음 자료 · 확인된 판본'):
                    st.caption('자료 대상 작품 · ' + evidence.get('work', ''))
                    st.write(evidence.get('sound', ''))
                    for source in evidence.get('sources', []):
                        st.link_button(source['title'], source['url'])
                        st.caption(source.get('scope', ''))
            if album.get('soundRequested'):
                if not (evidence or album.get('sourceNote')):
                    st.caption('이 판본의 요청 음향 특성은 독립 자료에서 확인하지 못했습니다.')
                else:
                    st.caption('녹음 자료와 별개로 해당 스트리밍 마스터의 음질 및 내 시스템에서의 재생은 확인하지 않았습니다.')
            if album.get('reason'):
                st.write(('AI 청취 제안 · 음질 미검증 · ' if album.get('soundRequested') else 'AI 청취 제안 · ') + album['reason'])
            elif album.get('soundRequested') and not album.get('listeningPoint'):
                st.caption('구체적인 청취 지점은 아직 확인하지 못했습니다.')
            if choose and st.button('이 음반으로 감상 남기기', key='pick_' + key):
                choose_album(album)


def save_reaction(store, album, action):
    matches = [r for r in store.list('reaction') if album_identity(r.get('albumId')) == album_identity(album['id'])]
    current = matches[0] if matches else None
    ident = current['id'] if current else hashlib.sha256(album['id'].encode()).hexdigest()
    value = 'clear' if current and current.get('action') == action else action
    store.save('reaction', dict(current or {}, id=ident, albumId=album['id'], albumDetails=json.dumps({k: album.get(k) for k in ('matchedTrack', 'matchedArtists')}), albumTitle=album['title'], albumArtists=album['artists'], action=value), current.get('revision') if current else None)
    return value


def find_recommendations(store, notes, api_key, model, request, more=False):
    with discovery_budget() as events:
        st.session_state['discovery_trace'] = events
        try:
            _find_recommendations(store, notes, api_key, model, request, more)
        finally:
            discovery_event('finished')


def named_plan(work):
    return dict(summary='요청하신 작품의 녹음을 카탈로그에서 직접 찾았습니다. AI의 청취 제안은 없습니다. '
                        '요청에 적은 연주자나 다른 조건과 맞는지는 확인하지 않았습니다.', scope='work_comparison',
                searches=[dict(term=' '.join(work), artist='', reason='', basisIds=[], named=work)] * 3)


def _find_recommendations(store, notes, api_key, model, request, more):
    if not api_key:
        raise MusicError('AI 키가 연결되지 않았습니다. 아래의 음반 직접 검색과 리뷰 음반 비교를 사용할 수 있습니다.')
    text = '\n'.join(filter(None, [request['direction'].strip(), '오늘 듣고 싶은 장르: ' + request['genre'].strip() if request['genre'].strip() else '']))
    if request.get('save_direction', True) and text and st.session_state.get('last_saved_direction') != text:
        store.save('note', {'kind': '감상 방향', 'content': text})
        st.session_state['last_saved_direction'] = text
    reactions = [r for r in store.list('reaction') if reaction_active(r)]
    history = notes if request['use_history'] else []
    if request['use_history']:
        history = history + [{'id': 'reaction:' + r['id'], 'kind': '관심 반응' if r['action'] == 'interested' else '들은 사실 또는 이번 탐색 제외', 'content': r.get('albumTitle', '') + ' · ' + r.get('albumArtists', '') + ' · ' + r['action']} for r in reactions]
    previous = st.session_state.get('recommendations', {})
    seen = previous.get('seen', []) if more else []
    round_index = previous.get('round', 0) + 1 if more else 0
    question = ambiguous_work(request['direction'], request['genre'])
    if question:
        # Known cases are settled here, without a paid call.
        discovery_event('ambiguous work')
        st.session_state['recommendations'] = dict(plan=dict(summary=question, clarification=True, searches=[]), albums=[], errors=[],
                                                    request=request, round=round_index, seen=seen)
        return
    discovery_event('model plan requested')
    plan = plan_searches(api_key, model, request['direction'], request['genre'], request['goals'], history,
                         round_index=round_index, exclude=seen)
    discovery_event('model plan received', scope=plan.get('scope'), count=len(plan['searches']))
    named = named_work(request['direction']) if plan.get('clarification') else None
    if named:
        # The request already names an existing work, so look it up instead of passing the question on.
        discovery_event('needless question', work=' '.join(named))
        plan = named_plan(named)
    if plan.get('clarification'):
        st.session_state['recommendations'] = dict(plan=plan, albums=[], errors=[], request=request,
                                                    round=round_index, seen=seen)
        return
    albums, errors = [], []
    heard = {album_identity(n.get('albumId')) for n in notes if n.get('albumId')}
    skipped = {album_identity(r.get('albumId')) for r in reactions if r.get('action') in ('skip', 'heard', 'known')}
    excluded = set(seen)
    prior_keys = set(previous.get('seenEditions', [])) if more else set()
    shown = previous.get('shown', []) if more else []
    excluded_keys = prior_keys.copy()
    if not request['include_heard']:
        for item in notes + [r for r in reactions if r.get('action') in ('skip', 'heard', 'known')]:
            if item.get('albumId'):
                excluded_keys.update(edition_keys(note_album(item) or {}))
        excluded.update(heard | skipped)
    guide = {a['id']: a for a in recording_options(request['direction'], excluded)
             if not edition_keys(a) & excluded_keys}
    asked = asked_work(request['direction'])
    work = title_of(asked) if asked else None if guide else named_work(request['direction'])
    one_performer = len(plan['searches']) > 1 and len({normalize(s['artist']) for s in plan['searches']}) == 1
    # The planner sometimes labels a request that names only the work as an album or performer search.
    wanted = asked_performers(request['direction']) if work else set()
    open_choice = not wanted and (bool(work and only_names_work(request['direction'])) or plan.get('scope') not in ('exact_album', 'artist_focus') and not one_performer)
    broad = not guide and broad_discovery(request['direction'], plan)
    audio = sound_requested(request['direction'], request['goals'])
    artist_keys, credit_keys, named_rows = set(), set(), None
    wanted_years = requested_years(request['direction'])
    dated_request = bool(wanted_years) or claims_session(request['direction'])

    def live_catalogue(query, provider):
        return apple_albums(query) if provider == 'Apple Music' else brainz_albums(query)

    def resolve(searches):
        nonlocal named_rows
        for search in varied_searches(searches, broad):
            if len(albums) >= 3:
                break
            if remaining_discovery_time() < 1:
                errors.append('추천 검색 시간 한도에 도달했습니다. 확인된 후보만 표시합니다.')
                break
            if rejects_itself(search['reason']):
                discovery_event('lead rejects itself', term=search['term'], artist=search['artist'])
                continue
            artist_key = normalize(search['artist'])
            if broad and artist_key in artist_keys:
                discovery_event('repeated principal', artist=search['artist'])
                continue
            try:
                discovery_event('lead', term=search['term'], artist=search['artist'],
                                title=search.get('albumTitle'), aliases=search.get('workAliases', []))
                if broad and 'editorialReference' in search:
                    # Dated references are applied only after live leads have run.
                    discovery_event('editorial lead deferred')
                    continue
                elif 'editorialReference' in search:
                    candidates = [search['editorialReference']]
                elif 'named' in search:
                    named_rows = named_rows if named_rows is not None else catalogue_recordings(*search['named'])
                    candidates = named_rows
                elif 'recording' in search:
                    candidates = [search['recording']]
                elif work and not search.get('workAliases'):
                    # An album title rarely prints the work in full ('Piano Concertos Nos. 2 & 3'), so check its tracks.
                    candidates = (work_recordings(search['term'], search['artist'], [work[1]], work[0])
                                  or discover_album(search.get('albumTitle') or search['term'], search['artist'], live_catalogue, work[0]))
                elif search.get('workAliases'):
                    tracks = work_recordings(search['term'], search['artist'], search['workAliases'], search.get('composer', ''))
                    candidates = sorted(tracks, key=lambda a: a['id'] not in guide)
                elif search.get('albumTitle'):
                    candidates = discover_album(search['albumTitle'], search['artist'], live_catalogue)
                else:
                    candidates = discover_album(search['term'], search['artist'], live_catalogue)
                # If the catalogue also lists an excluded pressing, keep that
                # performance out of the comparison even under another release ID.
                excluded_credits = {normalize(a.get('matchedArtists') or a['artists']) for a in candidates
                                    if album_identity(a['id']) in excluded and a.get('matchedTrack')}
                for album in candidates:
                    ident = album_identity(album['id'])
                    holds = check_work(album, asked) if asked else 'match'
                    if holds != 'match' or wanted and not credited(album, wanted) or not asked and another_composer(album, request['direction']):
                        discovery_event('another work', id=ident, holds=holds)
                        continue
                    if ident in excluded or normalize(album.get('matchedArtists') or album['artists']) in excluded_credits:
                        continue
                    year = recorded_year(album)
                    if wanted_years and year and year not in wanted_years:
                        discovery_event('other recording year', id=ident, year=year)
                        continue
                    keys = edition_keys(album)
                    credit = performer_key(album.get('matchedArtists') or album['artists'])
                    if keys & excluded_keys or any(a['id'] == album['id'] for a in albums) or (broad and credit and credit in credit_keys):
                        discovery_event('duplicate edition or performer')
                        continue
                    if any(same_coupling(album, a) or (work and open_choice and same_performers(album, a)) for a in albums) or (
                            work and open_choice and any(same_performers(album, a) for a in shown)):
                        discovery_event('same performers', id=ident)
                        continue
                    excluded_keys.update(keys)
                    artist_keys.add(artist_key)
                    credit_keys.add(credit)
                    candidate = dict(album | guide.get(album['id'], {}), basisIds=search['basisIds'],
                                     reason=supported_reason(listening_cue(search['reason']) if audio else search['reason'], album))
                    if undated_lead(search, album['title']):
                        candidate['sessionClaimed'] = True
                    if audio:
                        candidate['soundRequested'] = True
                        evidence = recording_evidence(candidate)
                        if evidence:
                            candidate['recordingEvidence'] = evidence
                    candidate['catalogueOrigin'] = 'reference' if 'recording' in search or candidate.get('referenceOnly') else 'live'
                    discovery_event('accepted', origin=candidate['catalogueOrigin'], id=ident)
                    albums.append(candidate)
                    break
            except MusicError as error:
                errors.append(str(error))

    resolve(plan['searches'])
    wants_more = (broad and len(albums) < 3) or (len(albums) < 2 and not any(s.get('workAliases') for s in plan['searches']))
    if wants_more and not named and not guide and remaining_discovery_time() >= 16:
        tried = ', '.join(s['artist'] + ' / ' + s['term'] for s in plan['searches'])
        direction = request['direction'] + '\n같은 조건에서 앞서 검색한 다음 음반 이외의 후보를 골라주세요: ' + tried
        if broad:
            direction += '\n다른 지휘자·연주자·악단을 우선해 주세요.'
        direction += ALREADY_SEARCHED.get(model, '')
        try:
            discovery_event('supplemental plan requested')
            alternatives = plan_searches(api_key, model, direction, request['genre'], request['goals'], history,
                                          round_index=round_index + 1, exclude=seen)
            resolve(alternatives['searches'])
        except MusicError as error:
            errors.append(str(error))
    proposed = len(albums)
    if work and not named and not wanted_years and (not albums or len(albums) < 3 and open_choice):
        # Too few of the proposed performers could be verified; the catalogue may list more recordings of the work.
        discovery_event('named work looked up', work=' '.join(work))
        resolve(named_plan(work)['searches'])
        for album in albums[proposed:]:
            album['lookedUp'] = True
        if albums and not proposed:
            plan = dict(named_plan(work), summary='AI가 제안한 음반을 확인하지 못해 같은 작품의 녹음을 카탈로그에서 직접 찾았습니다. '
                        '요청에 적은 연주자나 다른 조건과 맞는지는 확인하지 않았습니다.')
    if not albums and guide:
        albums = [dict(album, provider='Apple Music', country='US', userProvided=False) for album in guide.values()]
        plan = dict(plan, summary='요청에 언급된 작품을 수록한 참고 음반입니다. 발매본별 연주자와 감상 포인트를 비교해 보세요.')
    if len(albums) < 3 and not guide and audio:
        # When the live catalogue fails, provide dated editorial references only
        # for a compatible broad orchestral request. No additional network/API
        # call or manufactured claim; preserve all heard/seen exclusions.
        refs = broad_editorial_fallback(request['direction'], request['genre'], request['goals'], plan)
        added = 0
        for candidate in refs:
            if len(albums) >= 3:
                break
            ident = album_identity(candidate['id'])
            keys = edition_keys(candidate)
            credit = performer_key(candidate['artists'])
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
    plan = dict(plan, summary=without_count(plan['summary']) or (f'카탈로그에서 확인한 음반 {len(albums[:3])}장입니다.' if albums else '요청에 맞는 음반을 찾아봤습니다.'))
    for album in albums:
        year = recorded_year(album)
        if year:
            album['recordedYear'] = year
        elif dated_request or album.get('sessionClaimed'):
            album['sessionUnconfirmed'] = True
    if any(a.get('sessionUnconfirmed') for a in albums[:3]):
        plan = dict(plan, summary=(supported_reason(plan['summary'], {}) + ' 원 녹음 시기가 확인되지 않은 음반은 미확인 후보로 표시합니다.').strip())
    st.session_state['recommendations'] = {'plan': plan, 'albums': albums[:3], 'errors': list(dict.fromkeys(errors)),
        'request': request, 'round': round_index,
        'seenEditions': sorted(prior_keys.union(*(edition_keys(a) for a in albums[:3]))), 'seen': (seen + [album_identity(a['id']) for a in albums[:3]])[-200:],
        'shown': shown + [{k: a.get(k) for k in ('artists', 'matchedArtists', 'provider')} for a in albums[:3]],
        'narrow': bool(work and not open_choice)}


def discover(store, notes, api_key, model):
    st.caption('DISCOVER & LISTEN')
    st.subheader('오늘은 어떤 음악을 만나볼까요?')
    st.write('음반을 몰라도 괜찮습니다. 오늘의 기분에서 시작해 보세요.')
    with st.form('discover'):
        direction = st.text_area('오늘 듣고 싶은 음악', max_chars=3000, placeholder='몽환적이지만 너무 과격하지 않은 전자음악을 듣고 싶어요.')
        genre = st.text_input('듣고 싶은 장르 · 선택 사항', max_chars=80)
        goals = st.multiselect('오늘의 청취 경험', GOALS)
        use_history = st.checkbox('내 감상·취향 원문을 AI 검색 조건에 반영', value=False)
        include_heard = st.checkbox('이미 들은 음반도 포함', value=False)
        save_direction = st.checkbox('이번 요청 문장을 내 기록에 남기기', value=False)
        submitted = st.form_submit_button('나를 위한 음반 발견하기', type='primary')
    request = {'direction': direction, 'genre': genre, 'goals': goals, 'use_history': use_history, 'include_heard': include_heard, 'save_direction': save_direction}
    st.caption('기록에 남기면 위에 적은 문장이 나의 최근 기록에 저장됩니다. 끄더라도 추천 결과는 같습니다. '
               '저장한 기록은 "내 감상·취향 원문을 AI 검색 조건에 반영"을 켰을 때만 AI에 보냅니다.')
    if submitted:
        try:
            with st.spinner('오늘의 요청을 해석하고 실제 카탈로그에서 찾고 있습니다…'):
                find_recommendations(store, notes, api_key, model, request)
        except MusicError as error:
            st.session_state.pop('recommendations', None)
            st.error(str(error))
    if st.session_state.get('discovery_trace'):
        with st.expander('검색 과정 확인'):
            for error in (st.session_state.get('recommendations') or {}).get('errors', []):
                st.caption(error)
            st.json(st.session_state['discovery_trace'])
    result = st.session_state.get('recommendations')
    if result:
        st.info(result['plan']['summary'])
        if result['albums']:
            live_count = sum(a.get('catalogueOrigin') == 'live' for a in result['albums'])
            st.caption(f"이번 카탈로그 조회 {live_count}장 · 기존 참고 자료 {len(result['albums']) - live_count}장")
        if result['errors'] and not result['albums']:
            st.warning('검색의 일부 단계를 끝내지 못해 확인하지 못한 후보가 있습니다. 잠시 후 다시 시도해 주세요. 자세한 내용은 검색 과정 확인에 있습니다.')
        if result['plan'].get('clarification'):
            st.caption('위 입력란에서 조건을 보완하고 다시 검색해 주세요.')
            return
        if result['round'] and not result['albums']:
            st.info('앞서 표시한 후보를 제외하고 새로운 음반을 확인하지 못했습니다.')
        elif not result['albums']:
            st.info('이번 검색에서 맞는 음반을 확인하지 못했습니다. 음반이 존재하지 않는다는 뜻은 아닙니다.')
        elif len(result['albums']) < 3:
            st.caption('카탈로그가 일부 조회에 응답하지 않아 더 찾지 못했습니다. 다시 요청하면 더 나올 수 있습니다.' if result['errors'] else
                       '연주자나 음반을 지정한 요청으로 보고 다른 연주자의 음반을 더하지 않았습니다.' if result.get('narrow') else
                       '현재 조건에서 확인한 후보만 표시합니다. 확인되지 않은 후보로 개수를 채우지 않습니다.')
        for album in result['albums']:
            render_candidate(album, 'recommend_' + album['id'], asked=asked_work(result['request']['direction']))
            if album.get('basisIds'):
                with st.expander('추천에 참고한 내 원문'):
                    for note in notes:
                        if note['id'] in album['basisIds']:
                            st.write(note.get('content', ''))
                            st.button('원문 보기·보완', key='basis_' + album['id'] + note['id'],
                                      on_click=open_note_editor, args=(note['id'],))
            columns = st.columns(3)
            for column, action, label in zip(columns, ['interested', 'known', 'skip'], ['관심 있어요', '이미 들어봤어요', '이번에는 건너뛰기']):
                if column.button(label, key=action + album['id']):
                    value = save_reaction(store, album, action)
                    st.success('반응을 취소했습니다.' if value == 'clear' else '반응을 저장했습니다. 다음 탐색부터 반영합니다.')
        changed = request != result.get('request')
        if changed:
            st.caption('선택이 바뀌었습니다. 아래는 이전 결과입니다. 발견하기를 눌러 갱신해 주세요.')
        if st.button('다른 후보 찾아보기', disabled=changed):
            try:
                with st.spinner('이미 본 후보를 제외하고 다른 음반을 찾고 있습니다…'):
                    find_recommendations(store, notes, api_key, model, request, more=True)
                st.rerun()
            except MusicError as error:
                st.error(str(error))
    st.divider()
    st.subheader('음반이나 아티스트를 직접 찾기')
    search_panel('discovery', allow_choose=True)
    with st.expander('리뷰 자료가 연결된 음반 비교'):
        editorial_page(store)
    with st.expander('저장한 음반 반응'):
        for reaction in store.list('reaction'):
            if not reaction_active(reaction):
                continue
            st.write(reaction.get('albumTitle', '') + ' · ' + reaction.get('action', ''))
            if st.button('이 반응 취소', key='clear_' + reaction['id']):
                store.save('reaction', dict(reaction, action='clear'), reaction.get('revision'))
                st.rerun()
        st.caption('이번에는 건너뛰기 반응은 7일 동안 적용합니다. 취소한 반응은 추천에 사용하지 않습니다.')
        st.caption('미평가는 부정 평가가 아닙니다. 반응은 이 앱 소유자의 탐색에만 사용합니다.')


def editorial_page(store):
    curated = json.loads((ROOT / 'data/curated-albums.json').read_text())
    st.caption('CURATED LISTENING · 첫 큐레이션')
    st.subheader('무엇에 귀 기울이고 싶으세요?')
    columns = st.columns(3)
    for column, label, term in zip(columns, ['골드베르크 변주곡', '베토벤 4번', '말러 2번'], ['골드베르크', '베토벤 4번', '말러 2번']):
        if column.button(label + ' 비교하기'):
            st.session_state['curated_query'] = term
            st.session_state['curated_goals'] = []
    query = st.text_input('작품·연주자 검색', key='curated_query')
    selected = st.multiselect('감상 방향으로 좁히기', GOALS, key='curated_goals')
    result = editorial_selection(curated, query, [GOAL_IDS[GOALS.index(g)] for g in selected])
    st.caption('여러 연주자나 작품은 쉼표로 나눕니다. 한 음반의 조건은 띄어쓰기로 묶습니다.')
    st.write('검색 결과 ' + str(len(result['items'])) + '개')
    if result['unmatchedQueries']:
        st.info('현재 확인한 음반 목록에서 찾지 못한 검색어: ' + ' · '.join(result['unmatchedQueries']))
    if result['fallback']:
        st.info('선택한 감상 방향과 맞는다는 근거가 부족하여 검색 조건에 맞는 음반을 대신 보여드립니다.')
    columns = st.columns(2)
    for i, entry in enumerate(result['items']):
        item = entry['recording']
        with columns[i % 2], st.container(border=True):
            st.image(item['artwork']['url'], use_container_width=True)
            st.subheader(item['work'])
            st.write(item['artists'])
            st.caption(item['release'])
            st.write(item['reason'])
            st.link_button('Apple Music에서 듣기 ↗', item['catalogue']['url'])
            if st.button('감상 포인트 보기', key='detail_' + item['id']):
                st.session_state['curated_detail'] = item['id']
    item = next((r for r in curated if r['id'] == st.session_state.get('curated_detail')), None)
    if item:
        with st.container(border=True):
            st.subheader(item['work'])
            st.write(item['artists'])
            st.caption(item['release'] + ' · ' + item['recorded'])
            st.markdown('**이 음반을 고른 이유**')
            st.write(item['reason'])
            album = {'id': item['id'], 'title': item['album'], 'artists': item['artists'], 'url': item['catalogue']['url'], 'provider': item['catalogue']['provider'], 'releaseDate': item['release'], 'userProvided': False}
            for point in item['points']:
                st.markdown('**' + point['where'] + '**')
                st.caption(point['type'])
                st.write(point['claim'])
                st.write(point['question'])
                st.link_button('출처 · ' + point['where'] + ' ↗', item['sources'][point['sourceIndex']]['url'])
                if st.button('이 포인트의 감상 남기기', key='point_' + item['id'] + point['id']):
                    choose_album(dict(album, pointId=point['id']))
            st.markdown('**녹음에 관한 근거**')
            st.write(item['sound'])
            for source in item['sources']:
                st.link_button(source['title'], source['url'])
                st.caption(source['scope'])
            st.caption('자료 확인: ' + item['catalogue']['checkedAt'] + ' · 계정별 재생 가능 여부와 스트리밍 마스터는 별도 확인')
            if st.button('음반 감상 남기기', key='curated_' + item['id']):
                choose_album(album)
    with st.expander('오늘의 기분이나 상황도 기록하기'):
        text = st.text_area('자유롭게 적어주세요', max_chars=1500)
        if st.button('감상 방향 저장', disabled=not text.strip()):
            store.save('note', {'kind': '감상 방향', 'content': text})
            message('감상 방향을 원문과 날짜로 보존했습니다.')


def search_panel(prefix, allow_choose=False, initial_query='', album_key='chosen_album'):
    with st.form(prefix + '_search'):
        query = st.text_input('음반명 · 작품 · 아티스트', value=initial_query[:160], key=prefix + '_query', max_chars=160)
        provider = st.radio('검색할 카탈로그', ['Apple Music', 'MusicBrainz'], horizontal=True, key=prefix + '_provider')
        find = st.form_submit_button('음반 검색')
    if find and query.strip():
        try:
            with st.spinner('카탈로그에서 확인하고 있습니다…'):
                st.session_state[prefix + '_results'] = catalogue(query.strip(), provider)
        except MusicError as error:
            st.error(str(error))
    for album in st.session_state.get(prefix + '_results', []):
        if allow_choose:
            render_candidate(album, prefix + album['id'])
        else:
            with st.container(border=True):
                show_album(album)
                if st.button('이 음반 정보 선택', key=prefix + album['id']):
                    st.session_state[album_key] = album
                    st.rerun()


def reset_new_note():
    st.session_state.pop('chosen_album', None)
    st.session_state['editor_version'] = st.session_state.get('editor_version', 0) + 1


def open_note_editor(note_id):
    st.session_state['editing_note'] = note_id


def close_note_editor():
    st.session_state.pop('editing_note', None)
    st.session_state.pop('edit_chosen_album', None)
    st.session_state['edit_version'] = st.session_state.get('edit_version', 0) + 1


@st.dialog('감상 보기·보완', width='large', on_dismiss=close_note_editor)
def note_editor(store, environments, api_key, model, current):
    if not current:
        st.warning('이 감상을 불러올 수 없습니다. 목록을 새로고침한 뒤 다시 열어 주세요.')
        return
    try:
        journal(store, environments, api_key, model, current=current)
    except (Conflict, MusicError, NotionError) as error:
        st.error(str(error))


def journal(store, environments, api_key, model, current=None):
    if current:
        editor = f"edit_{st.session_state.get('edit_version', 0)}_{current['id']}"
        album_key = 'edit_chosen_album'
        st.caption('저장한 감상을 보완합니다. 원문과 이전 작성 내용은 이력에 남습니다.')
        old_photo = store.photo(current['id'])
        if old_photo:
            st.image(old_photo[0], width=280)
    else:
        editor = str(st.session_state.get('editor_version', 0)) + 'new'
        album_key = 'chosen_album'
        old_photo = None
        st.caption('LISTENING JOURNAL')
        st.subheader('감상 쓰기·보완')
        st.button('새 감상 쓰기', on_click=reset_new_note)
    chosen = st.session_state.get(album_key) or (dict(note_album(current), id=current.get('albumId')) if current and note_album(current) else None)
    if chosen:
        with st.container(border=True):
            if chosen.get('artwork'):
                st.image(chosen['artwork'], width=160)
            show_album(chosen)
    with st.expander('음반 찾기 · 선택 사항', expanded=False):
        search_panel('journal_' + editor, initial_query=(current or {}).get('albumHint') or '', album_key=album_key)
        if st.session_state.get('journal_' + editor + '_clue'):
            st.info(st.session_state['journal_' + editor + '_clue'])
        if api_key:
            if old_photo and st.button('첨부한 사진으로 음반 정보 확인', key='read_saved_' + editor):
                try:
                    with st.spinner('저장한 사진에서 음반 후보를 찾고 있습니다…'):
                        clue = photo_clues(api_key, model, old_photo)
                        st.session_state['journal_' + editor + '_results'] = catalogue(clue['query'], 'Apple Music')
                        st.session_state['journal_' + editor + '_clue'] = clue['clues']
                    st.rerun()
                except MusicError as error:
                    st.error(str(error))
            image_clue = st.file_uploader('재킷 사진에서 검색어 찾기', type=['jpg', 'jpeg', 'png'], key='ocr_' + editor)
            if image_clue and st.button('사진을 AI로 읽기', key='read_' + editor):
                try:
                    with st.spinner('재킷의 글자를 확인하고 있습니다…'):
                        clue = photo_clues(api_key, model, photo_bytes(image_clue))
                        st.session_state['journal_' + editor + '_results'] = catalogue(clue['query'], 'Apple Music')
                        st.session_state['journal_' + editor + '_clue'] = clue['clues']
                    st.rerun()
                except (MusicError, ValueError) as error:
                    st.error(str(error))
            st.caption('이 기능은 선택한 재킷 사진만 OpenAI로 보냅니다. 따로 작성한 감상은 보내지 않습니다.')
    original = current or {}
    env_map = {e['id']: e for e in environments}
    env_options = [''] + list(env_map)
    old_env = original.get('environmentId') or ''
    if old_env and old_env not in env_options:
        env_options.append(old_env)
    default_id = old_env if current else next((e['id'] for e in environments if e.get('isDefault')), '')
    with st.form('journal_form_' + editor):
        hint = st.text_area('듣던 음반 · 작품 · 연주자', value=original.get('albumHint') or '', max_chars=1000)
        content = st.text_area('감상', value=original.get('content') or '', height=180, max_chars=6000)
        with st.expander('음악적 느낌 · 오디오적 리스닝 포인트', expanded=bool(current)):
            musical = st.text_area('음악적 느낌', value=original.get('musicalNotes') or '', max_chars=6000)
            sonic = st.text_area('오디오적 리스닝 포인트', value=original.get('sonicNotes') or '', max_chars=6000)
        environment_id = st.selectbox('그때의 청취 환경', env_options, index=env_options.index(default_id) if default_id in env_options else 0,
            format_func=lambda v: '환경 미지정' if not v else env_map.get(v, {}).get('name', '기록 당시 환경'))
        refresh = st.checkbox('현재 청취 환경 설정으로 스냅샷 갱신', value=False) if current else False
        context = st.text_area('공간·기기 · 그날의 추가 메모', value=original.get('listeningContext') or '', max_chars=6000)
        kind = st.selectbox('기록 분류', KINDS, index=KINDS.index(original.get('kind')) if original.get('kind') in KINDS else 0)
        uploaded = st.file_uploader('감상에 사진 첨부 · 선택 사항', type=['jpg', 'jpeg', 'png'])
        with st.expander('검색이 안 되나요? Apple Music · TIDAL 주소로 직접 연결'):
            manual_url = st.text_input('앨범 공유 주소', max_chars=2000, placeholder='https://music.apple.com/kr/album/… 또는 https://tidal.com/browse/album/…')
            manual_title = st.text_input('직접 연결할 음반명', max_chars=500)
            manual_artists = st.text_input('직접 연결할 아티스트 · 연주자', max_chars=500)
            st.caption('입력한 정보는 카탈로그에서 검증된 정보와 구분하여 보관합니다.')
        saved = st.form_submit_button('보완 내용 저장' if current else '감상 저장하기', type='primary')
    if saved:
        try:
            if not any(v.strip() for v in (content, musical, sonic)):
                raise ValueError('감상이나 리스닝 포인트를 한 줄 남겨 주세요.')
            album = manual_album(manual_url, manual_title, manual_artists) if manual_url.strip() else chosen
            picture = photo_bytes(uploaded)
            snapshot = original.get('environmentSnapshot')
            if not current or refresh or environment_id != old_env:
                env = env_map.get(environment_id)
                snapshot = json.dumps({k: env.get(k) for k in ('id', 'name', 'details', 'revision')}, ensure_ascii=False) if env else None
            payload = dict(original, kind=kind, content=content, musicalNotes=musical, sonicNotes=sonic, listeningContext=context,
                           albumHint=hint, environmentId=environment_id or None, environmentSnapshot=snapshot)
            if album:
                payload.update(albumId=album['id'], albumTitle=album['title'], albumArtists=album['artists'],
                    albumDetails=json.dumps({k: album.get(k) for k in ('url', 'artwork', 'matchedTrack', 'matchedArtists', 'provider', 'releaseDate', 'catalogueNumbers', 'country', 'userProvided')}, ensure_ascii=False))
                if album.get('pointId'):
                    payload['pointId'] = album['pointId']
            if picture:
                payload['photoKey'] = 'database-photo'
            store.save('note', payload, original.get('revision') if current else None,
                       photo=picture[0] if picture else None, photo_mime=picture[1] if picture else 'image/jpeg')
            if current:
                close_note_editor()
            else:
                reset_new_note()
            message('감상을 저장했습니다. 원문과 수정 이력을 함께 보관합니다.')
        except (ValueError, OSError) as error:
            st.error(str(error))
    if current:
        with st.expander('이전 작성 내용'):
            for history in store.revisions('note', current['id']):
                st.caption(f"{history['revision']}번째 작성 · {history['savedAt']}")
                for field in ('content', 'musicalNotes', 'sonicNotes', 'listeningContext'):
                    if history['note'].get(field):
                        st.write(history['note'][field])


def recent_notes(store, notes):
    st.divider()
    st.subheader('나의 최근 기록')
    st.caption(f'기록 {len(notes)}개 · 나에게만 표시')
    query = st.text_input('감상 · 음반 · 연주자에서 찾기')
    if not notes:
        st.info('아직 표시할 기록이 없습니다. 기존 기록이 있었다면 백업·가져오기의 저장 연결 점검에서 연결 상태를 확인할 수 있습니다.')
    for note in notes:
        if query and query.casefold() not in ' '.join(str(note.get(k) or '') for k in ('content', 'albumTitle', 'albumArtists', 'albumHint', 'musicalNotes', 'sonicNotes')).casefold():
            continue
        with st.container(border=True):
            st.caption((note.get('kind') or '감상') + ' · ' + note.get('createdAt', '')[:10])
            album = note_album(note)
            if album:
                show_album(album)
            photo = store.photo(note['id'])
            if photo:
                st.image(photo[0], width=200)
            elif note.get('photoKey'):
                st.warning('이 감상의 사진은 아직 이전되지 않았습니다.')
            st.write(note.get('content', ''))
            for field, label in [('musicalNotes', '음악적 느낌'), ('sonicNotes', '오디오적 리스닝 포인트'), ('listeningContext', '그날의 상황')]:
                if note.get(field):
                    st.markdown('**' + label + '**')
                    st.write(note[field])
            snapshot = parse(note.get('environmentSnapshot'))
            if isinstance(snapshot, dict) and snapshot:
                name = snapshot.get('name')
                with st.expander(f'기록 당시 청취 환경 · {name}' if name else '기록 당시 청취 환경'):
                    st.write(snapshot.get('details') or '기록된 장비·공간 세부 정보가 없습니다.')
            st.button('감상 보기·보완', key='edit_' + note['id'],
                      on_click=open_note_editor, args=(note['id'],))


def environment_page(store, environments):
    st.caption('LISTENING ENVIRONMENTS')
    st.subheader('자주 듣는 공간과 오디오')
    choices = [''] + [e['id'] for e in environments]
    by_id = {e['id']: e for e in environments}
    selected = st.selectbox('등록된 환경', choices, format_func=lambda v: by_id[v]['name'] if v else '새 환경 등록')
    current = by_id.get(selected, {})
    with st.form('environment_' + selected):
        name = st.text_input('환경 이름', value=current.get('name', ''), max_chars=200)
        details = st.text_area('공간 · 스피커 배치 · 기기 · 케이블 · 설정', value=current.get('details', ''), height=320, max_chars=12000)
        default = st.checkbox('새 감상의 기본 환경', value=bool(current.get('isDefault')))
        save = st.form_submit_button('청취 환경 저장', type='primary')
    if save:
        if not name.strip():
            st.error('환경 이름을 입력해 주세요.')
        else:
            try:
                store.save('environment', dict(current, name=name, details=details, isDefault=int(default), archived=0), current.get('revision'))
                message('청취 환경을 저장했습니다. 과거 감상에 보관된 환경은 유지됩니다.')
            except Conflict as error:
                st.error(str(error))
    st.caption('환경을 수정해도 이전 감상과 청음 실험의 당시 설정은 바뀌지 않습니다.')
    if current and st.button('선택 목록에서 빼기'):
        store.save('environment', dict(current, archived=1, isDefault=0), current.get('revision'))
        message('선택 목록에서 뺐습니다. 예전 감상과 실험에 남긴 환경은 보존됩니다.')
    for environment in environments:
        with st.container(border=True):
            st.subheader(environment['name'] + (' · 기본 환경' if environment.get('isDefault') else ''))
            st.write(environment.get('details') or '기기·공간 메모를 추가할 수 있습니다.')


def experiment_page(store, environments):
    st.caption('LISTENING EXPERIMENTS')
    st.subheader('나의 청음 실험')
    experiments = store.list('experiment')
    templates = json.loads((ROOT / 'data/experiment-templates.json').read_text())
    with st.expander('새 A/B 청음 실험 만들기'):
        template = st.radio('시작 방법', ['직접 만든 실험', '추천 · 후면 커튼 개폐 비교'], horizontal=True)
        plan = templates['curtain'] if template.startswith('추천') else {}
        with st.form('new_experiment_' + str(bool(plan))):
            title = st.text_input('실험 제목', value=plan.get('title', ''), max_chars=200)
            category = st.selectbox('실험 분류', templates['categories'], index=templates['categories'].index(plan.get('category', '기타')))
            variable = st.text_input('이번에 바꾸는 한 가지', value=plan.get('variable', ''), max_chars=500)
            left, right = st.columns(2)
            baseline = left.text_area('A · 기준 조건', value=plan.get('baseline', ''), max_chars=3000)
            variant = right.text_area('B · 비교 조건', value=plan.get('variant', ''), max_chars=3000)
            fixed = st.text_area('그대로 유지할 조건', value=plan.get('fixedConditions', ''), max_chars=6000)
            tracks = st.text_area('기준곡 · 구간', value=plan.get('referenceTracks', ''), max_chars=6000)
            protocol = st.text_area('실행 순서', value=plan.get('protocol', 'A → B → A 순서로 같은 곡·같은 음량에서 비교합니다.'), max_chars=6000)
            criteria = st.text_input('평가 기준 · 쉼표로 구분', value=', '.join(plan.get('criteria', ['중앙 음상', '공간감', '자연스러움'])), max_chars=1000)
            effect = st.text_area('예상하는 변화 · 가설', value=plan.get('expectedEffect', ''), max_chars=3000)
            rollback = st.text_area('원래 설정으로 돌아갈 기준', value=plan.get('rollbackRule', ''), max_chars=3000)
            env_id = st.selectbox('실험 당시 청취 환경', [''] + [e['id'] for e in environments], format_func=lambda v: next((e['name'] for e in environments if e['id'] == v), '미지정'))
            create = st.form_submit_button('실험 계획 저장')
        if create:
            criteria_values = [v.strip() for v in criteria.split(',') if v.strip()]
            if not all(v.strip() for v in (title, variable, baseline, variant, tracks)) or not 1 <= len(criteria_values) <= 12:
                st.error('제목·변수·A/B 조건·기준곡과 평가 기준 1~12개를 입력해 주세요.')
            else:
                env = next((e for e in environments if e['id'] == env_id), None)
                store.save('experiment', {'title': title, 'variable': variable, 'baseline': baseline, 'variant': variant,
                    'fixedConditions': fixed, 'referenceTracks': tracks, 'protocol': protocol, 'criteria': criteria_values,
                    'expectedEffect': effect, 'rollbackRule': rollback, 'category': category, 'origin': 'recommendation' if plan else 'custom', 'templateId': plan.get('templateId'),
                    'environmentId': env_id or None, 'environmentSnapshot': json.dumps(env, ensure_ascii=False) if env else None})
                message('실험 계획을 저장했습니다.')
    for experiment in experiments:
        with st.expander(experiment.get('title', '청음 실험')):
            for field, label in [('variable', '변수'), ('baseline', 'A · 기준'), ('variant', 'B · 비교'), ('fixedConditions', '고정 조건'), ('referenceTracks', '기준곡'), ('protocol', '실행 순서'), ('expectedEffect', '가설'), ('rollbackRule', '복귀 기준')]:
                st.markdown('**' + label + '**')
                st.write(experiment.get(field) or '미기록')
            snapshot = parse(experiment.get('environmentSnapshot'))
            if snapshot:
                st.caption('실험 당시 청취 환경 · ' + snapshot.get('name', ''))
                st.write(snapshot.get('details', ''))
            runs = [r for r in store.list('run') if r.get('experimentId') == experiment['id']]
            for run in runs:
                st.markdown('**청음 결과 · ' + run.get('listenedOn', '') + '**')
                st.write('A: ' + run.get('observationsA', ''))
                st.write('B: ' + run.get('observationsB', ''))
                for score in score_rows(run.get('scores'), experiment.get('criteria', [])):
                    st.markdown('**' + score['criterion'] + '**')
                    if score.get('impression'):
                        st.write(score['impression'])
                    if score.get('a') is not None or score.get('b') is not None:
                        st.caption('점수 A ' + str(score.get('a') if score.get('a') is not None else '미평가') + ' · B ' + str(score.get('b') if score.get('b') is not None else '미평가'))
                    if score.get('detail'):
                        st.write(score['detail'])
                st.write(run.get('decision', '') + ' · ' + run.get('conclusion', ''))
                if run.get('originalSnapshot'):
                    st.caption('정정 이유 · ' + run.get('correctionReason', ''))
                    st.write(parse(run['originalSnapshot'], run['originalSnapshot']))
            run_options = [''] + [r['id'] for r in runs if r.get('revision', 1) == 1]
            run_id = st.selectbox('결과 추가 / 한 번 정정', run_options, key='run_pick_' + experiment['id'], format_func=lambda v: next((r.get('listenedOn', '') for r in runs if r['id'] == v), '새 청음 결과'))
            original = next((r for r in runs if r['id'] == run_id), {})
            with st.form('run_' + experiment['id'] + run_id):
                listened = st.text_input('청음 날짜', value=original.get('listenedOn', now()[:10]))
                obs_a = st.text_area('A에서 들은 점', value=original.get('observationsA', ''), max_chars=6000)
                obs_b = st.text_area('B에서 들은 점', value=original.get('observationsB', ''), max_chars=6000)
                scores = []
                for prior in score_rows(original.get('scores'), experiment.get('criteria', [])):
                    criterion = prior['criterion']
                    choices = ['선호 미기록'] + IMPRESSIONS
                    value = prior.get('impression')
                    impression = st.selectbox(criterion + ' 선호', choices, index=choices.index(value) if value in choices else 0)
                    detail = st.text_input(criterion + ' 차이 메모', value=prior.get('detail') or '', max_chars=500)
                    score = dict(prior, impression=None if impression == '선호 미기록' else impression, detail=detail)
                    if run_id:
                        left, right = st.columns(2)
                        for column, side in [(left, 'a'), (right, 'b')]:
                            score[side] = column.selectbox(criterion + ' ' + side.upper() + ' 점수 정정', [None, 1, 2, 3, 4, 5], index=prior.get(side) or 0, format_func=lambda v: '미평가' if v is None else str(v))
                    scores.append(score)
                decisions = list(DECISIONS)
                if original.get('decision') and original['decision'] not in decisions:
                    decisions.append(original['decision'])
                decision = st.selectbox('이번 결론', decisions, index=decisions.index(original.get('decision')) if original.get('decision') in decisions else 0)
                conclusion = st.text_area('결론의 근거', value=original.get('conclusion', ''), max_chars=6000)
                reason = st.text_input('정정 이유', max_chars=1000) if run_id else ''
                add = st.form_submit_button('결과 한 번 정정' if run_id else '청음 결과 저장')
            if add:
                if not obs_a.strip() and not obs_b.strip() and not conclusion.strip() and not any(s.get('impression') or s.get('detail', '').strip() or s.get('a') is not None or s.get('b') is not None for s in scores):
                    st.error('청음 관찰이나 결론을 남겨 주세요.')
                elif run_id and not reason.strip():
                    st.error('정정 이유를 입력해 주세요.')
                else:
                    try:
                        payload = dict(original, experimentId=experiment['id'], listenedOn=listened, observationsA=obs_a, observationsB=obs_b, scores=scores, decision=decision, conclusion=conclusion)
                        if run_id:
                            if all(payload.get(k) == original.get(k) for k in ('listenedOn', 'observationsA', 'observationsB', 'scores', 'decision', 'conclusion')):
                                raise Conflict('바뀐 내용이 없습니다. 원래 기록은 그대로 유지합니다.')
                            payload.update(originalSnapshot=json.dumps(original, ensure_ascii=False), correctionReason=reason)
                        store.save('run', payload, original.get('revision'))
                        message('결과를 저장했습니다. 미평가는 부정 평가가 아닙니다.')
                    except Conflict as error:
                        st.error(str(error))


def backup_page(store):
    st.caption('DATA & BACKUPS')
    st.subheader('전체 백업과 기록 가져오기')
    st.write('감상 원문·사진·수정 이력·청취 환경·청음 실험을 ZIP 한 파일로 내보내고 가져옵니다.')
    st.caption('백업에는 개인 기록이 들어 있습니다. GitHub에 올리지 않고 개인 보관함에 보관해 주세요.')
    if hasattr(store, 'diagnostics'):
        with st.expander('저장 연결 점검'):
            st.caption('연결된 페이지와 앱이 찾은 기록 수를 확인합니다. 토큰과 감상 원문은 표시하지 않습니다.')
            if st.button('저장 연결 상태 확인'):
                st.json(dict(store.diagnostics(), aiConfigured=bool(setting('OPENAI_API_KEY')), aiModel=setting('OPENAI_MODEL', 'gpt-4.1-mini')))
    if st.button('전체 백업 준비'):
        st.session_state['backup_download'] = store.export()
    if st.session_state.get('backup_download'):
        st.download_button('내 기록 ZIP 내려받기', data=st.session_state['backup_download'], file_name='listening-companion-backup-' + now()[:10] + '.zip', mime='application/zip')
    upload = st.file_uploader('기존 기록 ZIP 가져오기', type=['zip'])
    if upload:
        try:
            counts = store.import_backup(upload.getvalue(), dry_run=True)
            st.write({'감상': counts['note'], '사진': counts['photos'], '수정 이력': counts['histories'], '청취 환경': counts['environment'], '실험': counts['experiment'], '실험 결과': counts['run']})
            st.caption('같은 기록은 중복 생성하지 않습니다. 같은 ID의 내용이 다르면 전체 가져오기를 중단합니다.')
            if st.button('이 백업을 내 앱으로 가져오기', type='primary'):
                store.import_backup(upload.getvalue(), dry_run=False)
                message('백업을 가져왔습니다. 원래 사이트의 기록은 삭제하지 않았습니다.')
        except (ValueError, KeyError, OSError) as error:
            st.error('백업을 가져오지 못했습니다. ' + str(error))


def main():
    mode = setting('LC_DEPLOYMENT_MODE', 'cloud')
    url = setting('DATABASE_URL')
    backend = setting('STORAGE_BACKEND', 'postgres').lower()
    notion_token, notion_root = setting('NOTION_TOKEN'), setting('NOTION_PAGE_ID')
    if mode == 'local':
        (ROOT / 'data').mkdir(exist_ok=True)
        if backend != 'notion':
            url = url or 'sqlite:///' + str(ROOT / 'data/listening.sqlite3')
    if backend == 'notion' and (not notion_token or not notion_root):
        st.title('Listening Companion')
        st.info('Notion 저장 연결이 필요합니다. 이 앱의 Secrets에 NOTION_TOKEN과 NOTION_PAGE_ID를 등록하고, Notion 페이지의 연결 메뉴에서 전용 연결을 추가해 주세요.')
        st.stop()
    if backend not in ('postgres', 'notion'):
        st.error('STORAGE_BACKEND는 notion 또는 postgres로 설정해 주세요.')
        st.stop()
    if mode != 'local' and backend != 'notion' and (not url or not url.startswith(('postgres://', 'postgresql://', 'postgresql+psycopg://'))):
        st.title('Listening Companion')
        st.info('감상 기록을 영구 보관할 데이터베이스 연결이 필요합니다. 배포 안내에 따라 이 앱의 Secrets에 DATABASE_URL을 등록해 주세요.')
        st.caption('Streamlit Cloud의 임시 디스크에는 감상을 저장하지 않습니다.')
        st.stop()
    if mode != 'local':
        password_hash = setting('APP_PASSWORD_HASH')
        direct_password = setting('APP_PASSWORD')
        if not password_hash and len(direct_password) < 12:
            st.info('개인 기록 보호를 위한 앱 비밀번호 설정이 필요합니다. 배포 안내를 확인해 주세요.')
            st.stop()
    try:
        # Imported reader modules can change without changing database() itself.
        # Include their source in the resource key so deployments replace old readers.
        source = ROOT / 'listening' / ('notion_store.py' if backend == 'notion' else 'store.py')
        reader_version = hashlib.sha256(source.read_bytes()).hexdigest()
        store = database(url, backend, notion_token, notion_root, reader_version=reader_version)
    except NotionError as error:
        st.error(str(error))
        st.stop()
    except Exception:
        st.error('저장소에 연결하지 못했습니다. 연결 설정을 확인해 주세요. 비밀번호와 주소의 상세 값은 화면에 표시하지 않습니다.')
        st.stop()
    if mode != 'local':
        fingerprint = hashlib.sha256((password_hash or direct_password).encode()).hexdigest()
        if st.session_state.get('authorized') != fingerprint:
            st.title('나만의 감상실에 오신 것을 환영합니다.')
            blocked = store.login_blocked()
            with st.form('login'):
                password = st.text_input('앱 비밀번호', type='password')
                entered = st.form_submit_button('감상실 열기', disabled=blocked > 0)
            if blocked:
                st.info(f'잠시 후 다시 시도해 주세요. 남은 대기 시간: {blocked}초')
            if entered:
                success = valid_password(password, password_hash) if password_hash else valid_secret_password(password, direct_password)
                store.login_result(success)
                if success:
                    st.session_state['authorized'] = fingerprint
                    st.rerun()
                st.error('비밀번호를 확인해 주세요.')
            st.stop()
    st.markdown('<div class="lc-brand">LC<span>LISTENING COMPANION</span><small>나만의 감상실</small></div>', unsafe_allow_html=True)
    pages = ['오늘의 음악', '감상 기록', '청음 실험', '청취 환경', '나의 취향', '백업·가져오기']
    if st.session_state.get('pending_page'):
        st.session_state['page'] = st.session_state.pop('pending_page')
    page = st.radio('감상실', pages, key='page', horizontal=True, label_visibility='collapsed')
    if mode != 'local' and st.button('잠그기'):
        st.session_state.clear()
        st.rerun()
    headings = {'오늘의 음악': '음반을 발견하고, 더 깊이 듣기.', '감상 기록': '좋았던 순간을, 잊지 않도록.', '청음 실험': '나의 소리를 찾아가는 실험.', '청취 환경': '나의 공간과 오디오.', '나의 취향': '들을수록 선명해지는 취향.', '백업·가져오기': '내 기록은 내가 보관하기.'}
    st.markdown('<section class="lc-intro"><span>A SPACE FOR CLOSE LISTENING</span><h1>' + headings[page] + '</h1><p>음반의 매력을 발견하고, 나만의 청취 경험을 쌓아갑니다.</p></section>', unsafe_allow_html=True)
    if st.session_state.get('notice'):
        st.success(st.session_state.pop('notice'))
    api_key, model = setting('OPENAI_API_KEY'), setting('OPENAI_MODEL', 'gpt-4.1-mini')
    try:
        if page == '백업·가져오기':
            backup_page(store)
            return
        notes = store.list('note')
        environments = [e for e in store.list('environment') if not e.get('archived')]
        if page in ('오늘의 음악', '감상 기록', '나의 취향'):
            primary, aside = st.columns([1.65, 1], gap='large')
            with primary, st.container(border=True):
                if page == '오늘의 음악':
                    discover(store, notes, api_key, model)
                elif page == '감상 기록':
                    journal(store, environments, api_key, model)
                else:
                    st.subheader('지금의 취향을 남겨주세요.')
                    with st.form('taste'):
                        content = st.text_area('좋아하는 음악과 녹음의 특징', max_chars=6000)
                        save = st.form_submit_button('나의 취향 저장', type='primary')
                    if save and content.strip():
                        store.save('note', {'kind': '취향', 'content': content})
                        message('취향 원문과 날짜를 저장했습니다.')
            with aside:
                st.markdown('''<aside class="lc-principles"><small>OUR LISTENING NOTES</small><h2>같은 음반,<br>서로 다른 기준.</h2><div><b>01　음악성</b><p>해석, 흐름, 긴장감과 연주의 설득력.</p></div><div><b>02　녹음 품질</b><p>홀톤, 공기감, 악기 질감과 균형.</p></div><div><b>03　내 시스템 재생</b><p>나의 공간과 오디오에서 느끼는 감상.</p></div><p>아직 평가하지 않은 항목은 비워 둡니다. 한 번의 기분으로 평생의 취향을 정하지 않습니다.</p></aside>''', unsafe_allow_html=True)
            recent_notes(store, [n for n in notes if n.get('kind') == '취향'] if page == '나의 취향' else notes)
            if note_id := st.session_state.get('editing_note'):
                note_editor(store, environments, api_key, model, store.get('note', note_id))
        elif page == '청취 환경':
            environment_page(store, environments)
        elif page == '청음 실험':
            experiment_page(store, environments)
    except (Conflict, MusicError, NotionError) as error:
        st.error(str(error))
    except Exception:
        st.error('작업을 완료하지 못했습니다. 기록은 저장소에 유지됩니다. 새로고침 후 확인해 주세요.')
    st.markdown('<div class="lc-footer">LISTENING COMPANION　 음악을 듣고, 나를 알아가는 시간.</div>', unsafe_allow_html=True)


if __name__ == '__main__':
    main()
