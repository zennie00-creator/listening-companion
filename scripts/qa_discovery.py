"""Opt-in Streamlit QA. Temporary database, real metadata, fixed plans unless --live-ai."""
import argparse
import json
import os
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from listening.store import Store

ROOT = Path(__file__).resolve().parents[1]
CASES = {}


def work(composer, term, aliases, artists):
    return [dict(term=term, composer=composer, artist=a, workAliases=aliases,
                 reason='해당 악장의 템포와 성부 사이의 균형을 비교해 보세요.') for a in artists]


def releases(pairs):
    return [dict(term=t, albumTitle=t, artist=a, reason=r) for t, a, r in pairs]


mahler = work('Mahler', 'Mahler Resurrection', ['Symphony No. 2', 'Resurrection'],
              ['Leonard Bernstein', 'Claudio Abbado', 'Simon Rattle'])
moon = work('Beethoven', 'Beethoven Moonlight', ['Op. 27 No. 2', 'Piano Sonata No. 14'],
            ['Wilhelm Kempff', 'Claudio Arrau', 'Murray Perahia'])
jazz = releases([('Waltz for Debby', 'Bill Evans', '피아노 프레이즈 사이로 움직이는 베이스를 따라가 보세요.'),
                 ('Still Live', 'Keith Jarrett', '긴 즉흥 프레이즈에 리듬 섹션이 답하는 순간을 비교해 보세요.'),
                 ('Gently Disturbed', 'Avishai Cohen', '조금 더 긴장감을 원할 때 반복 리듬의 어긋남을 들어보세요.')])
orchestral = releases([('The Rite of Spring', 'Minnesota Orchestra', '총주에서 현악의 리듬과 북의 어택을 따로 따라가 보세요.'),
                       ('Respighi', 'Minnesota Orchestra', '금관이 들어온 뒤에도 현의 움직임이 들리는지 비교해 보세요.')])
CASES.update({
    'karajan-nine': ('카라얀이 서로 다른 시기에 녹음한 베토벤 교향곡 9번을 비교해 주세요. 같은 녹음의 재발매는 한 번만 포함하고, 원 녹음 시기를 구분한 근거도 알려주세요.', '클래식', None),
    'mahler': ('말러 교향곡 2번 부활의 서로 다른 녹음 3개를 비교해서 듣고 싶어. 지휘와 음향 특성의 차이도 알려줘.', '클래식', mahler),
    'sound': ('대편성 관현악에서 총주의 현악기가 뭉개지지 않고, 타악기의 양감보다는 타격감과 잔향이 잘 느껴지는 음반을 추천해줘.', '클래식', orchestral),
    'trio': ('늦은 밤에 피아노 트리오를 듣고 싶어. 약간의 긴장감과 연주자 사이의 상호작용은 좋지만 지나치게 격렬한 음악은 피하고 싶어.', '재즈', jazz),
    'personal': ('오늘은 몰랐던 관현악 명반을 발견하고 싶어.', '클래식', orchestral),
    'moon-ko': ('베토벤 월광 소나타의 인상적인 녹음 3장.', '클래식', moon),
    'moon-en': ('Beethoven Moonlight Sonata, Op. 27 No. 2, three recordings.', '클래식', moon),
    'ambiguous': ('라흐마니노프 2번 추천해줘.', '클래식', '피아노 협주곡 2번과 교향곡 2번 중 어느 작품을 원하시나요?'),
    'conflict': ('현악 사중주 음반만, 장르는 재즈', '재즈', '재즈 현악 사중주 편성인지 클래식 레퍼토리인지 알려주세요.'),
    'missing': ('모차르트 교향곡 99번의 특정 녹음.', '클래식', '표준 교향곡 목록에서 99번을 확인할 수 없습니다. 작품 번호를 확인해 주세요.'),
    'eve': ('오늘 크리스마스 이브에요. 음악 추천 부탁해요.', '클래식 또는 재즈', releases([
        ('A Charlie Brown Christmas', 'Vince Guaraldi Trio', '피아노 트리오'), ('Christmas with Chanticleer', 'Chanticleer', '합창')])),
    'jupiter': ('Mozart Jupiter album recommended by audiophiles', '', work('Mozart','Mozart Jupiter',['K 551','Symphony No. 41'],['Charles Mackerras','René Jacobs','Claudio Abbado'])),
    'new-work': ('드보르자크 신세계 교향곡 녹음을 비교하고 싶어요.', '클래식', work('Dvořák','Dvorak New World',['Symphony No. 9','Op. 95'],['Rafael Kubelík','Herbert von Karajan'])),
    'new-genre': ('차분한 보사노바 음반 추천', '보사노바', releases([('Getz/Gilberto','Stan Getz','기타와 테너 색소폰이 선율을 주고받는 지점을 들어보세요.')]))
})


