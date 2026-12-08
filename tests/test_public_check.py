"""tools/public_check.py가 금지 낱말·로컬 식별자·비밀 꼴·이메일을 잡고, 깨끗한 글은 통과시키는가.
(금지 낱말은 이 파일에도 글자로 남기지 않으려고 조각을 이어 만든다.)"""

from helpers import ROOT, check, finish

import contextlib  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402
import zipfile  # noqa: E402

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


def make_hwpx(path, text, entry="Contents/section0.xml"):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(entry, text)


with tempfile.TemporaryDirectory(prefix=".tmp-public-", dir=ROOT) as folder:
    base = Path(folder)
    document = base / "sample.hwpx"
    make_hwpx(document, f"<p>\n{banned}\n</p>")
    hits = public_check.scan_hwpx(document, "sample.hwpx", [])
    check("HWPX XML banned word found with entry and line", len(hits) == 1
          and "sample.hwpx!Contents/section0.xml:2" in hits[0], str(hits))
    make_hwpx(document, "<p>깨끗한 계획</p>")
    check("clean HWPX passes", not public_check.scan_hwpx(document, "sample.hwpx", []))
    for suffix in ("hpf", "rdf", "txt"):
        make_hwpx(document, personal[0], f"inner.{suffix}")
        hits = public_check.scan_hwpx(document, "sample.hwpx", personal)
        check(f"HWPX {suffix} identifier redacted", len(hits) == 1 and personal[0] not in str(hits))
    document.write_bytes(b"broken zip")
    hits = public_check.scan_hwpx(document, "sample.hwpx", [])
    check("broken HWPX produces one problem", len(hits) == 1 and "열 수 없는 zip" in hits[0], str(hits))
    make_hwpx(document, "x" * (public_check.MAX_ZIP_ENTRY_BYTES + 1))
    check("oversized HWPX entry is a problem", len(public_check.scan_hwpx(document, "sample.hwpx", [])) == 1)
    make_hwpx(document, "x" * 2_000_000)
    check("suspicious compression is a problem", len(public_check.scan_hwpx(document, "sample.hwpx", [])) == 1)
    make_hwpx(document, personal[0])
    hits = public_check.scan_hwpx(document, personal[0] + ".hwpx", personal)
    check("identifier in diagnostic path is redacted", personal[0] not in str(hits))
    hits = public_check.scan_text(token + ":1", token, "x", [])
    check("secret in diagnostic path is redacted", token not in str(hits))


def test_git_history():
    # 실제 저장소에는 쓰지 않는다. 요청한 init/config/add/commit은 임시 저장소에만 한다.
    with tempfile.TemporaryDirectory(prefix=".tmp-history-", dir=ROOT) as folder:
        repo = Path(folder)
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME=public_check.ALLOWED_AUTHOR, GIT_AUTHOR_EMAIL="user@example.com",
                   GIT_COMMITTER_NAME=public_check.ALLOWED_AUTHOR, GIT_COMMITTER_EMAIL="user@example.com")

        def local_git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                                  text=True, encoding="utf-8", env=env).stdout.strip()

        local_git("init")
        local_git("config", "--local", "user.name", public_check.ALLOWED_AUTHOR)
        local_git("config", "--local", "user.email", "user@example.com")
        text_path = repo / "notes.txt"
        text_path.write_text(personal[0] + "\n", encoding="utf-8")
        make_hwpx(repo / "계획.hwpx", f"<p>{personal[0]}</p>")
        local_git("add", ".")
        local_git("-c", "commit.gpgsign=false", "commit", "-m", "first")
        first = local_git("rev-parse", "HEAD")
        text_path.write_text("clean\n", encoding="utf-8")
        make_hwpx(repo / "계획.hwpx", "<p>clean</p>")
        local_git("add", ".")
        local_git("-c", "commit.gpgsign=false", "commit", "-m", "second")
        with patch.object(public_check, "ROOT", repo):
            tree, _ = public_check.scan_files(personal)
            hits, count = public_check.scan_history_content(personal, "HEAD")
            check("clean worktree after deletion has zero problems", not tree, str(tree))
            check("history includes two commits", count == 2, str(count))
            check("history catches removed identifier in first added line",
                  any(f"커밋 {first[:8]} notes.txt" in h for h in hits), str(hits))
            check("history scans HWPX bytes and Unicode path",
                  any(f"커밋 {first[:8]} 계획.hwpx!Contents/section0.xml:1" in h for h in hits), str(hits))
            check("history findings never print identifier", personal[0] not in str(hits))
            hits, count = public_check.scan_history_content(personal, f"{first}..HEAD")
            check("explicit range excludes earlier leak", count == 1 and not hits, str(hits))
            check("missing remote means no default range", public_check.default_history_range() is None)
            remote = repo / ".git/refs/remotes/origin/master"
            remote.parent.mkdir(parents=True)
            remote.write_text(first + "\n", encoding="ascii")
            check("existing remote selects default range",
                  public_check.default_history_range() == "origin/master..HEAD")


test_git_history()

with patch.object(public_check, "git", return_value="diff --git a/x b/x\n+++ b/x\n@@ -0,0 +1,3 @@\n"
                  f"+++ heading\n+{banned}\n+{personal[0]}\n"):
    hits = public_check.scan_patch("a" * 40, personal)
    check("added triple-plus line does not change patch path",
          len(hits) == 2 and all("커밋 aaaaaaaa x:" in hit for hit in hits), str(hits))

with patch.object(public_check, "scan_worktree", return_value=([], [], 0)), \
        patch.object(public_check, "scan_history", return_value=["metadata problem"]), \
        patch.object(public_check, "scan_history_content") as history_content, \
        patch.object(sys, "argv", ["public_check.py", "--no-history-content"]), \
        contextlib.redirect_stdout(io.StringIO()):
    code = public_check.main()
check("no-history-content preserves metadata scan and skips content", code == 1 and not history_content.called)

buf = io.StringIO()
with patch.object(public_check, "scan_worktree", return_value=([], [], 0)), \
        patch.object(public_check, "scan_history", return_value=[]), \
        patch.object(public_check, "default_history_range", return_value=None), \
        patch.object(sys, "argv", ["public_check.py"]), contextlib.redirect_stdout(buf):
    code = public_check.main()
check("missing remote prints skip notice", code == 0 and "origin/master가 없어" in buf.getvalue())

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    with patch.object(sys, "argv", ["public_check.py", "--no-history-content"]):
        code = public_check.main()
check("whole repository: 0 problems (without local list)", code == 0, buf.getvalue()[-500:])
check("summary has separate problem counts", bool(re.fullmatch(
    r"파일 \d+건 · HWPX 안쪽 \d+건 · 이력\(범위 생략, 커밋 0개\) \d+건 · 합계 \d+건",
    buf.getvalue().splitlines()[-1])))

finish()
