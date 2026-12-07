"""검사가 원작과 같은 결과를 내고(원작 대비 0개 차이), 긴 줄에서도 빨리 끝나며, 표 밖 문단 예산을 보는가.

- 원작 대조: 무작위 줄(검사 규칙에 걸리는 조각을 섞음)과 예시 문서 글에서 checks.scan_text·lint_text의 결과가
  원작 content_guard.scan_text·gonmun_lint.lint_text와 한 개도 다르지 않다.
- 검수 반례(R1 자르기, R2 창 경계): 긴 문단 끝·2,000자 넘는 자리표시·경계에 걸친 문체 오류를 원작처럼 찾는다.
- 시간: 입력 상한(50만 자) 한 줄 최악 꼴에서 낱말·자리표시·문체 검사가 각각 MAX_SECONDS(이 프로세스의 CPU 시간) 안에 끝난다.
- page_guard: 표 밖 문단을 예산보다 길게 고치면 FAIL(원작 되살림).
사용: python tests/test_checks.py
"""

from helpers import call, check, finish, start_server

import random  # noqa: E402
import time  # noqa: E402

from mcp_server import checks  # noqa: E402
from plan_samples import SAMPLES  # noqa: E402

import content_guard  # noqa: E402
import gonmun_lint  # noqa: E402

WORD = "금지낱말"
MAX_SECONDS = 2.0
PIECES = ["{{", "}}", "}", "{", "<<", ">>", ">", "<", "x", "가", " ", "  ", "1", "12", "천", "원", "9천원", " 천 원",
          "2025.", "2025. 1. 6.", ". 0", "05.", "'25. 3", "오전 9시", "24시", "1 :30", "13: 20", "금 1", "붙임:",
          "~", "∼", "까지", "AB(가", "MOU (", "a :b", "a:b", "○○", "TODO", "TBD", "...", ". . .", WORD, "\n"]


def original_scan(text: str) -> list:
    return [f.__dict__ for f in content_guard.scan_text(text, forbid=[WORD], forbid_regex=[], require=[WORD, "없는말"],
                                                        require_regex=[],
                                                        placeholder_regex=content_guard.DEFAULT_PLACEHOLDER_PATTERNS)]


def new_scan(text: str) -> list:
    return [f.__dict__ for f in checks.scan_text(text, [WORD], [WORD, "없는말"], True)]


# ---------------------------------------------------------------- 원작 대조
rng = random.Random(20261207)
texts = ["".join(rng.choice(PIECES) for _ in range(rng.randint(1, 60))) for _ in range(4000)]
texts += ["\n".join(b.get("text", "") for b in sample["blocks"]) for sample in SAMPLES.values()]
diff_scan = [t for t in texts if new_scan(t) != original_scan(t)]
diff_lint = [t for t in texts if checks.lint_text(t) != gonmun_lint.lint_text(t)]
check(f"content scan = original on {len(texts)} texts (0 differences)", not diff_scan, repr(diff_scan[:2]))
check(f"lint = original on {len(texts)} texts (0 differences)", not diff_lint, repr(diff_lint[:2]))
check("replaced rules are still the original patterns",
      set(checks.SLOW_PLACEHOLDERS) <= set(content_guard.DEFAULT_PLACEHOLDER_PATTERNS)
      and all(any(code == c and rx.pattern == old for c, _, rx, _, _ in gonmun_lint._RULES)
              for code, (old, _) in checks.LINEAR_RULES.items()))

# ---------------------------------------------------------------- 검수 반례
cases = ["x" * 1999 + "9천원" + "x" * 3000, "x" * 1990 + "2025.01.06" + "x" * 3000,
         "{{" + "x" * 2100 + "}}", "<<" + "y" * 2100 + ">>", "y" * 1996 + "TODOx" + "y" * 100,
         "가나다 " * 505 + f"{WORD} TODO 5천원"]
check("reviewer cases: scan = original", all(new_scan(t) == original_scan(t) for t in cases))
check("reviewer cases: lint = original", all(checks.lint_text(t) == gonmun_lint.lint_text(t) for t in cases))
check("boundary money error found (original finds 1)", checks.lint_text(cases[0])["summary"]["total"] == 1)
check("2,100-char {{…}} placeholder found", any(f["kind"] == "placeholder" for f in new_scan(cases[2])))

