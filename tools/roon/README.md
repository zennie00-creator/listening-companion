# 개발용 Mac mini에서 Roon 메타데이터 확인

지정한 구역의 현재 상태를 한 번 읽고 Roon 검색 결과의 분류별 목록을 읽습니다. 결과는 로컬 터미널에만 표시합니다. 음원, 재생 제어, 클라우드 전송, DB 연결은 사용하지 않습니다.

**상태 (2026-12-25 실측, `12c7176`):** 개발용 Mac에서 실제 Roon Server 검색이 결과를 반환했습니다. 결과가 요청한 작품과 맞는지, 소장 여부, 판본은 아직 미검증입니다.

| 검색어 | 경로 | Albums | Tracks | Works | 맨 위 대표 결과 |
|---|---|---|---|---|---|
| Mahler Symphony No. 2 | `search` | 47 | 89 | 20 | 1 |
| Mahler Symphony No. 2 | Library 안의 Search | 47 | 89 | 20 | 1 |
| 말러 교향곡 2번 | `search` | 1 | 42 | 없음 | 없음 |
| 말러 교향곡 2번 | Library 안의 Search | 1 | 42 | 없음 | 없음 |

- 모든 항목에 `title`, `subtitle`, `hint`, `item_key`가 있었습니다. `image_key` 값은 Works에만 없었습니다. 그 밖의 필드는 없었습니다.
- 두 경로의 건수가 같습니다. 따라서 Library 경로를 라이브러리 한정 검색으로 볼 근거가 없습니다. 항목까지 같은지는 비교하지 않았습니다.
- 첫 단계에서 검색 상자가 확인된 목록은 Library뿐입니다. TIDAL 안의 검색 상자는 확인되지 않았습니다.
- 한국어 검색어는 앨범을 거의 찾지 못했습니다. 카탈로그 언어의 검색어를 사용하세요.

## 실행

개발용 Mac에서 이 브랜치를 체크아웃하고 실행하세요 (Node 18.3 이상).

```sh
cd tools/roon
npm ci --ignore-scripts
npm test
npm start -- "Mahler Symphony No. 2" "청음실" --also "말러 교향곡 2번" --path both --albums 1
```

실행 후 Roon의 설정 → Extensions에서 **Listening Companion Metadata Probe**를 승인하세요. 승인 상태는 프로세스 메모리에만 있어 실행할 때마다 다시 승인해야 할 수 있습니다. `--also`를 반복하면 한 번의 승인으로 여러 검색어를 확인합니다. 읽기가 끝나면 스스로 종료합니다. 필요 시 Roon에서 승인을 해제하세요.

| 인자 | 뜻 |
|---|---|
| 두 번째 인자 | 구역 이름 또는 ID. 생략하면 재생 정보를 읽지 않습니다. 일치하지 않으면 구역 목록을 표시합니다 |
| `--path search` | 기본값. `search` 계층에 검색어를 보냅니다 |
| `--path browse` | 일반 Browse의 첫 단계 목록(Library, TIDAL 등) 안에 있는 검색 상자를 찾아 사용합니다. 설정 메뉴는 열지 않습니다 |
| `--path both` | 두 경로를 비교합니다 |
| `--albums 0-5` | 앨범 분류에서 앞의 몇 장을 열어 수록곡 목록을 읽습니다 |

표준 출력은 관찰한 목록(제목·식별자 포함)이고, 마지막 요약은 표준 오류로 나옵니다. 종료 코드는 결과 있음 0, 연결 뒤 실패 1, 어느 경로에서도 결과를 얻지 못함 2입니다.

## 검색 요청 형식

`search` 계층에서는 `input`과 `pop_all: true`를 **한 요청**에 넣습니다. 0.1.0은 초기화 후 검색어를 따로 보냈습니다. 공개 구현 [bestimmaa/roon-mcp](https://github.com/bestimmaa/roon-mcp/blob/HEAD/src/SearchService.ts)는 나눠 보내면 "No Results"가 나온다고 기록하고 있어, 이전 말러 2번 No Results와 같은 검색어가 형식을 고친 뒤 결과를 반환한 실측과 일치합니다. 공식 [Browse 문서](https://roonlabs.github.io/node-roon-api/RoonApiBrowse.html)에는 이 조건이 적혀 있지 않습니다.

## 요약의 상태

| 상태 | 뜻 |
|---|---|
| `list` | 한 분류 이상에서 항목을 읽음. 요청한 작품과 일치한다는 뜻은 아님 |
| `no_results` | 정상 응답이나 읽을 항목이 없음 |
| `no_search_prompt` | 일반 Browse 첫 단계에서 검색 상자를 찾지 못함 |
| `incomplete` | 읽는 중 실패하여 일부만 확인 |
| `timeout` / `provider_error` / `error` | 8초 무응답 / SDK 오류 / Roon이 오류 메시지를 표시 |

## 추천 음반과 표시 이름 대조

2026-12-25 실측(PR #20의 비교 도구 `7070118`): 고정된 Apple 추천 6장 가운데 제목이 같은 것은 5장, 제목과 연주자가 모두 같은 것은 0장이었습니다. 제목이 같다는 것은 같은 녹음이라는 뜻이 아닙니다.

0장의 원인은 저장한 파일로 로컬에서 확인합니다. Roon에 접속하지 않으며 제목·이름·식별자 없이 건수만 출력합니다.

```sh
python3 tools/roon/credit_gap.py <고정 추천 결과.jsonl> ~/roon-probe.jsonl --case "mahler=Mahler Symphony No. 2" --case sound-multilingual
```

`cards_matched`는 느슨해지는 순서입니다: 현재 규칙 → `[[번호|이름]]` 링크 표기 제거 → 이름 표기 차이 → 한쪽이 이름을 덜 표시 → 같은 인물만 공유. `exactly_one`이 아니면 후보가 여러 개라 특정할 수 없습니다. 느슨한 규칙의 일치는 원인 진단용이며 같은 녹음의 근거가 아닙니다.

## 해석의 한계

- `item_key`는 검색 세션 안에서만 쓰는 임시 값입니다. 저장하거나 음반 ID로 쓰지 마세요.
- 검색 결과에는 라이브러리와 스트리밍 항목이 섞일 수 있습니다. 결과에 있다는 사실이나 TIDAL·Library라는 경로 이름만으로 소장을 확정하지 마세요.
- 제목·부제·이미지 키로 작곡가·악단·판본·녹음 연도·녹음 세션을 확정하지 마세요.

재생 중인 구역과 정지된 구역에서 three_line 필드를 Roon 화면과 대조하세요. 공유할 때에는 마지막 요약만 옮기세요. 요약에는 직접 입력한 검색어가 들어 있습니다. Roon은 대표 결과를 분류처럼 표시하므로, 알려진 분류명이 아닌 제목은 요약에서 가립니다 (`12c7176`에는 이 처리가 없었습니다). `distinct_display`는 제목과 부제가 서로 다른 항목 수이며 서로 다른 녹음 수가 아닙니다. 구역명, 식별자, 개인 검색 결과는 로컬에 보관하세요.

공식 SDK [Core](https://github.com/RoonLabs/node-roon-api), [Browse](https://github.com/RoonLabs/node-roon-api-browse), [Transport](https://github.com/RoonLabs/node-roon-api-transport)
