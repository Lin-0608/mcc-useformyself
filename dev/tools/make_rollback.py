#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「回滚包」：把本次续开发对既有文件的最小改动摘除，产出原始版本备份。

产物（maa-cross/backup/）：
  interface.json.orig   ← 去掉「实战预演」task 与「实战预演_运行参数」选项（重新序列化，语义等价）
  main.py.orig          ← 去掉两行注册
  default.json.orig     ← 改动前的 UI 任务缓存（直接取自 实战预演开发/out/default.json.bak）

只写备份文件，不改运行中的文件。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "maa-cross"
BACKUP = PROJECT / "backup"


def main() -> int:
    BACKUP.mkdir(parents=True, exist_ok=True)

    # ---- interface.json
    iface = json.loads((PROJECT / "interface.json").read_text(encoding="utf-8"))
    iface["task"] = [t for t in iface["task"] if t.get("name") != "实战预演"]
    iface["option"].pop("实战预演_运行参数", None)
    (BACKUP / "interface.json.orig").write_text(
        json.dumps(iface, ensure_ascii=False, indent=4) + "\n", encoding="utf-8"
    )
    print(f"interface.json.orig：{len(iface['task'])} 个任务 / {len(iface['option'])} 个选项")

    # ---- main.py
    mp = PROJECT / "agent" / "main.py"
    src = mp.read_text(encoding="utf-8")
    src2 = src.replace("from rehearsal import RehearsalAction\n", "")
    src2 = src2.replace('AgentServer.custom_action("rehearsal_run")(RehearsalAction)\n', "")
    if src2 == src:
        print("[WARN] main.py 里没找到注册行（可能已回滚）")
    compile(src2, str(mp), "exec")
    (BACKUP / "main.py.orig").write_text(src2, encoding="utf-8")
    print("main.py.orig 写好")

    # ---- UI 任务缓存
    bak = ROOT / "实战预演开发" / "out" / "default.json.bak"
    if bak.is_file():
        shutil.copy2(bak, BACKUP / "default.json.orig")
        print("default.json.orig 写好（改动前原样）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
