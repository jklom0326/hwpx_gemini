"""로컬 MCP HTTP와 메모리 보관소로 G1~G4를 실행하고 GET 결과를 검사한다(G5).

사용: .venv/Scripts/python.exe tools/pc_acceptance.py (기존 로컬 표본·기대값 사용)
      py -3 tools/pc_acceptance.py --letter .tmp/acceptance/samples/letter_dev.hwpx
      --expect .tmp/acceptance/expect --out .tmp/acceptance/1
검증: 위 명령 → 종료 0·summary.txt PASS; py -3 tests/run_all.py → ALL PASSED.
새 의존성·외부 통신 없이 실행하며 비밀 값·링크·파일 번호는 기록하지 않는다.
HWPX_MCP_OPEN=1이면 /mcp, 기본 모드면 /mcp/<비밀 값>으로 요청한다.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stderr
import http.client
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mcp_server import auth, blob_store, download_link, inputs  # noqa: E402
from mcp_server.protocol import McpHandler  # noqa: E402

TIMEOUT = 120
OLD_TITLE = "2025학년도 2학기 자기주도 학습캠프"
OLD_CAMP = "자기주도 학습캠프"
OLD_DATE = "2025. 10. 29.(수) ~ 11. 4.(화) - 4일간 (금요일 및 공휴일 제외)"
NEW_DATE = "2026. 5. 16.(토)"
TITLES = ("현장체험학습 안내 가정통신문", "학부모 상담 주간 안내문", "과학실 안전 수칙")
DEFAULT_ACCEPTANCE = ROOT / ".tmp" / "acceptance"


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def safe_detail(value: object) -> str:
    text = re.sub(r"https?://\S+", "[링크 생략]", str(value))
    return re.sub(r"[A-Za-z0-9_-]{22,}", "[식별값 생략]", text)


def link_info(url: str) -> dict:
    path = urlsplit(url).path
    kind = "/d/" if path.startswith("/d/") else path if path in ("/download", "/upload") else "other"
    return {"length": len(url), "path_kind": kind}


class FakeStore:
    """prefix를 구분하고 덮어쓰기를 거부하는, 실행 한 번만 사는 보관소."""

    def __init__(self):
        self.items: dict[str, bytes] = {}
        self.put_count = 0

    def enabled(self) -> bool:
        return True

    def put(self, name, data, days=1, *, prefix=blob_store.PREFIX, content_type="text/plain"):
        key = prefix + name
        if key in self.items:
            raise blob_store.BlobError("이미 있음", status=409)
        self.items[key] = bytes(data)
        self.put_count += 1

    def get(self, name, limit, *, prefix=blob_store.PREFIX):
        value = self.items.get(prefix + name)
        return value if value is not None and len(value) <= limit else None

    def delete(self, name, *, prefix=blob_store.PREFIX):
        self.items.pop(prefix + name, None)


class LocalServer(ThreadingHTTPServer):
    """응답 직후의 upload 로그까지 쓴 뒤에만 다음 시나리오로 넘어간다."""

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.idle.set()


class ToolFailure(RuntimeError):
    pass


class Client:
    def __init__(self, server):
        self.server = server
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.steps: list[dict] = []

    def request(self, method, url, body=None, headers=None):
        parts = urlsplit(url)
        if f"{parts.scheme}://{parts.netloc}" != self.base:
            raise RuntimeError("로컬 서버 밖 링크를 거부했습니다")
        path = parts.path + ("?" + parts.query if parts.query else "")
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=TIMEOUT)
        self.server.idle.clear()
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            data = response.read()
            if not self.server.idle.wait(TIMEOUT):
                raise RuntimeError("서버 요청 종료 대기 시간 초과")
            return response.status, data
        finally:
            conn.close()

    def call(self, name, arguments):
        step = {"tool": name, "error": True, "filename": None,
                "link_open_for": None, "blanks_count": 0, "links": {}}
        self.steps.append(step)
        message = {"jsonrpc": "2.0", "id": len(self.steps), "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}}
        try:
            path = "/mcp" if auth.open_address() else "/mcp/" + os.environ[auth.ENV_NAME]
            status, data = self.request("POST", self.base + path,
                                        json.dumps(message).encode("utf-8"), {"Content-Type": "application/json"})
            step["http_status"] = status
            if status != 200:
                raise ToolFailure(f"{name}: HTTP {status}")
            reply = json.loads(data)
            result = reply.get("result", {})
            if "error" in reply or result.get("isError"):
                raise ToolFailure(safe_detail(reply.get("error") or result.get("content")))
            value = json.loads(result["content"][0]["text"])
            step.update(error=False, filename=value.get("filename"), link_open_for=value.get("link_open_for"),
                        blanks_count=len(value.get("blanks", [])))
            step["links"] = {k: link_info(value[k]) for k in ("download_url", "upload_url") if k in value}
            return value
        except Exception as exc:
            step.update(error=True, detail=safe_detail(exc))
            raise

    def transfer(self, method, url, body=None, headers=None):
        step = {"http": method, "link": link_info(url), "error": True}
        self.steps.append(step)
        status, data = self.request(method, url, body, headers)
        step.update(http_status=status, error=status != 200)
        if status != 200:
            raise RuntimeError(f"{method} {step['link']['path_kind']}: HTTP {status}: "
                               + safe_detail(data.decode("utf-8", errors="replace")))
        return data


def actual_text(text: str, expected: str) -> str:
    """read_hwpx 응답에서 실제 띄어쓰기를 가진 치환 원문을 고른다."""
    pattern = r"\s*".join(re.escape(word) for word in expected.split())
    match = re.search(pattern, text)
    if match is None:
        raise RuntimeError(f"read_hwpx에서 치환 원문을 찾지 못했습니다: {expected}")
    return match.group()


def letter_result(client: Client, letter: Path) -> dict:
    upload = client.call("upload_link", {})
    data = client.transfer("POST", upload["upload_url"], letter.read_bytes(),
                           {"Content-Type": "application/octet-stream", "X-File-Name": quote(letter.name, safe="")})
    if json.loads(data).get("ok") is not True:
        raise RuntimeError("올리기 응답에 ok=true가 없습니다")
    source = {"hwpx_file_id": upload["file_id"]}
    read = client.call("read_hwpx", source)
    title, camp, date = (actual_text(read["text"], old) for old in (OLD_TITLE, OLD_CAMP, OLD_DATE))
    replacements = {title: "2026학년도 천체 관측 캠프", camp: "천체 관측 캠프", date: NEW_DATE}
    try:
        return client.call("edit_hwpx", {**source, "replacements": replacements})
    except ToolFailure as exc:
        if "글자 예산" not in str(exc):
            raise
    replacements[title] = "천체 관측 캠프"
    return client.call("edit_hwpx", {**source, "replacements": replacements})


def plan_arguments() -> dict:
    return {"title": "과학의 날 행사 운영 계획(안)", "blocks": [
        {"type": "chapter", "text": "목적"},
        {"type": "item", "text": "탐구 활동을 통해 과학에 대한 관심과 협력하는 태도를 기른다."},
        {"type": "chapter", "text": "운영 개요"},
        {"type": "item", "label": "일시", "text": "[행사 일자]"},
        {"type": "item", "label": "장소", "text": "[행사 장소]"},
        {"type": "section", "text": "추진 일정"},
        {"type": "table", "head": ["단계", "내용", "시기"], "rows": [
            ["준비", "활동 안내와 안전 점검", "행사 전"], ["운영", "과학 탐구 활동", "행사 당일"],
            ["정리", "활동 소감 나누기", "행사 후"]]},
        {"type": "chapter", "text": "기대 효과"},
        {"type": "item", "text": "과학적 호기심과 문제 해결 역량을 높인다."}]}


def document_arguments(number: int) -> dict:
    title = TITLES[number - 1]
    items = ("편한 신발과 물을 준비해 주세요.", "희망하는 상담 시간을 알려 주세요.", "실험 전에 보안경을 착용합니다.")
    args = {"title": title, "blocks": [
        {"type": "text", "text": f"학부모님 안녕하십니까. {title}에 관하여 안내드립니다."},
        {"type": "heading", "text": "안내 사항"},
        {"type": "item", "text": items[number - 1]},
        {"type": "table", "head": ["항목", "내용"], "rows": [["실시 일자", "[실시 일자]"]]},
        {"type": "text", "text": "안전하고 뜻깊은 활동이 되도록 협조해 주셔서 감사합니다."}]}
    if number == 3:
        # 안전 수칙에는 날짜를 입력하지 않는다. 서버가 붙인 작성 일자 칸을 G4_3에서 고친다.
        args["blocks"] = [{"type": "text", "text": "실험실에서 다음 수칙을 지킵니다."},
                          {"type": "item", "text": items[2]}]
    return args


def scenario_result(name, client, letter, previous):
    if name == "G1":
        return letter_result(client, letter)
    if name == "G2":
        return client.call("compose_hwpx", plan_arguments())
    if name.startswith("G3_"):
        return client.call("create_hwpx", document_arguments(int(name[-1])))
    parent = "G3_" + name[-1]
    if parent not in previous:
        raise RuntimeError(f"선행 시나리오 {parent} 실패로 고칠 링크가 없습니다")
    marker = "[작성 일자]" if name == "G4_3" else "[실시 일자]"
    return client.call("edit_hwpx", {"hwpx_link": previous[parent]["download_url"],
                                     "changes": [{"old": marker, "new": "3월 25일"}]})


def scenario_expectations(name, source, folder):
    """안전 수칙의 날짜 칸 이름만 반영한 기대값을 결과 옆에 남긴다."""
    if name not in ("G3_3", "G4_3"):
        return source
    expected = json.loads(source.read_text(encoding="utf-8"))
    for field in ("required", "forbidden"):
        expected[field] = [word.replace("[실시 일자]", "[작성 일자]") for word in expected[field]]
    target = folder / "expected.json"
    write(target, json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
    return target


def git_stamp() -> str:
    def git(*args):
        result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", check=True)
        return result.stdout.strip()
    return git("rev-parse", "HEAD") + "\n작업 트리 변경 여부: " + (
        "있음" if git("status", "--porcelain", "--untracked-files=normal") else "없음") + "\n"


def check_result(folder, expected, original):
    command = [sys.executable, str(ROOT / "tools/acceptance_check.py"), str(folder / "result.hwpx"),
               str(expected), "--log", str(folder / "server.log")]
    if original is not None:
        command += ["--original", str(original)]
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        write(folder / "check.txt", f"FAIL 검사 실행: {safe_detail(exc)}\n종료 코드: 1\n")
        return 1
    write(folder / "check.txt", result.stdout + result.stderr + f"\n종료 코드: {result.returncode}\n")
    return result.returncode


def run_scenario(name, client, opts, previous, stamp):
    folder = opts.out / name / "1"
    folder.mkdir(parents=True, exist_ok=True)
    # 재실행이 실패했을 때 지난 결과를 검사하여 통과시키지 않는다.
    (folder / "result.hwpx").unlink(missing_ok=True)
    write(folder / "commit.txt", stamp)
    client.steps = []
    failure = None
    with (folder / "server.log").open("w", encoding="utf-8") as log, redirect_stderr(log):
        try:
            result = scenario_result(name, client, opts.letter, previous)
            data = client.transfer("GET", result["download_url"])
            (folder / "result.hwpx").write_bytes(data)
            previous[name] = result
        except Exception as exc:
            failure = safe_detail(exc)
    write(folder / "steps.json", json.dumps(client.steps, ensure_ascii=False, indent=2) + "\n")
    original = opts.letter if name == "G1" else (
        opts.out / ("G3_" + name[-1]) / "1/result.hwpx" if name.startswith("G4_") else None)
    expected = scenario_expectations(name, opts.expect / f"{name}.json", folder)
    code = check_result(folder, expected, original)
    if failure:
        with (folder / "check.txt").open("a", encoding="utf-8") as check:
            check.write(f"FAIL 실행: {failure}\n")
        code = code or 1
    return code


def summarize(opts, results, store):
    lines = [f"{name} | {code} | {'PASS' if code == 0 else 'FAIL'}" for name, code in results]
    compose = sum(len(re.findall(r"^\[tool\]\s+compose_hwpx\b", (opts.out / name / "1/server.log").read_text(
        encoding="utf-8"), re.MULTILINE)) for name, _ in results if name != "G2")
    lines.append(f"계획서가 아닌 요청(G1·G3·G4)에서 compose_hwpx 호출 수: {compose}")
    lines.append(f"보관 칸 가짜 저장소에 남은 항목 수: {len(store.items)}")
    for label, needle in ((r"PK\x03\x04", b"PK\x03\x04"), ("mimetype", b"mimetype"),
                          ("section0", b"section0"), ("표본 파일 이름", opts.letter.name.encode("utf-8"))):
        count = sum(value.count(needle) for value in store.items.values())
        lines.append(f"저장 값의 평문 조각({label}) 수: {count}")
    summary = "\n".join(lines) + "\n"
    write(opts.out / "summary.txt", summary)
    made = [str(opts.out / name / "1/result.hwpx") for name, _ in results
            if (opts.out / name / "1/result.hwpx").is_file()]
    write(opts.out / "made.txt", "\n".join(made) + f"\n가짜 보관 칸에 맡긴 항목 수: {store.put_count}\n")
    print(summary, end="")
    return int(any(code != 0 for _, code in results) or compose != 0)


def execute(opts):
    store = FakeStore()
    results, previous = [], {}
    stamp = git_stamp()
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {auth.ENV_NAME: secrets.token_urlsafe(32),
                            download_link.TTL_ENV: "60", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}))
        os.environ.pop(inputs.FILES_DIR_ENV, None)      # 열린 모드여도 로컬 폴더 읽기는 켜지 않는다(run_local.py와 같은 규칙)
        work = stack.enter_context(tempfile.TemporaryDirectory(prefix="work-", dir=opts.out))
        stack.enter_context(patch.object(tempfile, "tempdir", work))
        for name in ("enabled", "put", "get", "delete"):
            stack.enter_context(patch.object(blob_store, name, getattr(store, name)))
        server = stack.enter_context(LocalServer(("127.0.0.1", 0), McpHandler))
        server.idle = threading.Event()
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        client = Client(server)
        try:
            for name in ("G1", "G2", "G3_1", "G4_1", "G3_2", "G4_2", "G3_3", "G4_3"):
                results.append((name, run_scenario(name, client, opts, previous, stamp)))
        finally:
            server.shutdown()
            worker.join()
    return summarize(opts, results, store)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for flag in ("letter", "expect", "out"):
        default = {"letter": DEFAULT_ACCEPTANCE / "samples/letter_dev.hwpx",
                   "expect": DEFAULT_ACCEPTANCE / "expect", "out": DEFAULT_ACCEPTANCE / "round2"}[flag]
        parser.add_argument("--" + flag, type=Path, default=default)
    opts = parser.parse_args()
    try:
        for flag in ("letter", "expect", "out"):
            path = getattr(opts, flag).resolve()
            if not path.is_relative_to(ROOT) or any(p.startswith(".env") or p == ".secrets" for p in path.parts):
                raise ValueError("입출력은 저장소 안의 비밀 파일이 아닌 경로여야 합니다")
            setattr(opts, flag, path)
        if not opts.letter.is_file() or not opts.expect.is_dir():
            raise ValueError("표본 파일과 expect 폴더가 필요합니다")
        if opts.letter.is_relative_to(opts.out) or opts.expect.is_relative_to(opts.out):
            raise ValueError("원본·기대값을 보호하려면 --out을 입력 경로와 분리하세요")
        opts.out.mkdir(parents=True, exist_ok=True)
        return execute(opts)
    except Exception as exc:
        print(f"FAIL 실행기: {safe_detail(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
