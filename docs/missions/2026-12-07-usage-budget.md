# 무료(Hobby) 한도 안에서 맛보기 몇 번까지 되는지 사용량 예산
상태: 완료
부서: dev
라운드: 1/1
검수: -(숫자는 스크립트 재실행, 한도는 문서 URL로 총괄 확인)
사람 결정: 0
총괄에게: 운영 계정 기준 숫자는 공개 기록 밖(.tmp)에 따로 냄. 공개 문서는 빈 Hobby 계정 기준
갱신: 2026-12-07 22:55

## 브리프
- 요청(요지): 운영 중인 공개판 서버(Vercel Hobby) 1회 사용이 Vercel 사용량을 얼마나 쓰는지 재고, 무료 한도로 몇 명이 몇 번 써 볼 수 있는지 계산한다.
- 방법: 실제 AI 앱 대화 기록(운영 로그) + 파이썬 클라이언트 통제 측정(맛보기 ①·넉넉한 1회 ② 각 3번). 한도는 Vercel 공식 문서, 계정 사용량은 CLI 읽기 명령.
- 산출물: `docs/usage_budget.md`(일반 숫자만), `tools/usage_budget.py`(측정 원자료에서 직접 계산), 원자료 `.tmp/usage/`(공개 안 함).
- 완료 기준(고정): 1 두 꼴 1회 사용량을 지표마다 · 2 한도 표(URL·확인 날짜)·계정 사용량(못 얻으면 '못 얻음'과 보는 곳) · 3 `py -3 tools/usage_budget.py` 표·시나리오 판정(80% 빠듯, 100% 넘침) · 4 결론 한 줄 + 공유 위험 2줄 · 시험 ALL PASSED · public_check 0건 · 작성자 한 줄
- 예산: 라운드 ≤1 · 45분 · 유료 0 · 배포 0 · AI 앱 새 대화 0 · 통제 측정 문서 ≤10개

## 총괄 메모
- 2026-12-07 22:55 · 마감(close.py) hwpx_gemini 맛보기 1회(Gemini 연결+만들기+내려받기) Vercel 사용량 측정과 예산: 요청 42·함수 35·Blob 고급 3·약 $0.00008. 운영 계정 기준 숫자는 공개 기록 밖에 둠. 빈 Hobby 계정이면 Blob 고급 연산이 먼저 닿아 약 667회(공개 문서 docs/usage_budget.md) · 검사 tools/usage_budget.py 종료 0·표 총괄 재실행 · tests/run_all.py ALL PASSED(총괄 1회, 부서장 4회 중 2회 test_security 시간 초과는 전부터) · public_check 71파일 0건 · 공개 문서 계정 식별자 0 · 커밋 d13ff6a · 개입 0분 · 다시 시킨 0 · 라운드 1/1

## 라운드
- R1(22:41~22:55, 부서장 직접. 측정에 네트워크가 필요해 Codex 안 씀)
  1. 한도: 웹 읽기 보조 에이전트가 Vercel 공식 문서(Hobby·함수·Blob·한도·Pro) 확인. 페이지별 last_updated 2026-06~11.
  2. 계정 사용량: `vercel billing usage --json`(전체·프로젝트별), `billing overview --json`(요금제만 남기고 이메일·주소 지움). 쓰기 하위 명령 0.
  3. 실제 대화: `vercel metrics --data`로 Gemini 대화 2개 구간을 User-Agent별로 → 대화 1개(만들기 1번) 요청 41·호출 34·CPU 380ms, 브라우저 내려받기 1번 요청 1·CPU 40ms.
  4. 통제 측정: `.tmp/usage/probe.py`로 ①·② 각 3번(실행마다 User-Agent 따로). Blob에 남긴 문서 9개(예산 10). ① 요청 5·CPU 100~110ms, ② 요청 9·CPU 330~340ms. 세 번 값이 거의 같음.
  5. 청구 기준 보정: 같은 서버의 청구 CPU·메모리를 호출당으로 나누면 관측 지표보다 2~4배 커서 그쪽을 씀(큰 쪽 규칙).
  6. Blob 연산은 청구 반영이 늦어(측정 10분 뒤에도 그대로) 서버 코드 + 문서 분류로 셈: 넣기 = 고급 2(넣기 + TTL), 짧은 링크 찾기 = 고급 1(목록) + 단순 1.
