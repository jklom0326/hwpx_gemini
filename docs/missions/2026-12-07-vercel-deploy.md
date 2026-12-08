# 공개판을 Vercel 새 프로젝트에 운영 배포
상태: 완료
부서: dev
라운드: 1/2
검수: -(완료 기준이 모두 명령, README 고침 없음)
사람 결정: 0
총괄에게: 배포 1회로 Ready·별칭 일치. 배포 주소에서 도구 흐름 10항목 PASS. README는 틀린 곳 없어 안 고침(화면 순서는 헤드리스라 미확인). CLI env add 기본이 Secret(화면에서 못 읽음)이라 같은 값을 Config로 덮어씀
갱신: 2026-12-07 20:52

## 브리프
- 요청(요지): 공개판 master HEAD를 사용자 Vercel의 새 프로젝트 하나에 운영 배포하고(이번 한 번, 사용자 승인), 비밀 주소로 계획(안) 만들기·읽기·자리 뽑기·고치기·검사가 배포 주소에서 실제로 되는지 확인한다. README의 배포 순서가 실제와 다른 점을 적는다.
- 방식: 헤드리스(CLI). git 없는 내보내기 폴더(`git archive HEAD` → `.tmp/vercel_deploy/`)에서 배포. Vercel Git 연결 없음, 외부 서비스 0, Hobby 무료, push 없음.
- 비밀 값: 파이썬 스크립트 안에서만 다룬다(만들기 → 환경 변수 → 연결 주소 파일 → 배포 확인). 화면·기록·커밋에 찍지 않는다.
- 완료 기준(고정): 1 `vercel_status.py <프로젝트> --paths /` 종료 0 · 2 `.tmp/deploy_check.txt` 모든 줄 PASS(`/` 200·켜져 있음, 비밀 없음·틀린 비밀 거부, try_plan 계획(안)·validate PASS, 링크 토큰으로 read·slots·edit·check PASS) · 3 비밀 값 새지 않음 0건, Git 연결 없음 · 4 README를 고쳤으면 시험 ALL PASSED·public_check 0건·작성자 한 줄·status 깨끗
- 예산: 라운드 ≤2 · 배포 호출 ≤3 · 45분 · 유료 0. 배포 설정 고침 1번까지, 서버 코드 버그는 기록하고 멈춤.

## 총괄 메모
- 2026-12-07 20:58 · 마감(close.py) 공개판을 사용자 Vercel 새 프로젝트에 운영 배포(git 없는 내보내기 폴더에서 CLI 1회, Git 연결 없음, 비밀 값은 Config 환경 변수·PC 연결 주소 파일에만). 배포 주소에서 계획(안) 만들기→읽기→자리 79개→고치기→검사 10항목 PASS. README는 틀린 곳 없음(화면 순서는 헤드리스라 미확인) · 검사 배포 상태 확인 정상(READY·별칭 일치·/ 200) · / 200·비밀 없음·틀린 비밀 GET/POST 404 · public_check 63파일 0건 · 비밀 값 누출 0건(부서장) · 총괄 재실행 · 커밋 ca465b3·7c41c1d · 개입 0분 · 다시 시킨 0 · 라운드 1/2

## 라운드
- R1(20:24~20:52, 부서장 직접): 배포 호출 1/3, 저장 전에 멈춘 시도 0.
  1. 내보내기: `git archive HEAD`(98024d6 = 브리프의 654e46c + 임무 기록 한 줄 고침, 코드 같음) → `.tmp/vercel_deploy/`(`.git` 없음).
  2. Vercel CLI 68.6: `project add`(deprecated 안내, 동작) → 내보내기 폴더에서 `link --yes --project` → link가 만든 `.env.local`(OIDC)은 읽지 않고 지우고 `.gitignore`는 HEAD 것으로 되돌림.
  3. 비밀 값: `.tmp/set_secret.py`가 `secrets.token_urlsafe(32)`로 만들어 `env add`의 stdin으로 넣고 연결 주소 파일에 씀. CLI 출력 속 비밀 값 0.
     CLI 68.6의 `env add`는 **기본이 Secret**("hidden in the dashboard and unavailable to pulls")이라, 브리프(화면에서 볼 수 있게)대로 `.tmp/set_secret_config.py`가 같은 값을 `--force --type config`로 덮어씀. `env ls` → `HWPX_MCP_SECRET · Config · Production` 한 줄. 팀 정책이 강제한 것은 아니었다.
  4. `deploy --prod --yes` 1회(20:45~20:46) → READY·production.