# Reproduce display-title formatting independently of model availability.
CASES['sound-display-title'] = (*CASES['sound'][:2], [
    dict(term=t, albumTitle=f'{t} — {a}', artist=a, reason='총주 뒤 타악기의 감쇠를 비교해 보세요.')
    for t, a in [('The Rite of Spring', 'Minnesota Orchestra'), ('The Planets', 'Adrian Boult'),
                 ('Pictures at an Exhibition', 'Chicago Symphony Orchestra')]
])


# Reconstructed from production QA credits and works; raw model JSON was unavailable.
CASES['sound-multilingual'] = (*CASES['sound'][:2], [
    dict(term=title, albumTitle=title, artist=artist)
    for title, artist in [('Mahler: Symphony No. 2', '길버트 카플란'),
                          ('Beethoven: Symphony No. 4', '카를로스 클라이버'),
                          ('Mahler: Symphony No. 2', '이반 피셔')]
])


def directed(*groups):
    return [dict(lead, direction=direction) for direction, leads in zip(('close', 'step', 'new'), groups) for lead in leads]


# An open request answered with nine leads. The plan is fixed; the catalogue is real.
CASES['wide-orchestral'] = ('오늘은 몰랐던 관현악 명반을 발견하고 싶어.', '클래식', directed(
    work('Brahms', 'Brahms Symphony No. 4', ['Symphony No. 4'], ['Bernard Haitink'])
    + work('Tchaikovsky', 'Tchaikovsky Symphony No. 6', ['Symphony No. 6'], ['Yevgeny Mravinsky'])
    + work('Sibelius', 'Sibelius Symphony No. 2', ['Symphony No. 2'], ['Colin Davis']),
    work('Nielsen', 'Nielsen Symphony No. 4', ['Symphony No. 4'], ['Herbert Blomstedt'])
    + work('Bartók', 'Bartok Concerto for Orchestra', ['Concerto for Orchestra'], ['Fritz Reiner'])
    + work('Ravel', 'Ravel Daphnis et Chloé', ['Daphnis'], ['Charles Dutoit']),
    work('Lutosławski', 'Lutoslawski Symphony No. 3', ['Symphony No. 3'], ['Esa-Pekka Salonen'])
    + work('Takemitsu', 'Takemitsu From me flows what you call Time', ['From me flows'], ['Carl St. Clair'])
    + work('Adams', 'John Adams Harmonielehre', ['Harmonielehre'], ['Michael Tilson Thomas'])))
CASES['wide-jazz'] = ('뭘 들을지 모르겠어. 재즈로 골라줘.', '재즈', directed(
    releases([('Kind of Blue', 'Miles Davis', ''), ('Blue Train', 'John Coltrane', ''), ('Time Out', 'Dave Brubeck', '')]),
    releases([('Speak No Evil', 'Wayne Shorter', ''), ('Point of Departure', 'Andrew Hill', ''), ('Bright Size Life', 'Pat Metheny', '')]),
    releases([('The Epic', 'Kamasi Washington', ''), ('Universal Beings', 'Makaya McCraven', ''), ('Black Radio', 'Robert Glasper', '')])))


# The focused check for the second review of the model change. Live AI only.
# Not in the app's own list of shared numbers, so the model must ask by itself.
CASES['ambiguous-ai'] = ('슈만 2번 추천해줘.', '클래식', None)
CASES['rach-concerto'] = ('라흐마니노프 피아노 협주곡 2번 추천해줘.', '클래식', None)
CASES['rach-symphony'] = ('라흐마니노프 교향곡 2번 추천해줘.', '클래식', None)
CASES['karajan-1962'] = ('카라얀이 1962년에 녹음한 베토벤 교향곡 9번을 찾아줘.', '클래식', None)
# The final check of the wide recommendations. Live AI only.
CASES['rach-one'] = ('라흐마니노프 1번 피아노 협주곡', '클래식', None)
CASES['jupiter-sound'] = ('모차르트 주피터 교향곡, 오디오파일이 추천하는 녹음 좋은 음반', '클래식', None)

