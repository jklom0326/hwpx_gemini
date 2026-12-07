"""README 명령 점검: Windows 명령(.venv\\Scripts\\…)마다 macOS·리눅스 짝(.venv/bin/…)이 있고, 명령이 가리키는 파일이 있다."""

from helpers import ROOT, check, finish

import re  # noqa: E402

text = (ROOT / "README.md").read_text(encoding="utf-8")
windows = sorted(set(re.findall(r"\.venv\\Scripts\\(\w+(?: [\w\\.-]+)?)", text)))
check("README has Windows commands", len(windows) >= 4, str(windows))
for cmd in windows:
    posix = ".venv/bin/" + cmd.replace("\\", "/")
    check(f"POSIX twin for: {cmd}", posix in text, posix)
for rel in re.findall(r"(?:python|pip install -r) ([\w/\\.-]+\.(?:py|txt))", text):
    check(f"file exists: {rel}", (ROOT / rel.replace("\\", "/")).is_file())
check("secret variable name matches code", "HWPX_MCP_SECRET" in text
      and 'ENV_NAME = "HWPX_MCP_SECRET"' in (ROOT / "mcp_server" / "auth.py").read_text(encoding="utf-8"))

finish()
