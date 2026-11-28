# -*- coding: utf-8 -*-
"""源素材目录的统一检查。

仓库/发布包里**没有**包含 1920x1080 的原始截图（约 46MB）：
    pictures/实战预演/                父截屏（01.png … 19.png）
    pictures/实战预演的识别与点击/      子模板（01.png … 18.png）
没有它们时，依赖这些素材的工具应当给出可读的提示，而不是抛 Traceback。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PICTURES = ROOT / "pictures"
PARENT_DIR = PICTURES / "实战预演"
CHILD_DIR = PICTURES / "实战预演的识别与点击"


def require_screens() -> None:
    """父截屏目录缺失时友好退出。"""
    if not PARENT_DIR.is_dir():
        _fail([PARENT_DIR])


def require_screens_and_children() -> None:
    """父截屏 + 子模板目录都要（重新生成素材时用）。"""
    missing = [p for p in (PARENT_DIR, CHILD_DIR) if not p.is_dir()]
    if missing:
        _fail(missing)


def _fail(missing: list[Path]) -> None:
    print("缺少源素材目录，无法运行该工具：")
    for path in missing:
        print("  -", path)
    print()
    print("仓库和发布包为了体积没有包含这两份 1920x1080 原始截图（约 46MB）。")
    print("把原始素材按上面的路径放回 pictures/ 下即可；")
    print("只查看/使用识别模板的话不需要它们（resource/image/实战预演/ 里已有生成好的 720p 模板）。")
    raise SystemExit(2)
