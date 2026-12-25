# 개발용 Mac mini에서 Roon 메타데이터 확인

지정한 구역의 현재 상태를 한 번 읽고 Roon 검색 결과의 분류별 목록을 읽습니다. 결과는 로컬 터미널에만 표시합니다. 음원, 재생 제어, 클라우드 전송, DB 연결은 사용하지 않습니다.

**상태:** 합성 서버 테스트만 통과했습니다. 수정한 검색이 실제 Roon Server에서 결과를 반환하는지는 아직 미검증입니다.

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

`search` 계층에서는 `input`과 `pop_all: true`를 **한 요청**에 넣습니다. 0.1.0은 초기화 후 검색어를 따로 보냈습니다. 공개 구현 [bestimmaa/roon-mcp](https://github.com/bestimmaa/roon-mcp/blob/HEAD/src/SearchService.ts)는 나눠 보내면 "No Results"가 나온다고 기록하고 있어, 이전 말러 2번 결과의 유력한 원인입니다. 공식 [Browse 문서](https://roonlabs.github.io/node-roon-api/RoonApiBrowse.html)에는 이 조건이 적혀 있지 않습니다.

## 요약의 상태

| 상태 | 뜻 |
|---|---|
| `list` | 한 분류 이상에서 항목을 읽음. 요청한 작품과 일치한다는 뜻은 아님 |
| `no_results` | 정상 응답이나 읽을 항목이 없음 |
| `no_search_prompt` | 일반 Browse 첫 단계에서 검색 상자를 찾지 못함 |
| `incomplete` | 읽는 중 실패하여 일부만 확인 |
| `timeout` / `provider_error` / `error` | 8초 무응답 / SDK 오류 / Roon이 오류 메시지를 표시 |

## 해석의 한계

- `item_key`는 검색 세션 안에서만 쓰는 임시 값입니다. 저장하거나 음반 ID로 쓰지 마세요.
- 검색 결과에는 라이브러리와 스트리밍 항목이 섞일 수 있습니다. 결과에 있다는 사실이나 TIDAL·Library라는 경로 이름만으로 소장을 확정하지 마세요.
- 제목·부제·이미지 키로 작곡가·악단·판본·녹음 연도·녹음 세션을 확정하지 마세요.

재생 중인 구역과 정지된 구역에서 three_line 필드를 Roon 화면과 대조하세요. 공유할 때에는 마지막 요약만 옮기세요. 요약에는 직접 입력한 검색어가 들어 있습니다. 구역명, 식별자, 개인 검색 결과는 로컬에 보관하세요.

공식 SDK [Core](https://github.com/RoonLabs/node-roon-api), [Browse](https://github.com/RoonLabs/node-roon-api-browse), [Transport](https://github.com/RoonLabs/node-roon-api-transport)
