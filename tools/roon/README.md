# 개발용 Mac mini에서 Roon 메타데이터 확인

이 도구는 지정한 구역의 현재 상태를 한 번 읽고 Search 계층에서 검색합니다. 결과는 로컬 터미널에 표시합니다. 음원, 재생 제어, 클라우드 전송, DB 연결은 사용하지 않습니다.

1. 개발용 Mac에서 이 브랜치를 체크아웃하고 터미널에서 실행하세요 (Node 18 이상).
   ```sh
   cd tools/roon
   npm ci --ignore-scripts
   npm test
   npm start -- "Mahler Symphony No. 2" "청음실"
   ```
2. Roon의 설정 → Extensions에서 **Listening Companion Metadata Probe**를 승인하세요. 올바른 구역 이름을 모르면 첫 실행에서 표시된 목록을 보고 구역 ID로 다시 실행하세요. 승인 상태는 이 프로세스의 메모리에만 유지합니다.
3. 검색 결과에서 Albums 등 목록의 표시 순서(1부터)를 입력하세요. 단계마다 첫 50개 항목과 목록 전체 개수가 표시됩니다. 세션 item_key, 이미지 키, 제목, 부제, 실제 추가 필드 및 호출 지연을 확인하세요. 목록 이동으로 확인할 수 없는 항목은 미확인으로 기록합니다.
4. 직접 알고 있는 음반을 재생 중인 구역과 정지된 구역에서 각각 확인하세요. 재생 화면과 three_line 필드를 대조하세요. 표시 문자열만으로 작곡가·악단·판본·녹음 연도 또는 라이브러리 소장을 확정하지 마세요.
5. Enter 또는 Ctrl+C로 종료하고 필요 시 Roon에서 승인을 해제하세요. 공유할 때에는 필드 이름·누락 여부·일치 여부·지연만 옮기세요. 구역명, 식별자, 개인 검색 결과는 로컬에 보관하세요.

공식 SDK [Core](https://github.com/RoonLabs/node-roon-api), [Browse](https://github.com/RoonLabs/node-roon-api-browse), [Transport](https://github.com/RoonLabs/node-roon-api-transport)
