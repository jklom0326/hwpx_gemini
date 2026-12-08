"""tests/test_*.py(test_round2.py 포함)를 차례로 돌린다. 실패하면 종료 코드 1.

사용(저장소 폴더에서): .venv\\Scripts\\python tests\\run_all.py   (macOS·리눅스: .venv/bin/python tests/run_all.py)
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    failed = []
    for test in sorted(HERE.glob("test_*.py")):
        print(f"== {test.name}", flush=True)
        proc = subprocess.run([sys.executable, str(test)], env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        print(proc.stdout, end="")
        if proc.returncode != 0:
            print(proc.stderr[-2000:], end="")
            failed.append(test.name)
    print("ALL PASSED" if not failed else f"FAILED: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
