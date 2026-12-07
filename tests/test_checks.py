"""검사가 글을 빠뜨리지 않는가(검수 R1 회귀): 긴 문단 뒤쪽·창 경계에 걸친 금지 낱말·자리표시·문체 오류를 찾고,
겹친 곳에서 두 번 세지 않으며, 너무 긴 글은 PASS가 아니라 NOT_RUN으로 보고한다.

사용: python tests/test_checks.py
"""

from helpers import call, check, finish, start_server

from mcp_server import checks  # noqa: E402

WORD = "금지낱말"
STEP = checks.WINDOW_CHARS - checks.WINDOW_OVERLAP


def forbid_hits(text: str, words: list[str]) -> list[dict]:
    report = checks.content_report({"forbid": words, "check_placeholders": False}, checks.split_windows(text), None)
    return report["findings"]


# ---------------------------------------------------------------- 창 경계(순수 함수)
bad = []
for boundary in (STEP, 2 * STEP, checks.WINDOW_CHARS):
    for shift in range(-len(WORD) - 1, 2):
        at = boundary + shift
        line = "가" * at + WORD + "나" * (5000 - at)
        hits = forbid_hits("첫 줄\n" + line + "\n끝", [WORD])
        if len(hits) != 1 or hits[0]["line"] != 2:
            bad.append((at, hits))
check("forbid word at every window boundary found once on the right line", not bad, str(bad[:2]))

long_word = "다" * checks.MAX_WORD_CHARS
bad = [at for at in range(STEP - checks.MAX_WORD_CHARS, STEP + 2, 7)
       if len(forbid_hits("가" * at + long_word + "나" * 3000, [long_word])) != 1]
check("200-char word across boundary found once", not bad, str(bad[:5]))

line = ("가나다 " * 900) + "5천원 " + ("라마바 " * 900) + "7천원"
lint = checks.lint_report(checks.split_windows(line))
money = [f for f in lint["findings"] if f["rule"] == "MONEY_CHEONWON"]
check("lint finds both errors in one long line, each once", len(money) == 2 and all(f["line"] == 1 for f in money),
      str(money))
bad = []
for at in range(STEP - 6, STEP + 3):
    text = "가" * at + "9천원" + "나" * 3000
    n = sum(1 for f in checks.lint_report(checks.split_windows(text))["findings"] if f["rule"] == "MONEY_CHEONWON")
    if n != 1:
        bad.append((at, n))
check("lint error at window boundary counted once", not bad, str(bad))

huge = checks.split_windows("가" * (checks.MAX_CHECK_TEXT_CHARS + 1))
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

finish()
