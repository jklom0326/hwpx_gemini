# HWPX 계획(안) MCP

AI에게 말로 부탁하면 **한글(HWPX) 계획(안) 파일**을 만들어 주고, 받은 한글 파일을 **읽고·양식 그대로 고치고·검사**하는 작은 서버입니다.
"○○ 운영 계획서 한글 파일로 만들어 줘"라고 하면, AI가 이 서버를 불러 장 제목(Ⅰ 목 적)·글머리표(❍ - ·)·표·쪽 번호가 갖춰진
`.hwpx` 파일을 만들고 내려받기 링크를 줍니다. 한컴오피스 한글에서 바로 열립니다.

- 누구나 받아서 **자기 컴퓨터**나 **자기 Vercel**(무료 웹 서버)에 올려 혼자 씁니다. 회원 가입·로그인이 없습니다.
- 대신 내가 정한 **비밀 값** 하나가 있어야 쓸 수 있습니다(아래 "비밀 값 관리").
- 새로 만드는 문서는 계획(안) 한 종류입니다. 이미 있는 한글 파일은 글 읽기·고칠 자리 보기·양식 그대로 고치기·검사를 할 수 있습니다
  (아래 "받은 한글 파일 읽기·고치기·검사"). 파일을 서버에 넣는 길과 그 한계도 거기 있습니다.
- 파일을 어디에도 저장하지 않습니다. 문서 내용은 암호화되어 내려받기 링크 안에 들어 있고, 링크를 열 때 다시 만들어집니다(링크는 1일 동안 열림).
- [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill)을 바탕으로 만들었습니다(아래 "출처").

## 준비물

