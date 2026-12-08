"""열린 주소와 로컬 파일 폴더의 동시 사용 거부 및 허용 조합의 시작을 확인한다.

실행·검증: py -3 tests/test_open_files_dir.py
"""

import os
import queue
import subprocess
import sys
import tempfile
import threading
import time

from helpers import ROOT, SECRET, check, finish

START_TIMEOUT = 10
STOP_TIMEOUT = 5
COMMAND = [sys.executable, "-u", str(ROOT / "run_local.py"), "--port", "0"]


def child_env(open_mode: str | None = None, files_dir: str | None = None) -> dict[str, str]:
    """부모 환경 대신 자식 프로세스에 넘길 사본만 바꾼다."""
    env = os.environ.copy()
    env.pop("HWPX_FILES_DIR", None)
    env.pop("HWPX_MCP_OPEN", None)
    env.update(HWPX_MCP_SECRET=SECRET, PYTHONUTF8="1")
    if open_mode is not None:
        env["HWPX_MCP_OPEN"] = open_mode
    if files_dir is not None:
        env["HWPX_FILES_DIR"] = files_dir
    return env


def read_lines(stream, name: str, lines: queue.Queue) -> None:
    """파이프 읽기는 스레드에서 하고, 주 스레드는 시간 제한을 지킨다."""
    try:
        for line in stream:
            lines.put((name, line))
    finally:
        lines.put((name, None))


def stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.wait(timeout=STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=STOP_TIMEOUT)


def check_starts(label: str, env: dict[str, str], args: list[str], expected: tuple[str, ...]) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    proc = subprocess.Popen(COMMAND + args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8")
    lines = queue.Queue()
    readers = [threading.Thread(target=read_lines, args=(stream, name, lines), daemon=True)
               for name, stream in (("stdout", proc.stdout), ("stderr", proc.stderr))]
    output = {"stdout": "", "stderr": ""}
    started = False
    try:
        for reader in readers:
            reader.start()
        while time.monotonic() < deadline:
            try:
                name, line = lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                if name == "stdout":
                    break
                continue
            output[name] += line
            if all(marker in output["stdout"] for marker in expected):
                started = proc.poll() is None
                break
        check(label, started, str(output))
    finally:
        stop_server(proc)
        for reader in readers:
            if reader.ident is not None:
                reader.join(timeout=STOP_TIMEOUT)
        proc.stdout.close()
        proc.stderr.close()


def check_refused(label: str, env: dict[str, str], args: list[str], inspect_output: bool = False) -> None:
    try:
        proc = subprocess.run(COMMAND + args, env=env, capture_output=True, text=True, encoding="utf-8",
                              timeout=START_TIMEOUT)
    except subprocess.TimeoutExpired:
        check(f"{label}: exit 2", False, "server did not exit within 10 seconds")
        return
    check(f"{label}: exit 2", proc.returncode == 2, str(proc.returncode))
    if inspect_output:
        check(f"{label}: stderr names both settings",
              "HWPX_MCP_OPEN" in proc.stderr and "--files-dir" in proc.stderr, proc.stderr)
        check(f"{label}: no startup message", "켜졌습니다" not in proc.stdout, proc.stdout)


with tempfile.TemporaryDirectory(dir=ROOT, prefix="test-open-files-") as folder:
    folder_args = ["--files-dir", folder]
    check_refused("open + --files-dir", child_env("1"), folder_args, inspect_output=True)
    check_refused("open + HWPX_FILES_DIR", child_env("1", folder), [])
    check_starts("open without a folder starts", child_env("1"), [], ("켜졌습니다", "/mcp\n"))   # 주소가 /mcp로 끝남(/mcp/<값> 아님)
    check_starts("key mode + --files-dir starts", child_env(), folder_args,
                 ("읽을 수 있는 폴더", "켜졌습니다"))
    check_starts("HWPX_MCP_OPEN=0 + --files-dir starts", child_env("0"), folder_args,
                 ("읽을 수 있는 폴더", "켜졌습니다"))

finish()
