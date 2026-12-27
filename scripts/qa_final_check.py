"""Judge the four requests of the last check before the merge of PR #21. Free: it reads saved results and calls nothing.

python scripts/qa_final_check.py results.jsonl

It covers what a program can decide. A person still reads the printed texts for claims without a source and for wrong albums."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from listening.discovery import APART
from listening.requested import work_version
from listening.verify import asked_work, check_work, composers_named

FINAL = {'new-large': 3, 'new-sibelius': 3, 'new-gould': 1, 'final-bass-trio': 3}


def problems(result):
    case, counted = result['case'], [c for c in result['cards'] if c.get('direction') not in APART]
    found = [f'오류 화면: {text}' for text in result['errors']]
    if result['elapsed'] > 30:
        found.append(f"{result['elapsed']}초 걸림")
    if len(counted) < FINAL[case]:
        found.append(f'적합 음반 {len(counted)}장, 최소 {FINAL[case]}장')
    for card in counted:
        text = f"{card['title']} {card.get('matchedTrack') or ''}"
        if case == 'new-large' and 'Mahler' in composers_named(text):
            found.append(f'말러가 합격으로 셈: {text}')
        if case == 'new-sibelius' and (check_work(card, asked_work(result['request'])) != 'match' or work_version(card)):
            found.append(f'다른 작품이나 판본이 합격으로 셈: {text}')
        if case == 'new-gould' and (card.get('recordedYear') != '1981' or 'Gould' not in (card.get('matchedArtists') or card['artists'])):
            found.append(f'1981년 굴드가 아닌데 합격으로 셈: {text}')
    if case == 'new-sibelius' and (not (result.get('comparison') or {}).get('listen') or len({c.get('listen') for c in counted}) > 1):
        found.append('같은 청취 구간이 없음')
    return found


def causes(result):
    """What may explain a shortage, each kind apart. None of it turns a miss into a pass."""
    trace = result['trace']
    apple = sum(e.get('status') == 403 for e in trace)
    brainz = sum('/ws/2/' in e['stage'] and e.get('status') != 200 for e in trace)
    own = sum('limit' in e['stage'] for e in trace)
    asked = sum(e['stage'] in ('/search', '/lookup') and e.get('status') != 'answered before' for e in trace)
    return f"Apple 거절 {apple}/{asked}회 · 앱 자체 한도 도달 {own}회 · MusicBrainz 실패 {brainz}회 · 부족 사유 {(result.get('diagnostics') or {}).get('shortage')}"


if __name__ == '__main__':
    results = [json.loads(line) for line in open(sys.argv[1], encoding='utf-8') if line.startswith('{"case"')]
    missing = set(FINAL) - {r['case'] for r in results}
    failed = bool(missing)
    for name in sorted(missing):
        print(f'미달 {name}: 실행되지 않음')
    for result in results:
        found = problems(result)
        failed = failed or bool(found)
        print(f"\n{'미달' if found else '통과'} {result['case']} · {result['elapsed']}초 · AI {len(result['calls'])}회")
        print('  원인 자료:', causes(result))
        for text in found:
            print('  !', text)
        print('  비교 구간:', (result.get('comparison') or {}).get('listen'))
        for card in result['cards']:
            print(f"  [{card.get('direction')}] {card['title']} | {card.get('matchedArtists') or card['artists']} | {card.get('matchedTrack')}")
            print('     ', card.get('reason'), '/', card.get('listen') or card.get('listeningPoint'))
    raise SystemExit(1 if failed else 0)
