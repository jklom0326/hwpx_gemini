# 사용량 예산: 무료(Hobby) Vercel에서 몇 명이 몇 번 써 볼 수 있나

이 서버를 자기 Vercel(Hobby, 무료)에 올려 다른 사람에게 써 보게 할 때, 한 달에 몇 번까지 무료 범위 안인지 계산한 결과다.
숫자는 2026-12-07에 운영 중인 서버 하나에서 잰 것이고, 표는 `tools/usage_budget.py`가 측정 원자료(`docs/usage_measured.json`)에서 직접 계산해 넣었다.

## 무엇을 쟀나

- **맛보기 ①**: AI 앱 연결 + 계획(안) 만들기(`compose_hwpx`) 1번 + 내려받기 1번
- **넉넉한 1회 ②**: 연결 + 만들기 + 읽기(`read_hwpx`) + 자리 보기(`slots_hwpx`) + 고치기(`edit_hwpx`) 1번 + 내려받기 2번
- 근거 세 가지. 지표마다 가장 큰 값을 쓴다.
  1. **실제 대화 기록**: Gemini 웹 앱 대화 2개의 Vercel 관측 지표. Gemini는 말 한 번마다 다시 연결해서(연결 확인 요청 여러 건) 요청 수가 파이썬보다 8배쯤 많다. 대화 하나(만들기 1번)에 요청 41건이 나왔다.
  2. **통제 측정**: 파이썬 클라이언트로 ①·②를 각 3번 돌렸다. 실행마다 User-Agent를 다르게 붙여 지표를 나눠 셌다.
  3. **청구 기준**: 같은 서버의 청구 사용량을 함수 호출 1건당으로 나눈 CPU·메모리. 관측 지표보다 2~4배 크다(인스턴스가 떠 있는 시간까지 청구되기 때문). 그래서 CPU·메모리는 이 값을 쓴다.
- Blob(짧은 링크 보관소) 연산은 Vercel 청구에 늦게 반영돼서 서버 코드로 셌다. 문서 하나 넣기 = 고급 연산 2건(넣기 + 하루 TTL 설정), 짧은 링크 한 번 찾기 = 고급 1건(목록) + 단순 1건(읽기).

## 표 (빈 Hobby 계정 기준)

'계정 남은 양 기준' 칸은 비어 있다(`-`). 자기 계정 청구 자료(`vercel billing usage --json`)를 `.tmp/usage/`에 두고 `py -3 tools/usage_budget.py`를 돌리면 화면에만 채워진다. 같은 계정에 다른 프로젝트가 있으면 그 사용량만큼 횟수가 줄어든다.

<!-- usage_budget.py --write-doc 시작 -->
### Hobby 한도 (확인 2026-12-07, 계정 하나의 모든 프로젝트가 나눠 씀)

| 지표 | 한도 | 주기 | 출처 |
|---|---:|---|---|
| 요청(CDN Requests, 옛 Edge Requests) | 1,000,000 건 | 월(30일) | https://vercel.com/docs/plans/hobby |
| 함수 호출(Function Invocations) | 1,000,000 건 | 월(30일) | https://vercel.com/docs/functions/usage-and-pricing |
| 함수 CPU(Active CPU) | 4 CPU-시간 | 월(30일) | https://vercel.com/docs/functions/usage-and-pricing |
| 함수 메모리(Provisioned Memory) | 360 GB-시간 | 월(30일) | https://vercel.com/docs/functions/usage-and-pricing |
| 나가고 들어온 데이터(Fast Data Transfer) | 100 GB | 월(30일) | https://vercel.com/docs/plans/hobby |
| 함수 데이터(Fast Origin Transfer) | 10 GB | 월(30일) | https://vercel.com/docs/plans/hobby |
| Blob 고급 연산(넣기·목록·TTL) | 2,000 건 | 월(30일) | https://vercel.com/docs/vercel-blob/usage-and-pricing |
| Blob 단순 연산(읽기) | 10,000 건 | 월(30일) | https://vercel.com/docs/vercel-blob/usage-and-pricing |
| Blob 저장(GB-월) | 1 GB-월 | 월(30일) | https://vercel.com/docs/vercel-blob/usage-and-pricing |
| Blob 데이터 전송 | 10 GB | 월(30일) | https://vercel.com/docs/vercel-blob/usage-and-pricing |

### 1회 사용량 (측정 2026-12-07)

