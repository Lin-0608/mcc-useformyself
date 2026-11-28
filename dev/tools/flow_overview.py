#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把「实战预演」每一步的点击点 / 拖拽路径画到对应父截屏上，输出一张流程总览图。

产物：实战预演开发/out/flow_overview.png
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from _datasets import require_screens, require_screens_and_children  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PARENT = ROOT / "pictures" / "实战预演"
LAYOUT = json.loads((ROOT / "maa-cross" / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))
OUT = ROOT / "实战预演开发" / "out"
SCALE = 2 / 3
TILE_W = 620
TILE_H = int(TILE_W * 9 / 16)
RED = (255, 60, 60)
YELLOW = (255, 220, 0)
CYAN = (0, 255, 255)
GREEN = (0, 255, 120)


def font(size: int):
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        for base in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts")):
            p = base / name
            if p.is_file():
                try:
                    return ImageFont.truetype(str(p), size)
                except Exception:  # noqa: BLE001
                    pass
    return ImageFont.load_default()


F_TITLE = font(22)
F_SMALL = font(16)


def to1080(pt):
    return (pt[0] / SCALE, pt[1] / SCALE)


def mark_click(d: ImageDraw.ImageDraw, name: str, label: str):
    item = LAYOUT["targets"].get(name)
    if not item:
        return
    cx, cy = to1080(item["center"])
    r = 34
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RED, width=7)
    d.line([(cx - r - 26, cy), (cx - r, cy)], fill=RED, width=5)
    d.text((cx - r - 20, cy - 60), label, fill=RED, font=F_SMALL)


def tile(step_no: str, screen: str, caption: str, marks, path: Path | None = None) -> Image.Image:
    img = Image.open(path or (PARENT / f"{screen}.png")).convert("RGB")
    d = ImageDraw.Draw(img)
    marks(d)
    d.rectangle([0, 0, 560, 62], fill=(0, 0, 0))
    d.text((10, 6), f"{step_no}  {caption}", fill=YELLOW, font=F_TITLE)
    return img.resize((TILE_W, TILE_H), Image.LANCZOS)


def carousel_marks(d):
    c = LAYOUT["carousel"]
    x1, y1 = to1080(c["right"])
    x2, _ = to1080(c["center"])
    d.line([(x1, y1), (x2, y1)], fill=CYAN, width=9)
    d.ellipse([x2 - 16, y1 - 16, x2 + 16, y1 + 16], fill=CYAN)
    d.text((min(x1, x2) + 20, y1 - 90), "按住滑动 → 居中位置", fill=CYAN, font=F_SMALL)


def formation_marks(d):
    """01 -> 02：5 张卡从「本次识别到的位置」拖到目标阵型的固定格心（一卡两格取合并中心）。"""
    order = LAYOUT["drags"]
    for drag in order:
        sx, sy = LAYOUT["targets"][drag["tpl"]]["center"]  # 原生 720p，无需换算
        cx, cy = drag["target"]
        d.line([(sx, sy), (cx, cy)], fill=GREEN, width=6)
        d.ellipse([sx - 12, sy - 12, sx + 12, sy + 12], outline=GREEN, width=4)
        d.ellipse([cx - 16, cy - 16, cx + 16, cy + 16], outline=GREEN, width=5)
        d.text((cx + 18, cy - 20), "+".join(drag["cells"]), fill=GREEN, font=F_SMALL)
    for num, pt in LAYOUT["cells"].items():
        d.text((pt[0] - 6, pt[1] + 26), num, fill=(190, 190, 190), font=F_SMALL)


def center_marks(d):
    cx, cy = 1280 / SCALE / 2, 720 / SCALE / 2
    d.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], outline=RED, width=7)


def main() -> int:
    require_screens()
    steps = [
        ("①", "01", "识别主界面 → 点「出击」", lambda d: mark_click(d, "01_出击", "出击")),
        ("②", "02", "点「活动探索」页签", lambda d: mark_click(d, "02_活动探索", "活动探索")),
        ("③", "05", "06 未居中：按住右侧模块中心滑到居中", carousel_marks),
        ("③", "06", "06 居中后点卡片 → 父07", lambda d: mark_click(d, "06_实战预演卡", "实战预演卡")),
        ("④", "07", "点「能力测验」→ 父08", lambda d: mark_click(d, "07_能力测验", "能力测验")),
        ("⑤", "08", "点「常规测试」卡片 → 父09", lambda d: mark_click(d, "08_常规测试卡", "常规测试")),
        ("⑥", "09", "点「确定」→ 父10", lambda d: mark_click(d, "09_确定", "确定")),
        ("⑦", "10", "点「确定」（关卡加成）→ 父11", lambda d: mark_click(d, "10_确定", "确定")),
        ("⑧", "11", "点「当前编队」→ 父12", lambda d: mark_click(d, "11_当前编队", "当前编队")),
        ("⑨", "01", "按住滑动上阵：01 空画布 → 02 目标阵型（星坠 2+5、沼波 7+8）",
         formation_marks),
        ("⑩", "02", "上阵完成（与 02 一致）→ 点「返回」→ 父11",
         lambda d: mark_click(d, "13_1_返回", "返回")),
        ("⑪", "11", "点「关卡01」→ 父14", lambda d: mark_click(d, "13_2_关卡01", "关卡01")),
        ("⑫", "14", "点「确定」开战 → 等父15 结算", lambda d: mark_click(d, "14_确定", "确定")),
        ("⑬", "15", "点屏幕中心 → 父16", center_marks),
        ("⑭", "16", "点「确定」→ 父17", lambda d: mark_click(d, "16_确定", "确定")),
        ("⑮", "17", "点「放弃」→ 父18", lambda d: mark_click(d, "17_放弃", "放弃")),
        ("⑯", "18", "点弹窗「确定」→ 父19（=08）", lambda d: mark_click(d, "18_确定", "确定")),
        ("⑰", "19", "回到能力测验页 → 循环 ⑤～⑰ 直到停止", lambda d: mark_click(d, "08_常规测试卡", "常规测试")),
    ]
    cols = 3
    rows = (len(steps) + cols - 1) // cols
    pad = 8
    sheet = Image.new("RGB", (cols * (TILE_W + pad) + pad, rows * (TILE_H + pad) + pad + 54), "#0b0b0f")
    dd = ImageDraw.Draw(sheet)
    dd.text((16, 14), "实战预演：点击点（红圈）/ 拖拽路径（青·绿）/ 编队落点（绿圈中的 1~9 号位）",
            fill=(255, 255, 255), font=F_TITLE)
    for i, (no, screen, caption, marks) in enumerate(steps):
        path = None
        if no in ("⑨", "⑩"):
            path = ROOT / "pictures" / f"{screen}.png"  # 原生 720p 的 01.png / 02.png
        im = tile(no, screen, caption, marks, path)
        x = pad + (i % cols) * (TILE_W + pad)
        y = 54 + pad + (i // cols) * (TILE_H + pad)
        sheet.paste(im, (x, y))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "flow_overview.png"
    sheet.save(path)
    print(path, sheet.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