# Requests that no earlier paid run used, for the check after the fifth review. Live AI only.
CASES.update({name: (direction, genre, None) for name, direction, genre in (
    ('new-large', '금관과 낮은 현이 두텁게 쌓이는 후기 낭만 관현악을 크게 듣고 싶어. 말러는 말고.', '클래식'),
    ('new-modern', '20세기 이후에 작곡된 대편성 관현악 가운데 처음 듣기에 좋은 음반을 골라줘.', '클래식'),
    ('new-hall', '콘서트홀의 앞뒤 깊이와 자연스러운 잔향이 느껴지는 관현악 녹음을 듣고 싶어.', '클래식'),
    ('new-bass', '콘트라베이스 줄의 울림과 심벌의 여운이 또렷하게 들리는 소편성 재즈 녹음을 추천해줘.', '재즈'),
    ('final-bass-trio', '콘트라베이스와 심벌의 울림을 듣기 좋은 피아노 트리오 음반을 추천해줘.', '재즈'),
    ('new-trio-classical', '바이올린, 첼로, 피아노로 연주하는 피아노 삼중주를 듣고 싶어. 브람스나 슈베르트 말고 덜 알려진 작품으로.', '클래식'),
    ('new-trio-jazz', '베이스와 드럼이 피아노만큼 앞에 나서는 피아노 트리오 음반을 찾아줘.', '재즈'),
    ('new-concerto', '오늘 저녁에 집중해서 들을 협주곡 음반을 골라줘.', '클래식'),
    ('new-la-mer', '드뷔시 바다를 여러 지휘자의 연주로 비교하고 싶어.', '클래식'),
    ('new-sibelius', '시벨리우스 교향곡 5번의 서로 다른 녹음을 비교해서 듣고 싶어.', '클래식'),
    ('new-abbado', '클라우디오 아바도가 지휘한 브람스 교향곡 4번을 찾아줘.', '클래식'),
    ('new-gould', '글렌 굴드가 1981년에 녹음한 바흐 골드베르크 변주곡을 찾아줘.', '클래식'),
    # For the check before the change to gpt-6-luna. The app does not know Bruch's number, so the model must ask.
    ('switch-dvorak', '드보르자크 교향곡 8번을 여러 지휘자의 연주로 비교하고 싶어.', '클래식'),
    ('switch-quartet', '현악 사중주의 네 악기가 가까이서 또렷하게 들리는 음반을 추천해줘.', '클래식'),
    ('switch-kleiber', '카를로스 클라이버가 지휘한 베토벤 교향곡 7번을 찾아줘.', '클래식'),
    ('switch-bruch', '브루흐 1번 추천해줘.', '클래식'))})


def run(case, live, profile=None, personalized=False):
    direction, genre, proposal = CASES[case]
    if proposal is None and not live:
        raise ValueError(f'{case} requires --live-ai')
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        env = dict(LC_DEPLOYMENT_MODE='local', STORAGE_BACKEND='postgres', DATABASE_URL='sqlite:///'+folder+'/qa.db')
        if not live:
            env['OPENAI_API_KEY'] = 'fixture'
            plan = {'searches': proposal, 'summary':'합성 검색 계획'} if isinstance(proposal,list) else {'clarification':proposal,'searches':[]}
            def fixed_plan(key, model, instructions, payload):
                if case == 'sound-multilingual':
                    leads = proposal if not payload['round'] else [
                        dict(term='Stravinsky Firebird', composer='Stravinsky', workAliases=['Firebird'],
                             artist=credit) for credit in ('Georg Solti', 'Simon Rattle', 'Sergiu Celibidache')]
                    return dict(scope='discovery', summary='합성 계획 · 운영 QA 재현', searches=leads)
                if case.startswith('wide-'):
                    return dict(plan, scope='discovery')
                if case == 'personal' and any('실내악' in n.get('sonicNotes','') for n in payload['notes']):
                    return {'searches':releases([('Appalachian Spring', 'Orpheus Chamber Orchestra',
                                                   '작은 편성에서 선율을 주고받는 대목을 들어보세요.')]),
                            'summary':'합성 B 검색 계획'}
                return plan
            stack.enter_context(patch('listening.music.ai_json', side_effect=fixed_plan))
        stack.enter_context(patch.dict(os.environ, env))
        if profile:
            Store(env['DATABASE_URL']).save('note',dict(content='합성 취향',sonicNotes=profile))
        app = AppTest.from_file(str(ROOT/'streamlit_app.py'), default_timeout=180).run()
        next(w for w in app.text_area if w.label=='오늘 듣고 싶은 음악').set_value(direction)
        next(w for w in app.text_input if w.label.startswith('듣고 싶은 장르')).set_value(genre)
        next(w for w in app.checkbox if w.label.startswith('내 감상')).set_value(personalized)
        next(w for w in app.checkbox if w.label=='이번 요청 문장을 내 기록에 남기기').uncheck()
        started = time.monotonic()
        next(w for w in app.button if w.label=='나를 위한 음반 발견하기').click().run()
        result = app.session_state['recommendations'] if 'recommendations' in app.session_state else {}
        return dict(case=case, comparison=result.get('comparison'), diagnostics=result.get('diagnostics'), elapsed=round(time.monotonic()-started, 2),
                    trace=app.session_state['discovery_trace'] if 'discovery_trace' in app.session_state else [], profile=profile, personalized=personalized, model='live' if live else 'fixture', errors=[w.value for w in [*app.error,*app.exception,*app.warning]],
                    info=[result['plan']['summary']] if result else [], cards=[{k:a.get(k) for k in ('metadata','provider','id','title','artists','matchedTrack','matchedArtists','url','artwork','country','reason','listen','basisIds','sourceNote','sources','releaseDate','catalogueOrigin','referenceOnly','recordingEvidence','listeningPoint','recordedYear','recordedBasis','sessionUnconfirmed','sessionAsked','explanation','direction','movementLength','reasonAbout')} for a in result.get('albums',[])])