- 코드 검사
  - 완료 기준 3: `py -3 tools/usage_budget.py` 종료 0. 지표별 최대 횟수(빈 계정 / 계정 남은 양), 먼저 닿는 한도, 시나리오 4개 × 지표별 사용률·판정.
  - 빈 Hobby 계정: 맛보기 ① 한 달 약 667번, 먼저 닿는 한도 Blob 고급 연산. 100명×3번은 45%(넉넉), ②는 100명×3번부터 넘침. 짧은 링크를 끄면 함수 CPU가 먼저 닿고 약 16,279번.
  - `tests/test_usage_budget.py` 10/10(문서 표 = 스크립트 출력 포함). `tests/run_all.py` ALL PASSED(4번 중 2번은 기존 `test_security.py`가 로컬 소켓 읽기에서 멈춤, 따로 돌리면 40/40 → 백로그 1).
  - public_check 71파일 0건. 비밀 값 글자 그대로 검색: `.tmp/usage`·`docs`·`tools`·`tests` 0개 파일.

## 결정
- 공개 문서는 빈 Hobby 계정 기준, 계정 숫자는 `.tmp/usage/account.txt`와 보고에만 · 브리프 · 되돌리기: 해당 없음
- 결론 숫자는 손으로 옮기지 않고 `--write-doc`이 표시 줄 사이를 다시 쓰고, 시험이 문서 = 출력인지 본다 · 되돌리기: 표시 줄 지우기
- 측정 원자료는 계정·주소·User-Agent를 뺀 숫자만 `docs/usage_measured.json`에 둔다(`--refresh`가 `.tmp/usage`에서 만든다) · 다른 사람도 같은 계산을 돌릴 수 있게 · 되돌리기: 파일 지우기
- 대화 구간의 AI 앱 줄은 "브라우저(Mozilla…)가 아닌 User-Agent"로 고른다 · 회사 이름 글자는 public_check 금지 낱말이라 · 되돌리기: 조건 한 줄

## 백로그
1. `tests/test_security.py`가 전체 실행에서 가끔 로컬 서버 응답을 기다리다 끊김(틀린 비밀 값 `tools/list`, `helpers.request`). 이번 변경과 무관, 기존 문제로 보임. 시간 제한·재시도 확인.
2. Blob 연산 수를 하루 뒤 청구 자료(`billing usage --breakdown daily`)로 대조해 코드 기반 셈(①=고급 3·단순 1)이 맞는지 확인.
3. 짧은 링크 찾기를 목록(list, 고급 연산) 대신 이름 주소 직접 읽기(단순 연산)로 바꾸면 맛보기 Hobby 한도가 약 667번 → 약 2,000번 가까이로 는다(서버 코드 변경이라 별도 임무).

## 회고
- ① 사용량 예산은 "실제 클라이언트 기록 + 통제 측정 + 청구 기준 호출당 값" 셋 중 큰 쪽을 쓴다. AI 앱은 말마다 다시 연결해 요청이 파이썬의 8배였고, 청구 CPU·메모리는 관측 지표의 2~4배였다.
- ② `vercel metrics --data -`에 `groupBy: ["clientUserAgent"]`를 주고 실행마다 User-Agent를 달리 붙이면 실행별 사용량이 바로 나뉜다. `vercel billing usage`는 몇 분~하루 늦게 반영되고, Blob 연산은 프로젝트에 안 붙는다(unattributed).
- ③ 브리프의 확정 전제(요금제)를 처음에 `vercel billing overview --json`으로 한 번 확인했으면 전제와 다른 점을 시작 때 알 수 있었다.