| 무엇 | 언제 | 어디서 |
|---|---|---|
| Python 3.11 이상 | 로컬 실행 | [python.org](https://www.python.org/downloads/) (Windows는 설치 첫 화면에서 "Add python.exe to PATH" 체크) |
| 이 저장소 | 늘 | 아래 1단계(git) 또는 GitHub 화면의 **Code → Download ZIP** 뒤 압축 풀기 |
| GitHub·Vercel 계정(무료) | 자기 Vercel에 배포할 때 | [github.com](https://github.com), [vercel.com](https://vercel.com) |
| MCP를 붙일 수 있는 AI 앱 | 쓸 때 | 아래 "AI 앱에 연결" |
| 한컴오피스 한글(또는 HWPX를 여는 프로그램) | 결과 보기 | |

## 로컬 실행 (내 컴퓨터에서)

명령은 **Windows PowerShell** 기준이고, 단계마다 아래에 **macOS·리눅스(터미널)** 명령을 따로 적었습니다.

1. 저장소를 받고 그 폴더로 들어갑니다(ZIP으로 받았으면 압축 푼 폴더에서 PowerShell이나 터미널을 엽니다).
   ```powershell
   git clone https://github.com/raphysicst-create/hwpx_gemini.git hwpx_gemini
   cd hwpx_gemini
   ```
   macOS·리눅스: 같은 두 줄을 터미널에서 칩니다.
2. 이 폴더 전용 파이썬 환경을 만들고 필요한 것(lxml 하나)을 설치합니다.
   ```powershell
   py -3 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
   macOS·리눅스: `python3 -m venv .venv` → `.venv/bin/pip install -r requirements.txt`
3. 비밀 값을 하나 만들고, 나온 글자를 복사해 둡니다(남에게 보여 주지 않습니다).
   ```powershell
   .venv\Scripts\python run_local.py --new-secret
   ```
   macOS·리눅스: `.venv/bin/python run_local.py --new-secret`
4. 비밀 값을 이 창에 넣고 서버를 켭니다. `<비밀 값>` 자리에 3단계 값을 붙여 넣습니다.
   ```powershell
   $env:HWPX_MCP_SECRET = "<비밀 값>"
   .venv\Scripts\python run_local.py
   ```
   macOS·리눅스: `export HWPX_MCP_SECRET="<비밀 값>"` → `.venv/bin/python run_local.py`

   `켜졌습니다. AI 앱에 붙일 주소: http://127.0.0.1:8000/mcp/...`가 보이면 됩니다. 이 창은 켜 둡니다(끄기: Ctrl+C).
   비밀 값이 없거나 32자보다 짧으면 서버가 켜지지 않습니다.
5. (확인) **새 PowerShell(터미널) 창**을 열어 같은 폴더로 간 뒤, 4단계에 나온 주소로 예시 계획(안)을 하나 만들어 봅니다.
   ```powershell
   .venv\Scripts\python tools\try_plan.py http://127.0.0.1:8000/mcp/<비밀 값>
   ```
   macOS·리눅스: `.venv/bin/python tools/try_plan.py http://127.0.0.1:8000/mcp/<비밀 값>`
   `4. validate PASS`가 나오고 폴더에 `한빛중 과학 탐구 발표대회 운영 계획(안).hwpx`가 생깁니다. 한글로 열어 보세요.
6. (확인) 받은 파일을 양식 그대로 고쳐 봅니다. 5단계 파일을 base64로 보내 `[장소]`를 `시청각실`로 바꾸고 돌려받습니다.
   ```powershell
   .venv\Scripts\python tools\try_edit.py http://127.0.0.1:8000/mcp/<비밀 값> "한빛중 과학 탐구 발표대회 운영 계획(안).hwpx"
   ```
   macOS·리눅스: `.venv/bin/python tools/try_edit.py http://127.0.0.1:8000/mcp/<비밀 값> "한빛중 과학 탐구 발표대회 운영 계획(안).hwpx"`
   `4. validate PASS`가 나오고 `… (고침).hwpx`가 생깁니다. 내 파일로 해 보려면 파일 이름 뒤에 `"옛 글" "새 글"`을 붙입니다.

로컬 서버는 **같은 컴퓨터의 앱**(Claude Code, Gemini CLI 등)만 붙일 수 있습니다. 웹에서 쓰는 채팅 앱(claude.ai 등)은
인터넷 주소가 필요하니 아래처럼 Vercel에 올립니다.

## 자기 Vercel에 배포

Vercel 무료(Hobby) 요금제는 개인·비영리 용도입니다. 돈이 드는 설정은 필요 없습니다.

1. GitHub에서 이 저장소 화면 오른쪽 위 **Fork**를 눌러 내 계정으로 복사합니다.
2. [vercel.com](https://vercel.com)에 GitHub 계정으로 들어가 **Add New… → Project**를 누르고, 1단계에서 만든 저장소의 **Import**를 누릅니다.
3. 설정 화면에서
   - **Framework Preset**: `Other`
   - **Environment Variables**: Key `HWPX_MCP_SECRET`, Value = 비밀 값(로컬 3단계 명령으로 새로 하나 만드는 것을 권합니다) → **Add**
   - **Deploy**를 누릅니다.
4. 배포가 끝나면 나오는 주소(예: `https://내프로젝트.vercel.app`)를 브라우저로 엽니다.
   `HWPX 계획(안) MCP 서버가 켜져 있습니다.`가 보이면 됩니다. `설정이 필요합니다`가 보이면 3단계의 비밀 값을 확인하고
   **Deployments → 맨 위 배포의 ⋯ → Redeploy**를 누릅니다(환경 변수는 다시 배포해야 반영됩니다).
5. AI 앱에 붙일 주소는 `https://내프로젝트.vercel.app/mcp/<비밀 값>`입니다.
   확인(로컬 실행 1~2단계를 해 둔 폴더에서): `.venv\Scripts\python tools\try_plan.py https://내프로젝트.vercel.app/mcp/<비밀 값>`
   (macOS·리눅스: `.venv/bin/python tools/try_plan.py https://내프로젝트.vercel.app/mcp/<비밀 값>`)

## AI 앱에 연결

어느 앱이든 **"MCP 서버 주소(Streamable HTTP)" 하나**만 넣으면 됩니다. 주소는 `…/mcp/<비밀 값>` 꼴입니다.
메뉴 이름은 앱이 바뀌면서 달라질 수 있습니다.

- **Claude(웹·데스크톱 앱)**: 설정 → 커넥터 → 커스텀 커넥터 추가 → 이름(예: 한글 계획서)과 Vercel 주소를 넣고 추가.
  고급 설정(클라이언트 ID·비밀) 칸은 비워 둡니다. 대화창의 도구 메뉴에서 이 커넥터를 켭니다.
- **Claude Code**(터미널): `claude mcp add --transport http hwpx-plan <주소>`
- **Gemini CLI**: `~/.gemini/settings.json`에
  ```json
  { "mcpServers": { "hwpx-plan": { "httpUrl": "<주소>" } } }
  ```
- 그 밖의 앱: "원격 MCP 서버 추가" 같은 메뉴에 주소를 넣습니다. 인증 방식을 고르라면 "없음"을 고릅니다.

## 받은 한글 파일 읽기·고치기·검사

도구는 다섯 개입니다. 원작 hwpxskill 스크립트가 하던 일을 그대로 부릅니다(무엇이 어디로 갔는지는 [docs/tool_parity.md](docs/tool_parity.md)).

| 도구 | 하는 일 |
|---|---|
| `compose_hwpx` | 계획(안) 새로 만들기 |
| `read_hwpx` | 글 뽑기(plain·markdown), 구조 보기(structure: 글꼴·글자/문단 모양·쪽·표) |
| `slots_hwpx` | 양식을 그대로 두고 고칠 수 있는 자리(문단 `p:12`, 표 칸 `cell:0:2:1`)와 자리마다 글자 예산 |
| `edit_hwpx` | 자리 글 바꾸기(`slot_values`)·글 바꾸기(`replacements`) → 구조 검사(validate)·원본과 쪽 모양 비교(page_guard) |
| `check_hwpx` | 구조 검사, 원본과 비교, 금지·필수 낱말과 자리표시(○○ 등), 골라 쓰는 문서 문체 검사(`gonmun_lint`) |

**파일을 넣는 길은 셋**이고, 도구마다 하나만 씁니다. 서버는 어떤 길이든 파일을 저장하지 않습니다.

1. `hwpx_base64`: 파일 전체를 base64 글자로 바꿔 도구 입력에 넣습니다(3MB까지). AI가 파일의 실제 바이트를 읽어
   base64로 적을 수 있어야 합니다. 예시 계획(안) 한 부(약 11KB)가 base64로 약 14,000자입니다.
2. `hwpx_link`: 이 서버가 준 내려받기 링크(`download_url`)를 그대로 넣습니다. 서버가 링크 속 만드는 법으로 문서를 다시 만들어 씁니다.
   `compose_hwpx`로 만든 문서를 이어서 고칠 때 가장 쉬운 길입니다. 다른 서버의 링크나 고친 링크는 거절합니다.
3. `hwpx_path`: **내 컴퓨터에서 켠 서버만**. 서버를 켤 때 폴더 하나를 정하면 그 폴더 안 파일 경로를 넣을 수 있습니다(읽기만 하고
   그 폴더에 쓰지 않습니다. 폴더 밖·`..`·바로 가기를 거치는 경로는 거절, Vercel에서는 늘 꺼짐).
   ```powershell
   .venv\Scripts\python run_local.py --files-dir C:\hwpx-files
   ```
   macOS·리눅스: `.venv/bin/python run_local.py --files-dir ~/hwpx-files`

**고친 결과를 받는 법**: 링크나 폴더 경로로 넣은 파일을 고치면 새 `download_url`을 줍니다(링크를 열 때 원본에 고치기를 다시 해서
만듭니다. 한 링크에 고치기 20번까지). base64로 넣은 파일은 서버에 남지 않아 링크로 다시 만들 수 없으므로, 고친 결과를
**`hwpx_base64`로만** 줍니다. AI가 그 글자를 파일로 저장할 수 있어야 받을 수 있습니다. 폴더 경로로 넣은 파일의 링크는 같은 컴퓨터의
서버에서, 원본 파일이 그대로일 때만 열립니다(원본이 바뀌면 거절).

**어느 앱에서 무엇이 되나**(이 저장소에서 확인한 만큼만 적습니다)

| | 확인한 것 | 확인하지 못한 것 |
|---|---|---|
| 도구 자체 | 세 길 모두 만들기 → 읽기·자리 → 한 자리 고치기 → validate PASS·page_guard PASS → 검사 흐름을 HTTP로 시험(`tests/test_file_tools.py`) | |
| Claude(웹·데스크톱), Gemini, ChatGPT 같은 채팅 앱 | | 대화에 올린 한글 파일을 AI가 base64로 바꿔 도구에 넣을 수 있는지, 받은 `hwpx_base64`를 파일로 내려 주는지. 확인 전까지는 `compose_hwpx`로 만든 문서를 `hwpx_link`로 고치는 길만 권합니다 |
| Claude Code, Gemini CLI 같은 터미널 앱 | | 실제 앱으로 붙여 보지 않았습니다. 로컬 서버라면 `--files-dir` 폴더에 파일을 두고 `hwpx_path`를 쓰는 길이 base64보다 짧습니다 |

## 이렇게 말해 보세요

- "한빛중 과학 탐구 발표대회 운영 계획서 한글 파일로 만들어 줘. 3월 25일 목요일 오후 2시, 팀당 3명, 예산은 부상 10만 원·다과 32만 원."
- "동아리 독서 캠프 계획(안)을 hwpx로 만들어 줘. 목적, 운영 개요, 일정표, 예산, 기대 효과 순서로."

AI가 링크를 주면 눌러서 내려받습니다. 말하지 않은 날짜·장소는 `[장소]`처럼 빈칸으로 남습니다.
고칠 곳이 있으면 "장소는 시청각실로 바꿔서 다시 만들어 줘"라고 하면 새 파일을 만듭니다.
양식을 그대로 두고 몇 군데만 바꾸려면 "방금 만든 파일에서 '[장소]'를 '시청각실'로 바꿔 줘"처럼 말하면 AI가 `edit_hwpx`에 링크를 넣어 고칩니다.

## 비밀 값 관리

- 비밀 값이 든 주소(`…/mcp/<비밀 값>`)는 **비밀번호와 같습니다.** 이 주소를 아는 사람은 누구나 내 서버로 문서를 만들 수 있습니다.
  화면 공유·캡처·공개 글에 주소가 나오지 않게 하세요.
- 비밀 값을 **주소 안에** 두는 이유: 채팅 앱의 커스텀 커넥터는 주소 칸 하나만 받는 경우가 많아 `Authorization: Bearer` 머리글을
  넣을 수 없습니다. 주소 속 값은 어느 앱에나 붙습니다.
- 비밀 값은 영문·숫자·`-`·`_`로 32자 이상이어야 합니다. 없거나 짧으면 로컬 서버는 켜지지 않고, Vercel에서는 모든 요청을 거부합니다.
- 새었거나 바꾸고 싶으면: 새 값을 만들고(로컬 3단계 명령) → Vercel **Settings → Environment Variables**에서 `HWPX_MCP_SECRET`를 고치고
  → **Redeploy** → AI 앱의 주소도 새 값으로 바꿉니다. 옛 주소와 그동안 나간 내려받기 링크는 모두 그 자리에서 막힙니다.
- 비밀 값을 파일에 적어 GitHub에 올리지 마세요(`.env`로 시작하는 파일은 `.gitignore`로 막혀 있습니다).
- 내려받기 링크는 비밀 값 없이 열립니다(링크 자체가 열쇠, 1일). 링크를 남에게 주면 그 사람도 그 문서를 받을 수 있습니다.
- Vercel 요청 기록(Logs)에는 주소가 남을 수 있습니다. Vercel 계정은 나만 쓰도록 지켜 주세요.

## 알아 둘 것

- 내려받기 링크는 문서 내용을 품고 있어 깁니다. AI가 링크를 옮겨 적다 틀리면 "링크가 만료되었거나 올바르지 않습니다"가 나옵니다.
  그때는 "같은 내용으로 다시 만들어 줘"라고 하면 됩니다.
- 아주 긴 문서는 링크에 담기지 않아 거절됩니다(두 문서로 나눠 만드세요). 블록 400개, 문단 하나 5,000자까지입니다.
- 서버는 받은 문서 내용을 로그에 남기지 않습니다(도구 이름·걸린 시간·성공 여부만).
- 받는 파일은 3MB까지입니다. 압축을 푼 크기·항목 수·압축률이 지나치거나, XML에 DTD/ENTITY가 있거나 UTF-8이 아니면 거절합니다.
- `check_hwpx`의 낱말·자리표시·문체 검사는 글 전체가 500,000자를 넘으면 하지 않고 `NOT_RUN`(통과가 아님)으로 알립니다.
- 로컬 서버는 요청 하나에 9MB까지 받습니다. Vercel은 함수 요청 본문을 4.5MB로 제한한다고 안내하므로(Vercel 문서 기준, 이 저장소에서
  재 보지 않음), Vercel에서는 base64 파일 하나가 약 3MB, `check_hwpx`에 base64 파일 두 개를 넣으면 둘을 합쳐 약 3MB까지입니다.

## 시험 (고친 뒤 확인)

```powershell
.venv\Scripts\python tests\run_all.py
```
macOS·리눅스: `.venv/bin/python tests/run_all.py`
`ALL PASSED`가 나오면 됩니다. 계획(안) 만들기·HWPX 구조 검사(validate PASS), 받은 파일 읽기·고치기·검사 흐름(세 입력 길),
MCP 요청 흐름, 비밀 값·내려받기 링크 보안, 새 입력 길 남용(큰 파일·압축 폭탄·XML 폭탄·경로 탈출·다른 서버 링크) 거부를 봅니다.
공개 저장소에 올리기 전에는 `.venv\Scripts\python tools\public_check.py`(macOS·리눅스: `.venv/bin/python tools/public_check.py`)로 비밀·개인정보 꼴 문자열이 없는지 봅니다.

## 파일 구성

| 경로 | 하는 일 |
|---|---|
| `run_local.py` | 로컬 서버 켜기, 비밀 값 만들기 |
| `api/mcp.py`, `vercel.json` | Vercel 입구와 설정 |
| `mcp_server/protocol.py` | MCP 요청 처리(경로·비밀 값 확인·내려받기) |
| `mcp_server/auth.py` | 비밀 값 확인 |
| `mcp_server/download_link.py` | 암호화된 내려받기 링크 |
| `mcp_server/tools.py`, `tool_schemas.py` | `compose_hwpx` 도구, 도구 목록 |
| `mcp_server/file_tools.py` | `read_hwpx`·`slots_hwpx`·`edit_hwpx`·`check_hwpx`, 링크로 다시 만들기 |
| `mcp_server/inputs.py`, `xml_safety.py` | 파일 넣는 세 길, zip·XML 안전 검사 |
| `mcp_server/compose.py`, `hwpx_styles.py`, `fixups.py` | 계획(안) 모양 엔진, 서식표, 날짜·요일 표기 바로잡기 |
| `scripts/` | HWPX 묶기·글 뽑기·구조 분석·자리 뽑기·고치기·검사(hwpxskill에서 옴) |
| `templates/base/` | 빈 HWPX 바탕(hwpxskill에서 옴) |
| `tests/`, `tools/` | 시험, 시험용 도구·공개 전 검사 |

## 출처

이 저장소는 [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill)의 HWPX 스크립트와 바탕 서식을 가져와 고쳐 썼고,
그 위에 MCP 서버와 계획(안) 모양 엔진을 새로 붙였습니다. 파일마다 어디서 왔는지는 [SOURCES.md](SOURCES.md)에 있습니다.
라이선스는 원작자와 확인한 뒤 적습니다.