def failures(result):
    """Check stable contracts. A live catalogue outage should fail the QA run."""
    cards = result['cards']
    problems = list(result['errors'])
    if result['case'] in ('ambiguous', 'conflict', 'missing'):
        if cards or not any('보완' in text for text in result['info']) and not any(
                word in text for text in result['info'] for word in ('확인', '알려주세요', '원하시나요')):
            problems.append('Expected an explanation without invented releases')
        return problems
    if not cards or len({a['id'] for a in cards}) != len(cards):
        problems.append('Expected distinct verified releases')
    if result['case'] in ('sound', 'sound-display-title', 'sound-multilingual', 'trio'):
        live_ids = {a['id'] for a in cards if a.get('catalogueOrigin') == 'live'}
        if len(live_ids) < 3:
            problems.append(f'Only {len(live_ids)} distinct catalogue results from this request; target 3')
        if result['elapsed'] > 30:
            problems.append('Discovery took more than 30 seconds')
    if result['case'] == 'sound-multilingual':
        for card in cards:
            if not card.get('matchedTrack') or not card.get('listeningPoint'):
                problems.append('Missing track evidence or listening experiment')
        if result['model'] == 'fixture':
            expected = ('symphony no. 2', 'symphony no. 4', 'firebird')
            tracks = ' '.join((card.get('matchedTrack') or '').lower() for card in cards)
            if not all(name in tracks for name in expected):
                problems.append('Expected three distinct verified compositions in the reconstructed plan')
    if result['case'].startswith('wide-'):
        live = [a for a in cards if a.get('catalogueOrigin') == 'live']
        if len(live) < 6 or len({a.get('direction') for a in live}) < 3:
            problems.append(f'Expected six or more live cards in three directions, got {len(live)}')
        if result['elapsed'] > 30:
            problems.append('Discovery took more than 30 seconds')
    if result['case'] == 'karajan-nine':
        if len(cards) < 2 or any(not a.get('matchedTrack') for a in cards):
            problems.append('Need two or more track-verified candidates for session comparison')
        # Release IDs and release dates alone cannot establish separate performances.
    if result['case'] in ('mahler', 'moon-ko', 'moon-en', 'jupiter'):
        if len(cards) != 3 or any(not a['matchedTrack'] or not a['artwork'] for a in cards):
            problems.append('Expected three illustrated releases with track evidence')
    return problems


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases', nargs='*')
    parser.add_argument('--live-ai',action='store_true')
    args=parser.parse_args()
    if args.live_ai and not os.environ.get('OPENAI_API_KEY'):
        parser.error('Live AI requires an existing test environment credential.')
    problems = []
    names = args.cases or [name for name, case in CASES.items() if args.live_ai or case[2] is not None]
    for name in names:
        profiles = [('대편성 총주·잔향·현악 선명도 선호', True), ('실내악적 규모·친밀하고 부드러운 음악 선호', True),
                    ('대편성 총주·잔향·현악 선명도 선호', False), ('실내악적 규모·친밀하고 부드러운 음악 선호', False)] if name == 'personal' else [(None,False)]
        for profile, enabled in profiles:
            result = run(name, args.live_ai, profile, enabled)
            problems.extend(f'{name}: {reason}' for reason in failures(result))
            print(json.dumps(result, ensure_ascii=False), flush=True)
    if problems:
        raise SystemExit('\n'.join(problems))
