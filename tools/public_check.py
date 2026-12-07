"""공개(GitHub에 올리기) 전 검사: 금지 낱말·비밀 꼴 문자열·개인 식별자가 저장소에 들어갔는지 본다.

무엇을 보나
  - git이 올릴 파일 전부(추적 중 + 새로 만든 것 중 .gitignore에 안 걸린 것)의 글.
  - git 이력: 커밋 작성자·이메일과 커밋 메시지(이력은 공개되면 고칠 수 없다).
  - 금지 낱말(BANNED_WORDS, 대소문자 무시), 비밀 꼴(SECRET_PATTERNS), 이메일 꼴(EMAIL_RE, ALLOWED_EMAIL_DOMAINS 제외).
  - --local <파일>: 글자로 저장소에 넣으면 안 되는 개인 식별자(이름·이메일·운영 주소 등)를 한 줄에 하나씩 적은 로컬 파일.
    그 파일은 .gitignore에 있어 올라가지 않는다. 이 스크립트에는 개인 식별자를 적지 않는다.
    그 파일에서 '허용:'으로 시작하는 줄은 식별자가 아니라 공개해도 되는 정확한 글(예: 공개 저장소 주소)이다.
    그 글 안에 든 식별자만 봐주고, 같은 식별자가 다른 곳에 있으면 그대로 잡는다.

사용(저장소 폴더에서)
  python tools/public_check.py --local .public_check_local.txt
  결과: 걸린 곳을 '파일:줄: 이유'로 보이고, 0건이면 종료 코드 0, 있으면 1.
검증: 일부러 금지 낱말을 넣은 파일을 만들어 돌리면 종료 코드 1(tests/test_public_check.py).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 기능을 들어낸 흔적이 남았는지 보는 낱말(대소문자 무시).
BANNED_WORDS = ("google", "oauth", "allowed_emails", "gonmun", "공문", "선생님별", "blob_read_write_token")

# 비밀 값처럼 생긴 문자열.
SECRET_PATTERNS = {
    "Vercel Blob 토큰": r"vercel_blob_rw_[A-Za-z0-9_]{8,}",
    "GitHub 토큰": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}",
    "OpenAI·Anthropic 꼴 키": r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    "AWS 키": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack 토큰": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "구글 API 키 꼴": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "JWT": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}",
    "개인 키": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Vercel 토큰 변수에 값": r"VERCEL_(?:OIDC_)?TOKEN\s*=\s*\S{8,}",
}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "anthropic.com")   # 예시 주소, 커밋 공동 작성 표시

# 허용 예외: (파일 경로, 낱말) → 이유. 낱말 목록을 담은 이 스크립트만 예외다.
ALLOWED = {
    ("tools/public_check.py", "*"): "검사할 낱말·비밀 꼴 목록 자체",
    # 원작 hwpxskill의 문서 문체 검사 스크립트를 그대로 옮겼다(SOURCES.md). 그 안의 규칙 설명 글에만 허용.
    ("scripts/gonmun_lint.py", "공문"): "원작 스크립트 그대로(check_hwpx의 골라 쓰는 검사 항목)",
}
# 금지 낱말 검사 전에 지우는 이름: 원작 스크립트 이름이자 check_hwpx 선택지 이름 'gonmun_lint' 하나뿐이다.
# 이 이름 밖에서 쓴 'gonmun'(예: 바탕 서식 이름)은 그대로 잡는다.
ALLOWED_TOKENS = ("gonmun_lint",)
LOCAL_ALLOW_PREFIX = "허용:"            # 로컬 목록 파일에서 '공개해도 되는 정확한 글'을 적는 줄의 머리(위 설명)
ALLOWED_AUTHOR = "hwpx-mcp-public"      # 커밋 작성자로 허용하는 이름(이메일은 비개인 주소여야 한다)
BINARY_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".hwpx", ".zip", ".pdf", ".ico")
MAX_FILE_BYTES = 5 * 1024 * 1024


def git(*args: str) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    if out.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 실패: {out.stderr.strip()[:200]}")
    return out.stdout


def files_to_publish() -> list[str]:
    listed = git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    return sorted({p for p in listed if p and (ROOT / p).is_file()})


def allowed(path: str, word: str) -> bool:
    return (path, word) in ALLOWED or (path, "*") in ALLOWED


def read_local(path: str | None) -> list[str]:
    if not path:
        return []
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"--local 파일이 없습니다: {path}")
    return [line.strip() for line in p.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def scan_text(where: str, text: str, path: str, personal: list[str]) -> list[str]:
    """한 글에서 걸린 곳들. personal 낱말은 걸려도 낱말 자체를 보이지 않는다(출력에도 남기지 않음)."""
    found = []
    lowered = text.lower()
    masked = lowered
    for token in ALLOWED_TOKENS:
        masked = masked.replace(token, "")
    for word in BANNED_WORDS:
        if word in masked and not allowed(path, word):
            found.append(f"{where}: 금지 낱말 '{word}'")
    identifiers = [w for w in personal if not w.startswith(LOCAL_ALLOW_PREFIX)]
    personal_masked = lowered
    for w in personal:
        if w.startswith(LOCAL_ALLOW_PREFIX) and w[len(LOCAL_ALLOW_PREFIX):].strip():
            personal_masked = personal_masked.replace(w[len(LOCAL_ALLOW_PREFIX):].strip().lower(), "")
    for i, word in enumerate(identifiers, start=1):
        if word.lower() in personal_masked and not allowed(path, "*"):
            found.append(f"{where}: 로컬 목록 {i}번째 식별자")
    for label, pattern in SECRET_PATTERNS.items():
        if re.search(pattern, text) and not allowed(path, label):
            found.append(f"{where}: 비밀 꼴({label})")
    for m in EMAIL_RE.finditer(text):
        domain = m.group(0).rsplit("@", 1)[1].lower()
        if not domain.endswith(ALLOWED_EMAIL_DOMAINS) and not domain.endswith(".test") and not allowed(path, "email"):
            found.append(f"{where}: 이메일 주소")
            break
    return found


def scan_files(personal: list[str]) -> tuple[list[str], int]:
    problems: list[str] = []
    files = files_to_publish()
    for path in files:
        full = ROOT / path
        name_hits = scan_text(f"{path} (파일 이름)", path, path, personal)
        problems += name_hits
        if path.lower().endswith(BINARY_SUFFIXES) or full.stat().st_size > MAX_FILE_BYTES:
            continue
        try:
            text = full.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for no, line in enumerate(text.splitlines(), start=1):
            problems += scan_text(f"{path}:{no}", line, path, personal)
    return problems, len(files)


def scan_history(personal: list[str]) -> list[str]:
    problems: list[str] = []
    if not git("rev-list", "--all", "--max-count=1").strip():
        return problems                                   # 커밋 없음
    log = git("log", "--all", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e")
    for record in log.split("\x1e"):
        parts = record.strip("\n").split("\x1f")
        if len(parts) < 6:
            continue
        sha, an, ae, cn, ce, body = parts[0][:8], *parts[1:]
        for who, email in ((an, ae), (cn, ce)):
            if who != ALLOWED_AUTHOR:
                problems.append(f"커밋 {sha}: 작성자 이름이 {ALLOWED_AUTHOR}가 아님")
            problems += scan_text(f"커밋 {sha} 작성자 이메일", email, "", personal) if "@" in email and \
                not email.lower().endswith(("users.noreply.github.com", ".invalid", ".local")) else []
        problems += scan_text(f"커밋 {sha} 메시지", body, "", personal)
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--local", help="개인 식별자 목록 파일(한 줄에 하나, git에 안 올림)")
    opts = parser.parse_args()
    personal = read_local(opts.local)
    problems, count = scan_files(personal)
    problems += scan_history(personal)
    for p in problems:
        print(p)
    allows = sum(1 for w in personal if w.startswith(LOCAL_ALLOW_PREFIX))
    print(f"검사한 파일 {count}개, 로컬 식별자 {len(personal) - allows}개(허용 글 {allows}개), 걸린 곳 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