- 코드 검사
  - 완료 기준 1: `vercel_status.py <프로젝트> --paths /` → 상태 READY · target production · 별칭 일치 · `GET / → 200` · 판정 정상 · 종료 0.
  - 완료 기준 2: `.tmp/deploy_check.py` → `.tmp/deploy_check.txt` 10줄 모두 PASS: `/` 200·"켜져 있습니다" · 비밀 없는 `/mcp` 404 · 틀린 비밀(32자) 404 · `tools/try_plan.py` 종료 0(만들기·내려받기·validate PASS) · compose → 링크 · read_hwpx(링크) 제목 있음 · slots_hwpx(링크) 자리 79개 · edit_hwpx 한 자리(`p:20` `[장소]`→`시청각실`) validate·page_guard PASS·새 링크 · 고친 파일 내려받아 validate PASS · check_hwpx(고친 것, 원본 링크 비교) validate·page_guard·content_guard PASS.
    - 첫 실행은 내 확인 스크립트가 `slots_hwpx` 결과의 `text`를 찾다 멈춤(도구는 일부러 `preview`만 준다, 서버 문제 아님) → 스크립트만 고쳐 다시 돌림.
  - 완료 기준 3: `vercel project inspect` → `Git Repository  Not connected`, `Framework Preset  Other`.
    새지 않음: 연결 주소 파일의 비밀 값을 스크립트로 읽어 바이트로 셈 → `.tmp/deploy_check.txt` 0 · 이 임무 기록 0 · 확인 실행 출력 0 · try_plan 출력 0 · env add 출력 2개 0 · deploy 출력 0 · project inspect 출력 0 · `git log -p -5` 0 · 합계 0(ca465b3 시점).
  - public_check 63개 파일 0건, 커밋 작성자 한 줄(`hwpx-mcp-public`).
- README와 실제 비교(헤드리스라 화면은 못 누름)
  - 확인함(CLI로 같은 결과): 4단계 첫 화면 "HWPX 계획(안) MCP 서버가 켜져 있습니다." · 5단계 주소 꼴 `…/mcp/<비밀 값>`과 `try_plan.py` 확인 · Framework Preset이 Other로 잡힘 · 틀린 비밀 값 거부 · Vercel에서 링크로 읽기·자리·고치기·검사.
  - 확인 못 함: 1~3단계 화면(Fork·Import·환경 변수 칸·Deploy 단추), 4단계 "설정이 필요합니다"와 Redeploy로 고침, 비밀 값 바꾼 뒤 옛 주소·옛 링크가 막힘(배포 주소에서는 안 해 봄), Vercel 요청 본문 4.5MB 상한.
  - 다른 점: README에 틀린 문장은 찾지 못했다. 화면이 아니라 CLI로 올리면 환경 변수가 기본 Secret으로 저장돼 화면에서 값을 다시 볼 수 없다(README의 화면 순서에는 해당 없음) → 백로그 1.

## 결정
- README를 고치지 않음 · 실제와 어긋난 문장이 없고, 화면 순서는 확인하지 못해 '확인함'으로 바꿀 근거가 없다 · 되돌리기: 해당 없음
- 환경 변수 종류 Config로 덮어씀 · 브리프 "화면에서 볼 수 있게" · 되돌리기: `vercel env add HWPX_MCP_SECRET production --force --type secret`(값은 연결 주소 파일에서 stdin으로)
- 배포 커밋은 98024d6 · 654e46c 뒤 커밋은 임무 기록뿐이고 `docs/`는 `.vercelignore`로 빠짐 · 되돌리기: 해당 없음

## 백로그
1. README에 화면 대신 CLI로 올리는 길(검증된 순서: project add → link → `env add … --type config` → `deploy --prod`)을 덧붙일지. CLI 기본 Secret 함정을 같이 적는다.
2. 배포 주소에서 비밀 값 바꾸기(새 값 → Redeploy → 옛 주소·옛 링크 404) 실제 확인. 지금은 로컬 시험만.
3. 실제 AI 앱(Claude 웹 커스텀 커넥터 등)에 연결 주소를 붙여 계획(안) 한 부 받기 — README 표의 '확인하지 못한 것' 칸을 채운다.

## 회고
- ① 배포 확인은 "첫 화면 문구 + 틀린 비밀 거부 + 사용자 흐름(만들기 → 링크 → 읽기·자리·고치기·검사)"을 실제 주소에 한 스크립트로 돌리고, 비밀 값·링크는 파일에서 읽어 출력에 안 찍는다. 그 출력 파일들에서 비밀 값 수를 다시 세서 0을 증거로 둔다.
- ② Vercel CLI 68.6 `env add`는 기본이 Secret(화면에서 못 읽음·pull 안 됨)이다. 사용자가 나중에 값을 봐야 하면 `--type config`(또는 `--no-sensitive`)를 처음부터 준다. git 없는 `git archive` 폴더에서 배포하면 커밋 작성자 막힘 없이 1회로 Ready, Git 연결도 안 생긴다.
- ③ 브리프의 HEAD 해시(654e46c)가 그새 총괄 메모 커밋으로 한 칸 밀렸다(98024d6). 배포 대상은 "master HEAD"로만 적거나 '코드 같으면 최신 HEAD'라고 적어 두면 판단 한 번이 준다.
