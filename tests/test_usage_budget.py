"""tools/usage_budget.py: 1회 사용량은 근거 중 큰 쪽, 판정 경계(80%·100%), 문서 표가 스크립트 출력과 같은가."""

from helpers import ROOT, check, finish

import json  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import usage_budget as ub  # noqa: E402

row = {"requests": 10, "invocations": 8, "cpu_ms": 100, "duration_ms": 200, "prov_mem_mb_avg": 2048,
       "fdt_total_bytes": 1000, "fot_total_bytes": 500}
small = dict(row, requests=2, invocations=2, cpu_ms=10)
measured = {"gemini_session": row, "browser_downloads": [dict(row, requests=1, invocations=1)],
            "probe_runs": [{"kind": "taste", **small}, {"kind": "full", **dict(small, requests=6)}],
            "billed_per_invocation": {"cpu_hours": 1e-5, "mem_gb_hours": 1e-9}}
runs = ub.per_run(measured)
check("taste uses the bigger source (real chat + download)", runs["taste"]["cdn_requests"] == 11, str(runs["taste"]))
check("full = real taste + extra calls from probe", runs["full"]["cdn_requests"] == 11 + 4, str(runs["full"]))
check("billed CPU per call wins when bigger", abs(runs["taste"]["cpu_hours"] - 9 * 1e-5) < 1e-12)
check("blob ops counted from code rule", runs["taste"]["blob_advanced"] == 3 and runs["full"]["blob_advanced"] == 9)

check("80% exactly is still OK", ub.judge(80, {"x": 100})[0] == "넉넉")
check("over 80% is tight", ub.judge(81, {"x": 100})[0] == "빠듯")
check("over 100% overflows", ub.judge(101, {"x": 100})[0] == "넘침")
check("first limit = smallest count", ub.first_limit({"a": 5, "b": 3}) == ("b", 3))

real = ub.per_run(json.loads(ub.MEASURED.read_text(encoding="utf-8")))
doc = ub.DOC.read_text(encoding="utf-8")
block = doc.split(ub.DOC_START + "\n", 1)[1].split(ub.DOC_END, 1)[0]
check("doc tables equal script output (run --write-doc after changes)", block == ub.tables(real, None, public=True))
check("public tables have no account column values", "크레딧에서" not in block)

finish()
