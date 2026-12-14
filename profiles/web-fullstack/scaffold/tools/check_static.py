#!/usr/bin/env python3
"""静态门禁：必需文件存在，且 app/tests/tools 语法可编译。

`python3 -m compileall app tests` 在目录缺失时仍可能返回 0，
所以这里先显式核对文件，再编译。
"""

from __future__ import annotations

import compileall
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = [
    "app/server.py",
    "app/db.py",
    "app/schema.py",
    "app/entities.json",
    "app/static/index.html",
    "app/static/app.js",
    "app/static/style.css",
    "tests/test_db.py",
    "tests/e2e_smoke.py",
    "README.md",
    "AGENTS.md",
]


def main() -> int:
    missing = [rel for rel in REQUIRED if not (ROOT / rel).is_file()]
    if missing:
        print("缺少必需文件：" + ", ".join(missing), file=sys.stderr)
        return 1
    ok = True
    for rel in ("app", "tests", "tools"):
        if not compileall.compile_dir(ROOT / rel, quiet=1):
            ok = False
    if not ok:
        print("语法编译失败", file=sys.stderr)
        return 1
    print("静态检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
