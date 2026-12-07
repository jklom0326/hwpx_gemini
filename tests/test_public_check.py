"""tools/public_check.py가 금지 낱말·로컬 식별자·비밀 꼴·이메일을 잡고, 깨끗한 글은 통과시키는가.
(금지 낱말은 이 파일에도 글자로 남기지 않으려고 조각을 이어 만든다.)"""

from helpers import ROOT, check, finish

import contextlib  # noqa: E402
import io  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import public_check  # noqa: E402

banned = "gon" + "mun"
personal = ["someone" + "-private-id"]
hits = public_check.scan_text("x:1", f"style = '{banned}'", "x.py", [])
check("banned word found", len(hits) == 1 and banned in hits[0], str(hits))
hits = public_check.scan_text("x:1", "made by SOMEONE-private-ID", "x.py", personal)
check("local identifier found, not printed", len(hits) == 1 and personal[0].lower() not in hits[0].lower(), str(hits))
with_allow = personal + [public_check.LOCAL_ALLOW_PREFIX + "https://code.example/someone-private-id/repo"]
check("identifier inside the exact allowed string passes",
      not public_check.scan_text("x:1", "git clone https://code.example/someone-private-id/repo.git", "x.py", with_allow))
check("same identifier elsewhere still caught",
      len(public_check.scan_text("x:1", "by someone-private-id, https://code.example/someone-private-id/other", "x.py",
                                 with_allow)) == 1)
token = "vercel_blob_rw_" + "AbCdEf123456789"
check("secret pattern found", public_check.scan_text("x:1", f"TOKEN={token}", "x.py", []))
check("email found", public_check.scan_text("x:1", "mail me: " + "kim" + "@" + "mail.co.kr", "x.py", []))
check("example email allowed", not public_check.scan_text("x:1", "user@example.com", "x.py", []))
check("clean text passes", not public_check.scan_text("x:1", "한빛중 과학 탐구 발표대회 운영 계획(안)", "x.py", []))
check("this script's own word list is exempt", not public_check.scan_text("x:1", banned, "tools/public_check.py", []))
G = next(w for w in public_check.BANNED_WORDS if w.startswith("gon"))      # 낱말을 이 파일에 글자로 쓰지 않는다
K = next(w for w in public_check.BANNED_WORDS if w.endswith("문"))
check("option name <G>_lint allowed", not public_check.scan_text("x:1", f'"{G}_lint": true', "README.md", []))
check("bare <G> still caught", public_check.scan_text("x:1", f'template="{G}"', "README.md", []))
check("<G> next to the option name still caught", public_check.scan_text("x:1", f"{G}_lint {G}", "README.md", []))
check("<K> allowed only in the upstream lint script",
      not public_check.scan_text("x:1", f"{K} x", f"scripts/{G}_lint.py", [])
      and public_check.scan_text("x:1", f"{K} x", "README.md", []))

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    sys.argv = ["public_check.py"]
    code = public_check.main()
check("whole repository: 0 problems (without local list)", code == 0, buf.getvalue()[-500:])

finish()
