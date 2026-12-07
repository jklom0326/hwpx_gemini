# 새로 받은 사람 흉내 확인 (2026-12-07)

README "로컬 실행" 절의 명령을 빈 폴더·빈 파이썬 환경에서 적힌 그대로 따라 했다(Windows 11, PowerShell, Python 3.12).
저장소는 커밋 `e02a82a`를 `git clone`으로 받았다. 비밀 값은 기록에 적지 않는다(`<비밀 값>`).

## 따라 한 명령과 출력

| README 단계 | 명령 | 출력 요지 |
|---|---|---|
| 1 | `git clone <저장소> fresh` → `cd fresh` | 받음 |
| 2 | `py -3 -m venv .venv` | (출력 없음) |
| 2 | `.venv\Scripts\pip install -r requirements.txt` | lxml 설치(pip 새 판 안내만 나옴) |
| 3 | `.venv\Scripts\python run_local.py --new-secret` | 43자 비밀 값 한 줄 |
| 4 | `$env:HWPX_MCP_SECRET = "<비밀 값>"` → `.venv\Scripts\python run_local.py` | `켜졌습니다. AI 앱에 붙일 주소: http://127.0.0.1:8000/mcp/<비밀 값>` |
| 5 | (새 창) `.venv\Scripts\python tools\try_plan.py http://127.0.0.1:8000/mcp/<비밀 값>` | 아래 |

5단계 출력(MCP HTTP 요청: initialize → tools/call compose_hwpx → 내려받기 링크 GET → validate):

```
1. 연결: <서버 이름>   (그때 서버 이름. 공개 때 저장소 이름 hwpx_gemini로 바꿈)
2. 만들었습니다. 채울 곳: [장소]
3. 내려받음: …\fresh\한빛중 과학 탐구 발표대회 운영 계획(안).hwpx (10,775바이트)
4. validate PASS
```
종료 코드 0. 1~3단계(받기·환경·설치·비밀 값)는 25초 걸렸다.

README에 macOS·리눅스 명령을 더한 뒤(커밋 `f514f0f`) 같은 Windows 단계를 새 폴더에서 다시 따라 했다: 비밀 값 43자,
서버 켜짐, `try_plan` 종료 코드 0·`4. validate PASS`(10,775바이트), 틀린 비밀 값 주소는 `HTTP 404`로 거절.
macOS·리눅스 명령은 이 PC에서 돌려 보지 않았다(Windows만 있음).

## 받은 파일 고치기를 더한 뒤 다시 (도구 되살리기, 커밋 `132eae2`)

새 폴더에 다시 clone해 README 1~6단계를 따라 했다. 서버만 `--port 8765`로 띄웠다(README에는 없는 선택지, 결과에는 영향 없음).

| README 단계 | 명령 | 출력 요지 |
|---|---|---|
| 1~3 | clone → venv → pip → `--new-secret` | 7초, 비밀 값 43자 |
| 4 | `$env:HWPX_MCP_SECRET = "<비밀 값>"` → `run_local.py` | `켜졌습니다. …/mcp/<비밀 값>` |
| 5 | `tools\try_plan.py <주소>` | `4. validate PASS`(10,774바이트), 종료 코드 0 |
| 6 | `tools\try_edit.py <주소> "한빛중 과학 탐구 발표대회 운영 계획(안).hwpx"` | base64로 보내 `[장소]`→`시청각실` 1곳, `3. 서버 검사: validate PASS, page_guard PASS`, `4. validate PASS`, 종료 코드 0 |

틀린 비밀 값 주소는 `HTTP 404`로 거절. 고친 파일 글: `시청각실` 있음, `[장소]` 없음, 줄 수 47 → 47(양식 그대로).
단계 수: README 단계 **6개**, 사람이 치는 명령 **9개**(앞의 8개 + 받은 파일 고치기 1개)로 만들기와 고치기를 모두 했다. 막힌 곳 0.
실제 AI 앱에서 파일을 base64로 넘기는 것은 이 확인에 들지 않는다(README "어느 앱에서 무엇이 되나").

검사 고침(커밋 `da8de3f`, page_guard가 표 밖 문단 예산도 봄) 뒤 새 폴더에서 1~6단계를 다시 했다. 이번에는 4단계를 README 그대로
(기본 포트 8000) 띄웠다: 5단계 `4. validate PASS`(10,776바이트), 6단계 `validate PASS, page_guard PASS`·`4. validate PASS`,
틀린 비밀 값 `HTTP 404`. 단계 수는 같다(6단계·명령 9개).

## 1쪽 그림

받은 파일을 한컴오피스 한글 COM(`HWPFrame.HwpObject`, `Open` → `CreatePageImage` 1쪽)으로 그렸다: 1쪽, 맨 위 제목 띠에
**한빛중 과학 탐구 발표대회 운영 계획(안)**, 그 아래 `과학교육부`, Ⅰ 목 적 · Ⅱ 세부 추진 계획(1 운영 개요, 2 추진 일정 표) ·
Ⅲ 소요 예산 표(합계 420,000) · Ⅳ 기대 효과, 쪽 번호 `- 1 -`. (그림 파일은 저장소에 넣지 않았다.)

## 단계 수 (북극성 첫 측정)

- README 단계 **5개**, 사람이 치는 명령 **8개**(git clone, cd, venv, pip, 비밀 값 만들기, 비밀 값 넣기, 서버 켜기, 시험 만들기)로
  계획(안) 한 부를 받았다. 막힌 곳 0.
- 여기에 들지 않은 것: Python 설치(준비물), AI 앱 연결(로컬 주소는 같은 컴퓨터의 앱만 붙는다), 자기 Vercel 배포.

## 확인하지 못한 것

- **자기 Vercel 배포와 그 주소로 AI 앱 연결**: 이 임무는 실제 배포를 하지 않았다(사용자 계정을 쓰는 일). `vercel.json` rewrite 경로
  (`/api/mcp?r=mcp&k=…`, `/api/mcp?r=download`, `/api/mcp?r=home`)는 같은 처리기로 시험(`tests/test_server.py`·`test_security.py`)했지만,
  Vercel 화면 순서(Import → Framework `Other` → 환경 변수 → Deploy)와 실제 응답은 첫 배포 때 확인해야 한다.
- 실제 AI 앱(Claude·Gemini)이 compose_hwpx를 불러 링크를 그대로 옮기는지. 링크 길이는 예시 계획(안) 기준 약 400~1,300자다.
