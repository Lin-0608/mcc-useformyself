#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""资源加载自检：用真实的 MaaFramework 加载 resource 目录，确认

  1. pipeline JSON（含新增的 rehearsal/实战预演.json）能被解析、节点能查到；
  2. agent/rehearsal/layout.json 里引用的每个模板文件都真实存在。

不连设备、不需要模拟器，可随时复跑。
用法：
  maa-cross/python/python.exe 实战预演开发/tools/check_resource.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "maa-cross"
sys.path.insert(0, str(PROJECT / "agent"))
os.chdir(PROJECT)  # MaaFramework 按 cwd 找 bin/*.dll

from maa.resource import Resource  # noqa: E402

LAYOUT = json.loads((PROJECT / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))
TPL_DIR = PROJECT / "resource" / "image" / "实战预演"


def main() -> int:
    problems: list[str] = []

    # ---- 1. 模板文件齐不齐
    names = set(LAYOUT["targets"].keys())
    names |= {p["template"] for p in LAYOUT["pages"].values()}
    for name in sorted(names):
        if not (TPL_DIR / f"{name}.png").is_file():
            problems.append(f"缺少模板 {name}.png")
    print(f"模板检查：{len(names)} 个引用，目录里 {len(list(TPL_DIR.glob('*.png')))} 个文件")

    # ---- 2. 真框架加载 resource
    res = Resource()
    job = res.post_bundle(str(PROJECT / "resource"))
    job.wait()
    print("resource.post_bundle 完成")
    ok = False
    for node in ("实战预演", "实战预演_模板识别", "首页_出击", "通用_OCR探针"):
        data = res.get_node_data(node)
        if data is None:
            problems.append(f"节点 {node} 未加载")
        elif node.startswith("实战预演"):
            ok = True
            print(f"  节点 {node}: {json.dumps(data, ensure_ascii=False)[:220]}")
    if not ok:
        problems.append("新增的两个节点都没查到")

    # ---- 3. 关键字段语义
    entry = res.get_node_data("实战预演") or {}
    action = entry.get("action") or {}
    param = action.get("param") or {}
    if action.get("type") != "Custom":
        problems.append(f"入口节点 action 不是 Custom：{action.get('type')!r}")
    if param.get("custom_action") != "rehearsal_run":
        problems.append(f"入口节点 custom_action 不对：{param.get('custom_action')!r}")

    if problems:
        print("\n[FAIL]")
        for p in problems:
            print("  -", p)
        return 1
    print("\n[PASS] resource 可加载，入口节点与模板探针就位，模板文件齐全")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