| 지표 | 맛보기 ① | 넉넉한 1회 ② | 단위 |
|---|---:|---:|---|
| 요청(CDN Requests, 옛 Edge Requests) | 42.00 | 46.00 | 건 |
| 함수 호출(Function Invocations) | 35.00 | 39.00 | 건 |
| 함수 CPU(Active CPU) | 0.000246 | 0.000274 | CPU-시간 |
| 함수 메모리(Provisioned Memory) | 0.000856 | 0.000954 | GB-시간 |
| 나가고 들어온 데이터(Fast Data Transfer) | 9.48e-05 | 0.000128 | GB |
| 함수 데이터(Fast Origin Transfer) | 5.61e-05 | 7.34e-05 | GB |
| Blob 고급 연산(넣기·목록·TTL) | 3.00 | 9.00 | 건 |
| Blob 단순 연산(읽기) | 1.00 | 5.00 | 건 |
| Blob 저장(GB-월) | 3e-07 | 6e-07 | GB-월 |
| Blob 데이터 전송 | 9e-06 | 4.5e-05 | GB |
| (Pro라면) 1회 비용 | $0.000081 | $0.000122 | 달러 |

### 한 달 최대 횟수: 맛보기 ①

| 지표 | Hobby 한도(월) | 빈 계정 기준 | 계정 남은 양 기준 |
|---|---:|---:|---:|
| 요청(CDN Requests, 옛 Edge Requests) | 1,000,000 건 | 23,810 | - |
| 함수 호출(Function Invocations) | 1,000,000 건 | 28,571 | - |
| 함수 CPU(Active CPU) | 4 CPU-시간 | 16,279 | - |
| 함수 메모리(Provisioned Memory) | 360 GB-시간 | 420,630 | - |
| 나가고 들어온 데이터(Fast Data Transfer) | 100 GB | 1,055,320 | - |
| 함수 데이터(Fast Origin Transfer) | 10 GB | 178,190 | - |
| Blob 고급 연산(넣기·목록·TTL) | 2,000 건 | 667 | - |
| Blob 단순 연산(읽기) | 10,000 건 | 10,000 | - |
| Blob 저장(GB-월) | 1 GB-월 | 3,333,333 | - |
| Blob 데이터 전송 | 10 GB | 1,111,111 | - |

먼저 닿는 한도(빈 Hobby 계정): **Blob 고급 연산(넣기·목록·TTL)** · 한 달 약 667번

짧은 링크(Blob)를 끄면(긴 링크만) 먼저 닿는 한도: **함수 CPU(Active CPU)** · 한 달 약 16,279번

### 시나리오: 맛보기 ① (80% 넘으면 빠듯, 100% 넘으면 넘침)

| 사람 × 횟수 | 합계 | 판정 | 가장 많이 쓰는 지표 사용률 | 여유(더 할 수 있는 횟수) |
|---|---:|---|---|---:|
| 10명 × 5번 | 50 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 7.5% | 617 |
| 30명 × 5번 | 150 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 22.5% | 517 |
| 100명 × 3번 | 300 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 45.0% | 367 |
| 300명 × 1번 | 300 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 45.0% | 367 |

(판정 기준: 빈 Hobby 계정)

### 한 달 최대 횟수: 넉넉한 1회 ②

| 지표 | Hobby 한도(월) | 빈 계정 기준 | 계정 남은 양 기준 |
|---|---:|---:|---:|
| 요청(CDN Requests, 옛 Edge Requests) | 1,000,000 건 | 21,739 | - |
| 함수 호출(Function Invocations) | 1,000,000 건 | 25,641 | - |
| 함수 CPU(Active CPU) | 4 CPU-시간 | 14,610 | - |
| 함수 메모리(Provisioned Memory) | 360 GB-시간 | 377,488 | - |
| 나가고 들어온 데이터(Fast Data Transfer) | 100 GB | 782,044 | - |
| 함수 데이터(Fast Origin Transfer) | 10 GB | 136,205 | - |
| Blob 고급 연산(넣기·목록·TTL) | 2,000 건 | 222 | - |
| Blob 단순 연산(읽기) | 10,000 건 | 2,000 | - |
| Blob 저장(GB-월) | 1 GB-월 | 1,666,667 | - |
| Blob 데이터 전송 | 10 GB | 222,222 | - |

먼저 닿는 한도(빈 Hobby 계정): **Blob 고급 연산(넣기·목록·TTL)** · 한 달 약 222번

짧은 링크(Blob)를 끄면(긴 링크만) 먼저 닿는 한도: **함수 CPU(Active CPU)** · 한 달 약 14,610번

### 시나리오: 넉넉한 1회 ② (80% 넘으면 빠듯, 100% 넘으면 넘침)

