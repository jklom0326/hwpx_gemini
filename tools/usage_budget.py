"""Vercel 사용량 예산: 1회 사용량(측정값)과 무료 한도로 "한 달에 맛보기 몇 번"을 계산해 표로 찍는다.

무엇을 하나
  - docs/usage_measured.json(측정 원자료에서 고른 숫자)을 읽어 1회 사용량을 지표마다 낸다.
    맛보기 ① = 연결 + 계획(안) 만들기 1번 + 내려받기 1번
    넉넉한 1회 ② = 연결 + 만들기 + 읽기 + 자리 보기 + 고치기 1번 + 내려받기 2번
    실제 AI 앱(Gemini) 대화 기록과 파이썬 통제 측정이 다르면 지표마다 큰 쪽을 쓴다.
  - Hobby(무료) 한도로 지표마다 '한 달 최대 횟수', 먼저 닿는 한도, 시나리오(사람 수 × 횟수)별 사용률을 낸다.
  - .tmp/usage/billing_*.json(자기 계정 사용량, git에 안 들어감)이 있으면 '계정 남은 양 기준' 칸도 채운다.

사용(저장소 폴더에서)
  py -3 tools/usage_budget.py              표 찍기(계정 파일이 없으면 빈 계정 기준만)
  py -3 tools/usage_budget.py --refresh    .tmp/usage/metrics_*.json·runs.json에서 docs/usage_measured.json을 다시 만든다
  py -3 tools/usage_budget.py --write-doc  docs/usage_budget.md의 표 칸(표시 줄 사이)을 빈 계정 기준 표로 바꾼다
검증: py -3 tests/test_usage_budget.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEASURED = ROOT / "docs" / "usage_measured.json"
DOC = ROOT / "docs" / "usage_budget.md"
RAW = ROOT / ".tmp" / "usage"
DOC_START = "<!-- usage_budget.py --write-doc 시작 -->"
DOC_END = "<!-- usage_budget.py --write-doc 끝 -->"

CHECKED = "2026-12-07"
# Hobby(무료) 포함량: 한 달(30일) 단위, 계정(팀)의 모든 프로젝트가 나눠 쓴다.
HOBBY = {   # 지표: (한도, 단위, 출처)
    "cdn_requests": (1_000_000, "건", "https://vercel.com/docs/plans/hobby"),
    "invocations": (1_000_000, "건", "https://vercel.com/docs/functions/usage-and-pricing"),
    "cpu_hours": (4, "CPU-시간", "https://vercel.com/docs/functions/usage-and-pricing"),
    "mem_gb_hours": (360, "GB-시간", "https://vercel.com/docs/functions/usage-and-pricing"),
    "fdt_gb": (100, "GB", "https://vercel.com/docs/plans/hobby"),
    "fot_gb": (10, "GB", "https://vercel.com/docs/plans/hobby"),
    "blob_advanced": (2_000, "건", "https://vercel.com/docs/vercel-blob/usage-and-pricing"),
    "blob_simple": (10_000, "건", "https://vercel.com/docs/vercel-blob/usage-and-pricing"),
    "blob_gb_month": (1, "GB-월", "https://vercel.com/docs/vercel-blob/usage-and-pricing"),
    "blob_transfer_gb": (10, "GB", "https://vercel.com/docs/vercel-blob/usage-and-pricing"),
}
NAMES = {
    "cdn_requests": "요청(CDN Requests, 옛 Edge Requests)",
    "invocations": "함수 호출(Function Invocations)",
    "cpu_hours": "함수 CPU(Active CPU)",
    "mem_gb_hours": "함수 메모리(Provisioned Memory)",
    "fdt_gb": "나가고 들어온 데이터(Fast Data Transfer)",
    "fot_gb": "함수 데이터(Fast Origin Transfer)",
    "blob_advanced": "Blob 고급 연산(넣기·목록·TTL)",
    "blob_simple": "Blob 단순 연산(읽기)",
    "blob_gb_month": "Blob 저장(GB-월)",
    "blob_transfer_gb": "Blob 데이터 전송",
}
# Pro: 월 20달러 크레딧이 첫 단위부터 깎인다. CDN 요청 100만·데이터 1TB는 크레딧 밖 포함(가장 낮은 Flat Rate CDN 단계).
PRO_CREDIT_URL = "https://vercel.com/docs/plans/pro-plan"
PRO_INCLUDED = {"cdn_requests": 1_000_000, "fdt_gb": 1_000}
PRO_PRICE_USD = {   # iad1 단가, https://vercel.com/docs/pricing/regional-pricing/iad1 (함수 호출은 functions/usage-and-pricing)
    "invocations": 0.60 / 1e6, "cpu_hours": 0.128, "mem_gb_hours": 0.0106, "fot_gb": 0.06,
    "blob_advanced": 5.00 / 1e6, "blob_simple": 0.40 / 1e6, "blob_gb_month": 0.023, "blob_transfer_gb": 0.05,
}
# Blob 연산 수는 서버 코드(mcp_server/blob_store.py)와 문서 분류 규칙으로 센다(청구 반영이 늦어 실측 대조는 못 함).
BLOB_ADVANCED_PER_PUT = 2      # 넣기 1 + TTL 설정 1("started 60 days of TTL"마다 1)
BLOB_ADVANCED_PER_GET = 1      # 이름으로 찾기(list)
BLOB_SIMPLE_PER_GET = 1        # 비공개 blob 주소 읽기(캐시 미스로 셈)
BLOB_BYTES_PER_DOC = 9_000     # 링크 토큰 상한(download_link.MAX_TOKEN_CHARS). 실제는 1KB 안팎
BLOB_KEEP_DAYS = 1             # x-ttl-days=1
DAYS_PER_MONTH = 30
GB = 1e9
SCENARIOS = [(10, 5), (30, 5), (100, 3), (300, 1)]
TIGHT, OVER = 0.80, 1.00       # 남은 양의 80% 넘으면 빠듯, 100% 넘으면 넘침
FLOW_LABEL = {"taste": "맛보기 ①", "full": "넉넉한 1회 ②"}
BLOB_USE = {"taste": (1, 1), "full": (2, 5)}   # (보관소에 넣는 문서 수, 짧은 링크로 찾는 수)

METRIC_KEYS = ("requests", "invocations", "cpu_ms", "duration_ms", "prov_mem_mb_avg", "fdt_total_bytes",
               "fot_total_bytes")


# ---------- 측정 원자료 → docs/usage_measured.json ----------

def _rows(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["by_ua"]["summary"]


def _pick(row: dict) -> dict:
    return {k: row[k] for k in METRIC_KEYS}


def _billed_rates(path: Path) -> dict:
    """이 서버 프로젝트의 청구 사용량을 호출 1건당으로 나눈 값. 관측 지표보다 크면 이쪽을 쓴다(인스턴스 대기 시간 포함)."""
    billed = {s["product"]: s["quantity"] for s in json.loads(path.read_text(encoding="utf-8"))["services"]}
    calls = billed["functionInvocation"]
    return {"note": "vercel billing usage(이 서버 프로젝트, 이번 주기) ÷ 함수 호출 수", "invocations": round(calls, 1),
            "cpu_hours": billed["fluidCpuDuration"] / calls, "mem_gb_hours": billed["fluidDuration"] / calls}


def refresh() -> dict:
    """.tmp/usage의 지표 파일에서 필요한 줄만 골라 docs/usage_measured.json에 쓴다(계정·주소 없음)."""
    # 대화 구간에는 AI 앱 서버(브라우저가 아닌 User-Agent)와 링크를 누른 브라우저(Mozilla…)만 있다
    gemini1 = [r for r in _rows(RAW / "metrics_gemini1.json") if not r["clientUserAgent"].startswith("Mozilla")]
    gemini2 = _rows(RAW / "metrics_gemini2.json")
    runs = {r["ua"]: r for r in json.loads((RAW / "runs.json").read_text(encoding="utf-8"))}
    probe = [{"kind": runs[r["clientUserAgent"]]["kind"], **_pick(r)} for r in _rows(RAW / "metrics_probe.json")
             if r["clientUserAgent"] in runs]
    out = {
        "measured_on": CHECKED,
        "source": "vercel metrics(관측 지표) User-Agent별 합계. 운영 서버 1개, Hobby와 같은 함수 설정(메모리 2GB, iad1)",
        "gemini_session": {"note": "Gemini 웹 앱 대화 1개: 연결(여러 번 다시 연결) + compose_hwpx 1번, 내려받기 없음",
                           **_pick(gemini1[0])},
        "browser_downloads": [{"note": "짧은 링크를 브라우저로 누름 1번", **_pick(r)} for r in gemini2
                              if r["clientUserAgent"].startswith("Mozilla")],
        "gemini_session_2": [{"note": "두 번째 Gemini 대화(확인용)", **_pick(r)} for r in gemini2
                             if not r["clientUserAgent"].startswith("Mozilla")],
        "probe_runs": probe,
        "billed_per_invocation": _billed_rates(RAW / "billing_this_project.json"),
    }
    MEASURED.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


# ---------- 1회 사용량 ----------

def _units(m: dict) -> dict:
    """관측 지표 한 줄 → 과금 단위."""
    return {
        "cdn_requests": m["requests"],
        "invocations": m["invocations"],
        "cpu_hours": m["cpu_ms"] / 3.6e6,
        "mem_gb_hours": m["duration_ms"] / 3.6e6 * m["prov_mem_mb_avg"] / 1024,
        "fdt_gb": m["fdt_total_bytes"] / GB,
        "fot_gb": m["fot_total_bytes"] / GB,
    }


def _blob(flow: str) -> dict:
    puts, gets = BLOB_USE[flow]
    return {
        "blob_advanced": puts * BLOB_ADVANCED_PER_PUT + gets * BLOB_ADVANCED_PER_GET,
        "blob_simple": gets * BLOB_SIMPLE_PER_GET,
        "blob_gb_month": puts * BLOB_BYTES_PER_DOC / GB * BLOB_KEEP_DAYS / DAYS_PER_MONTH,
        "blob_transfer_gb": gets * BLOB_BYTES_PER_DOC / GB,
    }


def _max(*vectors: dict) -> dict:
    return {k: max(v[k] for v in vectors) for k in vectors[0]}


def _add(a: dict, b: dict, sign: int = 1) -> dict:
    return {k: a[k] + sign * b[k] for k in a}


def per_run(measured: dict) -> dict:
    """{'taste': {지표: 값}, 'full': ...}. 실제 대화 기반 추정과 통제 측정 중 큰 쪽."""
    probe = {kind: _max(*[_units(r) for r in measured["probe_runs"] if r["kind"] == kind]) for kind in FLOW_LABEL}
    download = _max(*[_units(r) for r in measured["browser_downloads"]])
    real_taste = _add(_units(measured["gemini_session"]), download)
    real_full = _add(real_taste, _add(probe["full"], probe["taste"], -1))   # 실제 연결 + 통제 측정의 추가 호출분
    out = {"taste": {**_max(real_taste, probe["taste"]), **_blob("taste")},
           "full": {**_max(real_full, probe["full"]), **_blob("full")}}
    billed = measured.get("billed_per_invocation")
    for run in out.values():   # 청구 기준(호출당)이 더 크면 그쪽
        for key in ("cpu_hours", "mem_gb_hours"):
            if billed:
                run[key] = max(run[key], run["invocations"] * billed[key])
    return out


# ---------- 계정 사용량(.tmp, 공개 안 함) ----------

def _load(path: Path) -> dict | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):])


def account() -> dict | None:
    """자기 계정 이번 주기 사용량(vercel billing usage --json). 없으면 None."""
    total = _load(RAW / "billing_usage_total.json")
    by_project = _load(RAW / "billing_by_project.json")
    plan = _load(RAW / "billing_overview.json")
    if not (total and by_project and plan):
        return None
    used = {s["product"]: s["quantity"] for s in total["services"]}
    sums: dict[str, float] = {}
    for group in by_project["groupBy"]["data"]:
        for s in group["services"]:
            sums[s["product"]] = sums.get(s["product"], 0) + s["quantity"]
    start = datetime.fromisoformat(total["period"]["from"].replace("Z", "+00:00"))
    fetched = datetime.fromtimestamp((RAW / "billing_usage_total.json").stat().st_mtime, timezone.utc)
    return {
        "plan": plan["plan"],
        "elapsed_days": max((fetched - start).total_seconds() / 86400, 0.1),
        "credit_remaining": total["creditBalance"]["remaining"],
        "credit_used": total["creditBalance"]["used"],
        "credit_allocated": total["creditBalance"]["allocated"],
        "used": {
            "cdn_requests": sums.get("edgeRequest", 0), "invocations": used.get("functionInvocation", 0),
            "cpu_hours": used.get("fluidCpuDuration", 0), "mem_gb_hours": used.get("fluidDuration", 0),
            "fdt_gb": sums.get("fastDataTransfer", 0), "fot_gb": used.get("fastOriginTransfer", 0),
            "blob_advanced": used.get("blobTotalAdvancedRequests", 0),
            "blob_simple": used.get("blobTotalSimpleRequests", 0),
            "blob_gb_month": used.get("blobTotalAvgSizeInBytes", 0), "blob_transfer_gb": 0,
        },
    }


def remaining(acct: dict | None) -> dict:
    """지표마다 남은 양. Pro면 CDN·데이터는 포함량에서, 나머지는 크레딧(달러)에서. 계정 파일 없으면 빈 Hobby."""
    if acct is None:
        return {k: v[0] for k, v in HOBBY.items()}
    if acct["plan"] == "pro":
        left = {k: PRO_INCLUDED[k] - acct["used"][k] for k in PRO_INCLUDED}
        left["credit_usd"] = acct["credit_remaining"]
        return left
    return {k: HOBBY[k][0] - acct["used"][k] for k in HOBBY}


def run_cost_usd(run: dict) -> float:
    return sum(run[k] * price for k, price in PRO_PRICE_USD.items())


# ---------- 계산 ----------

def max_runs(run: dict, left: dict) -> dict:
    """지표마다 남은 양으로 몇 번 되는가."""
    out = {k: (left[k] / run[k] if run[k] else float("inf")) for k in left if k in run}
    if "credit_usd" in left:
        out["credit_usd"] = left["credit_usd"] / run_cost_usd(run)
    return out


def first_limit(counts: dict) -> tuple[str, float]:
    key = min(counts, key=counts.get)
    return key, counts[key]


def judge(n_runs: int, counts: dict) -> tuple[str, dict]:
    """사용률(남은 양 대비) 지표마다, 판정(넉넉·빠듯·넘침)."""
    rates = {k: n_runs / c if c > 0 else float("inf") for k, c in counts.items()}
    worst = max(rates.values())
    verdict = "넘침" if worst > OVER else "빠듯" if worst > TIGHT else "넉넉"
    return verdict, rates


def _name(key: str) -> str:
    return "크레딧(달러, 위 지표 합)" if key == "credit_usd" else NAMES[key]


def _fmt(x: float) -> str:
    if x == float("inf"):
        return "∞"
    if x >= 100:
        return f"{x:,.0f}"
    if x >= 1:
        return f"{x:.2f}"
    return f"{x:.3g}"


def example_split(n: float) -> str:
    """N회를 '사람 × 횟수' 예 하나로(시나리오 사람 수 중 횟수가 1 이상인 가장 큰 쪽)."""
    for people in (300, 100, 30, 10):
        if n // people >= 1:
            return f"{people}명×{int(n // people)}번"
    return f"{int(n)}명×1번"


def conclusion(runs: dict, left: dict, where: str, n_measured: int) -> str:
    key, n = first_limit(max_runs(runs["taste"], left))
    return (f"측정 {n_measured}회(통제 측정 6회 + 실제 Gemini 대화 2개)·{CHECKED} 기준: {where} 맛보기 약 {n:,.0f}회 "
            f"= 예: {example_split(n)}, 먼저 닿는 한도는 {_name(key)}")


def limit_table() -> list[str]:
    lines = [f"### Hobby 한도 (확인 {CHECKED}, 계정 하나의 모든 프로젝트가 나눠 씀)", "",
             "| 지표 | 한도 | 주기 | 출처 |", "|---|---:|---|---|"]
    for k, (limit, unit, url) in HOBBY.items():
        lines.append(f"| {NAMES[k]} | {limit:,} {unit} | 월(30일) | {url} |")
    return lines + [""]


def tables(runs: dict, acct: dict | None, public: bool) -> str:
    empty = remaining(None)
    left = None if public else remaining(acct) if acct else None
    lines = limit_table() if public else []
    lines += [f"### 1회 사용량 (측정 {CHECKED})", "", "| 지표 | 맛보기 ① | 넉넉한 1회 ② | 단위 |", "|---|---:|---:|---|"]
    for k in HOBBY:
        lines.append(f"| {NAMES[k]} | {_fmt(runs['taste'][k])} | {_fmt(runs['full'][k])} | {HOBBY[k][1]} |")
    lines.append(f"| (Pro라면) 1회 비용 | ${run_cost_usd(runs['taste']):.6f} | ${run_cost_usd(runs['full']):.6f} | 달러 |")
    for flow in FLOW_LABEL:
        empty_counts = max_runs(runs[flow], empty)
        acct_counts = max_runs(runs[flow], left) if left else None
        lines += ["", f"### 한 달 최대 횟수: {FLOW_LABEL[flow]}", "",
                  "| 지표 | Hobby 한도(월) | 빈 계정 기준 | 계정 남은 양 기준 |", "|---|---:|---:|---:|"]
        for k in HOBBY:
            mine = _fmt(acct_counts[k]) if acct_counts and k in acct_counts else ("크레딧에서" if left else "-")
            lines.append(f"| {NAMES[k]} | {HOBBY[k][0]:,} {HOBBY[k][1]} | {_fmt(empty_counts[k])} | {mine} |")
        if acct_counts and "credit_usd" in acct_counts:
            lines.append(f"| {_name('credit_usd')} | - | - | {_fmt(acct_counts['credit_usd'])} |")
        key, n = first_limit(empty_counts)
        lines.append(f"\n먼저 닿는 한도(빈 Hobby 계정): **{NAMES[key]}** · 한 달 약 {n:,.0f}번")
        key, n = first_limit({k: c for k, c in empty_counts.items() if not k.startswith("blob_")})
        lines.append(f"\n짧은 링크(Blob)를 끄면(긴 링크만) 먼저 닿는 한도: **{NAMES[key]}** · 한 달 약 {n:,.0f}번")
        if acct_counts:
            key, n = first_limit(acct_counts)
            lines.append(f"\n먼저 닿는 한도(계정 남은 양): **{_name(key)}** · 이번 주기 약 {n:,.0f}번")
        lines += ["", f"### 시나리오: {FLOW_LABEL[flow]} (80% 넘으면 빠듯, 100% 넘으면 넘침)", ""]
        base = acct_counts or empty_counts
        lines += ["| 사람 × 횟수 | 합계 | 판정 | 가장 많이 쓰는 지표 사용률 | 여유(더 할 수 있는 횟수) |", "|---|---:|---|---|---:|"]
        for people, times in SCENARIOS:
            n_runs = people * times
            verdict, rates = judge(n_runs, base)
            top = max(rates, key=rates.get)
            lines.append(f"| {people}명 × {times}번 | {n_runs} | {verdict} | {_name(top)} {rates[top]:.1%} | "
                         f"{_fmt(min(base.values()) - n_runs)} |")
        lines.append(f"\n(판정 기준: {'계정 남은 양' if acct_counts else '빈 Hobby 계정'})")
    lines += ["", "### 결론", "", conclusion(runs, empty, "빈 Hobby 계정 한 달이면", 6 + 2)]
    return "\n".join(lines) + "\n"


def all_rates(runs: dict, left: dict, flow: str) -> list[str]:
    """시나리오마다 모든 지표 사용률 한 줄씩(완료 기준 3: 지표별 사용률)."""
    counts = max_runs(runs[flow], left)
    out = []
    for people, times in SCENARIOS:
        verdict, rates = judge(people * times, counts)
        parts = ", ".join(f"{k} {r:.2%}" for k, r in rates.items())
        out.append(f"  {people}명×{times}번 [{verdict}] {parts}")
    return out


def projected_left(acct: dict) -> dict:
    """다른 프로젝트가 지금 속도로 월말까지 쓴다고 보고 남을 양(Pro: CDN 요청·데이터 포함량, 크레딧)."""
    scale = DAYS_PER_MONTH / acct["elapsed_days"]
    left = {k: PRO_INCLUDED[k] - acct["used"][k] * scale for k in PRO_INCLUDED}
    left["credit_usd"] = acct["credit_allocated"] - acct["credit_used"] * scale
    return left


def account_lines(acct: dict, runs: dict) -> list[str]:
    days = acct["elapsed_days"]
    projected = acct["credit_used"] * DAYS_PER_MONTH / days
    lines = [f"계정 요금제: {acct['plan']} · 주기 {days:.1f}일 지남 · 크레딧 {acct['credit_used']:.2f}/"
             f"{acct['credit_allocated']} 달러 씀, 남음 {acct['credit_remaining']:.2f}",
             f"  지금 속도면 월말 다른 프로젝트 사용 약 {projected:.2f}달러 → 남을 크레딧 약 "
             f"{acct['credit_allocated'] - projected:.2f}달러"]
    if acct["plan"] == "pro":
        for flow in FLOW_LABEL:
            key, n = first_limit(max_runs(runs[flow], projected_left(acct)))
            lines.append(f"  월말 예상 남은 양 기준 {FLOW_LABEL[flow]}: 먼저 닿는 한도 {_name(key)} · 약 {n:,.0f}번")
        lines.append("계정 결론: " + conclusion(runs, projected_left(acct),
                                              "이번 달 남은 무료 범위(Pro 포함량·크레딧, 월말 예상)로", 6 + 2))
    return lines + [
            "  Hobby였다면 이미 넘은 지표: " + (", ".join(
                f"{k} {acct['used'][k]:.4g}/{HOBBY[k][0]}" for k in HOBBY if acct["used"][k] > HOBBY[k][0]) or "없음")]


def write_doc(text: str) -> None:
    doc = DOC.read_text(encoding="utf-8")
    head, rest = doc.split(DOC_START, 1)
    _, tail = rest.split(DOC_END, 1)
    DOC.write_text(f"{head}{DOC_START}\n{text}{DOC_END}{tail}", encoding="utf-8")


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--refresh" in argv:
        refresh()
    runs = per_run(json.loads(MEASURED.read_text(encoding="utf-8")))
    if "--write-doc" in argv:
        write_doc(tables(runs, None, public=True))
        print(f"{DOC.relative_to(ROOT)} 표 칸을 바꿨습니다.")
        return 0
    acct = account()
    print(tables(runs, acct, public=False))
    for flow in FLOW_LABEL:
        print(f"지표별 사용률(빈 Hobby 계정, {FLOW_LABEL[flow]}):")
        print("\n".join(all_rates(runs, remaining(None), flow)))
        if acct:
            print(f"지표별 사용률(계정 남은 양, {FLOW_LABEL[flow]}):")
            print("\n".join(all_rates(runs, remaining(acct), flow)))
    if acct:
        print("\n".join(account_lines(acct, runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
