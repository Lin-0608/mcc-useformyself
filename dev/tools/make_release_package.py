# -*- coding: utf-8 -*-
"""把 maa-cross 打成「完整可运行包」（含运行时），用于 GitHub Release 资产。

与上游 MaaCrossCoreX-win-x64-v1.0.5.zip 同口径：解压即用，不含调试产物与本机状态。

排除：
  debug/  logs/  screenshots/            运行期日志与调试截图
  config/instances/  config/device_identity.json  config/config.json
  config/task_memory/  config/resource_stats/     本机状态（设备地址/账号缓存）
  __pycache__/  *.pyc  *.log

用法：
  python 实战预演开发/tools/make_release_package.py [输出zip]
"""

from __future__ import annotations

import os
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "maa-cross"
DEFAULT_OUT = ROOT / "_release" / "mcc-win-x64.zip"
PREFIX = "mcc-win-x64/"

EXCLUDE_DIRS = {
    "debug", "logs", "screenshots",
    "instances", "task_memory", "resource_stats", "__pycache__",
}
EXCLUDE_FILES = {
    "device_identity.json", "config.json",
}
EXCLUDE_SUFFIX = (".pyc", ".log")


def skip(path: Path, rel: Path) -> bool:
    parts = set(rel.parts[:-1])
    if parts & EXCLUDE_DIRS:
        return True
    if path.is_dir():
        return path.name in EXCLUDE_DIRS
    if path.name in EXCLUDE_FILES and "config" in rel.parts:
        return True
    return path.name.endswith(EXCLUDE_SUFFIX)


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    files = 0
    total = 0
    t0 = time.time()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(SRC.rglob("*")):
            rel = path.relative_to(SRC)
            if skip(path, rel):
                continue
            if not path.is_file():
                continue
            zf.write(path, PREFIX + rel.as_posix())
            files += 1
            total += path.stat().st_size
            if files % 2000 == 0:
                print(f"  ... {files} 个文件 / 已扫 {total/1048576:.0f} MB 源数据", flush=True)

    size = out.stat().st_size
    print(f"[+] 打包完成: {out}")
    print(f"    条目 {files} 个，源数据 {total/1048576:.1f} MB，zip {size/1048576:.1f} MB，用时 {time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