# ---------------------------------------------------------------- 시간(입력 상한 한 줄, 최악 꼴)
N = checks.MAX_CHECK_TEXT_CHARS
slow = []
worst = 0.0
for atom in ["{{", "<<", "{{x", "<<x", "1", "1 ", "12천", "1 천 ", ". ", "○", "~", "AB", "a:", "x"]:
    ct = checks.text_for_check((atom * (N // len(atom) + 1))[:N])
    t0 = time.process_time()        # 이 프로세스의 CPU 시간: 다른 프로그램이 CPU를 쓰고 있어도 흔들리지 않는다
    checks.content_report({"forbid": [WORD], "require": [WORD]}, ct, None)
    checks.lint_report(ct)
    took = time.process_time() - t0
    worst = max(worst, took)
    if took > MAX_SECONDS:
        slow.append((atom, round(took, 2)))
print(f"INFO worst check time on a {N:,}-char line: {worst:.3f}s")
check(f"every worst-case {N:,}-char line checks in ≤ {MAX_SECONDS}s", not slow, str(slow))

huge = checks.text_for_check("가" * (N + 1))
report = checks.content_report({"forbid": [WORD]}, huge, None)
check("text over limit → content NOT_RUN (not PASS)", report["status"] == "NOT_RUN" and "통과가 아님" in report["reason"])
check("text over limit → lint NOT_RUN", checks.lint_report(huge)["status"] == "NOT_RUN")

# ---------------------------------------------------------------- 실제 문서(HTTP): 검수가 재현한 2,000자 넘는 문단
port = start_server()
para = ("가나다 " * 505) + f"{WORD} TODO 5천원"
err, made = call(port, "compose_hwpx", {"title": "긴 문단 시험", "blocks": [{"type": "text", "text": para}],
                                        "return_base64": True})
check("compose long paragraph", not err, str(made)[:200])
err, res = call(port, "check_hwpx", {"hwpx_base64": made["hwpx_base64"], "forbid": [WORD], "gonmun_lint": True})
content = res.get("content_guard", {}) if not err else {}
kinds = {f["kind"] for f in content.get("findings", [])}
check("long paragraph: forbidden word and TODO found → FAIL",
      content.get("status") == "FAIL" and {"forbidden", "placeholder"} <= kinds, str(res)[:400])
rules = {f["rule"] for f in res.get("gonmun_lint", {}).get("findings", [])} if not err else set()
check("long paragraph: lint finds the money error", "MONEY_CHEONWON" in rules, str(res.get("gonmun_lint"))[:300])

# ---------------------------------------------------------------- page_guard: 표 밖 문단 글자 예산(원작 되살림)
err, short = call(port, "compose_hwpx", {"title": "예산 시험", "blocks": [{"type": "text", "text": "가나다"}],
                                         "return_base64": True})
err, slots = call(port, "slots_hwpx", {"hwpx_base64": short["hwpx_base64"]})
key = next((sl["key"] for sl in slots["slots"] if sl.get("preview") == "가나다"), None) if not err else None
check("paragraph '가나다' is a slot", key is not None, str(slots)[:300])
err, grown = call(port, "edit_hwpx", {"hwpx_base64": short["hwpx_base64"], "slot_values": {key: "가나다라마바사아자차카타"},
                                      "allow_over_budget": True})
pg = grown.get("page_guard", {}) if not err else {}
check("edit: paragraph outside table 3→12 chars → page_guard FAIL",
      pg.get("status") == "FAIL" and any(key in e for e in pg.get("errors", [])), str(grown)[:400])
err, res = call(port, "check_hwpx", {"hwpx_base64": grown.get("hwpx_base64", ""), "reference_base64": short["hwpx_base64"],
                                     "check_placeholders": False})
check("check: same file vs original → page_guard FAIL", not err and res["page_guard"]["status"] == "FAIL", str(res)[:300])
err, same = call(port, "edit_hwpx", {"hwpx_base64": short["hwpx_base64"], "slot_values": {key: "라마바"}})
check("edit: same length paragraph → page_guard PASS", not err and same["page_guard"]["status"] == "PASS", str(same)[:300])

finish()