| 사람 × 횟수 | 합계 | 판정 | 가장 많이 쓰는 지표 사용률 | 여유(더 할 수 있는 횟수) |
|---|---:|---|---|---:|
| 10명 × 5번 | 50 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 22.5% | 172 |
| 30명 × 5번 | 150 | 넉넉 | Blob 고급 연산(넣기·목록·TTL) 67.5% | 72.22 |
| 100명 × 3번 | 300 | 넘침 | Blob 고급 연산(넣기·목록·TTL) 135.0% | -77.8 |
| 300명 × 1번 | 300 | 넘침 | Blob 고급 연산(넣기·목록·TTL) 135.0% | -77.8 |

(판정 기준: 빈 Hobby 계정)

### 결론

측정 8회(통제 측정 6회 + 실제 Gemini 대화 2개)·2026-12-07 기준: 빈 Hobby 계정 한 달이면 맛보기 약 667회 = 예: 300명×2번, 먼저 닿는 한도는 Blob 고급 연산(넣기·목록·TTL)
<!-- usage_budget.py --write-doc 끝 -->

## 한 번에 몇 명까지: 순간 한도

| 한도 | 값 | 출처 |
|---|---|---|
| 함수 한 번 실행 시간 | 이 저장소 `vercel.json` 30초(Hobby 최대 300초). 계획(안) 만들기는 1초 안팎 | https://vercel.com/docs/functions/limitations |
| 요청·응답 크기 | 4.5MB(넘으면 413). 계획(안) 한 부는 약 12KB | https://vercel.com/docs/functions/limitations |
| 동시 실행 | 수에 정해진 한도 없음(수요에 따라 늘어남). 지역은 하나(기본 iad1, 미국 동부) | https://vercel.com/docs/functions/limitations |
| Blob 연산 속도 | 고급 900건/분(한도 표 페이지는 1,500건/60초로 다름), 단순 1,200건/분. 맛보기 1번이 고급 3건이라 1분에 약 300번까지 | https://vercel.com/docs/vercel-blob/usage-and-pricing |

교실 한 반(30명)이 같은 1분 안에 동시에 만들어도 순간 한도에는 닿지 않는다. 한국에서 미국 동부 지역까지 오가는 시간이 요청마다 더해진다.

## 한도를 넘으면

- Hobby는 넘은 기능을 대부분 30일 뒤에야 다시 쓸 수 있다. 계정(팀)이 멈추면 **그 계정의 모든 배포**가 `503 DEPLOYMENT_PAUSED`가 되고, 저절로 풀리지 않는다(지원팀 문의나 Pro 전환). https://vercel.com/docs/plans/hobby · https://vercel.com/docs/limits/fair-use-guidelines
- Blob 한도를 넘으면 돈은 나가지 않지만 30일 동안 Blob을 못 쓴다. https://vercel.com/docs/vercel-blob/usage-and-pricing 그때 이 서버는 새 문서에 짧은 링크 대신 긴 링크를 준다(`download_link.make_url`). 이미 준 짧은 링크는 열리지 않는다.
- 한도는 프로젝트별이 아니라 **계정 하나가 모든 프로젝트와 나눠 쓴다**. 같은 계정에 다른 서버가 있으면 위 표의 횟수가 그만큼 줄어든다. 사용량은 Vercel 화면 Settings → Billing(또는 Usage)에서 본다.
- Pro 요금제는 월 20달러 크레딧에서 깎이고(맛보기 1번에 1만 분의 1달러쯤), 다 쓰면 그 뒤부터 돈이 나간다. 위 표의 '(Pro라면) 1회 비용' 줄을 본다. https://vercel.com/docs/plans/pro-plan

## 여러 사람에게 나눠 줄 때의 위험

- 연결 주소(비밀 값이 든 주소) 하나를 여러 사람이 나눠 쓰면 **한 사람만 끊을 수 없다**. 누가 얼마나 쓰는지도 나눠 볼 수 없다.
- 비밀 값을 바꾸면(`HWPX_MCP_SECRET` → Redeploy) **모든 사람이 한꺼번에 끊기고** 옛 내려받기 링크도 막힌다. 새 주소를 다시 나눠 줘야 한다.

## 다시 재는 법

```bash
py -3 tools/usage_budget.py              # 표 찍기
py -3 tools/usage_budget.py --write-doc  # 이 문서의 표 칸을 다시 만든다
py -3 tests/test_usage_budget.py         # 계산 시험(이 문서 표가 스크립트 출력과 같은지 포함)
```

자기 서버로 다시 재려면 `vercel metrics`(관측 지표)로 시간 구간의 요청·호출·CPU·데이터를 User-Agent별로 받아 `docs/usage_measured.json` 꼴로 바꾸고, 한도가 바뀌었으면 스크립트 맨 위 `HOBBY` 상수를 고친다.
