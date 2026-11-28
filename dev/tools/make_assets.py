#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实战预演素材生成器（开发期工具，不参与运行时）。

数据来源分两类：
  A. 1920x1080 的父截屏 / 子模板 → 统一 ×2/3 成 1280x720（与仓库既有 weekly_*_720.png 同规则）
  B. 新增的 pictures/01.png、02.png 本身就是 1280x720 原生截图：
     01 = 编队规划空画布 + 右侧角色列表；02 = 目标阵型（5 人 / 7 格，其中两张卡各占 2 格）
     这两张直接裁切，不再缩放。

产物：
  1. maa-cross/resource/image/实战预演/*.png   识别模板
  2. maa-cross/agent/rehearsal/layout.json     点击点 / 落点 / 锚点 / 阈值 / 超时

运行期约定：角色卡位置每轮都可能不同，所以「起点」永远取本次识别到的卡片中心，
「终点」是 02.png 目标阵型的固定格心（一卡占两格时取两格并集的中心）。

原始 pictures/ 目录只读、不改动，作为备份。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from _datasets import require_screens, require_screens_and_children  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PARENT = ROOT / "pictures" / "实战预演"           # 1920x1080 父截屏
CHILD = ROOT / "pictures" / "实战预演的识别与点击"  # 1920x1080 子模板
NEW = ROOT / "pictures"                            # 01.png / 02.png：原生 720p
OUT = ROOT / "实战预演开发" / "out"
TPL_DIR = ROOT / "maa-cross" / "resource" / "image" / "实战预演"
LAYOUT_PATH = ROOT / "maa-cross" / "agent" / "rehearsal" / "layout.json"

REF = (1920, 1080)
TARGET = (1280, 720)
SCALE = TARGET[0] / REF[0]  # 2/3

# ---- 编队规划 3x3 画布：1280x720 实测边界（来自 pictures/01.png 的格线亮带）----
CANVAS_COLS = [(192, 337), (351, 494), (508, 651)]
CANVAS_ROWS = [(171, 313), (327, 470), (484, 626)]
CANVAS_CROP = (186, 164, 470, 468)  # 左半画布锚点（x, y, w, h）

# ---- 右侧角色列表（pictures/01.png 实测：3 列 x 4 行，卡 145x105）----
CARD_GRID_X = [778, 945, 1111]        # 每列左边
CARD_GRID_Y = [91, 229, 367, 505]     # 每行上边
CARD_W, CARD_H = 145, 105
CARD_ART_H = 80                       # 只取立绘区，避开「等级.70」数字（升级后仍能认）

# ---- 目标阵型（pictures/02.png）：角色 → 占用的格子 ----
#     星坠 2 格竖排(2+5)；沼波 2 格横排(7+8)；其余单格
FORMATION = [
    {"card": "星坠", "cells": ["2", "5"]},
    {"card": "沼波", "cells": ["7", "8"]},
    {"card": "荧", "cells": ["4"]},
    {"card": "进行曲", "cells": ["6"]},
    {"card": "随想曲", "cells": ["9"]},
]

# 01.png 里 5 张目标角色卡的位置（列, 行）
CARD_SLOTS = {
    "星坠": (0, 0),
    "荧": (1, 0),
    "随想曲": (2, 0),
    "进行曲": (0, 1),
    "沼波": (1, 1),
}


def s720(v: float) -> int:
    return int(round(v * SCALE))


def pt720(x: float, y: float) -> list[int]:
    return [s720(x), s720(y)]


def load_rgb(path: Path) -> Image.Image:
    return Image.open(path).convert("RGB")


def crop_parent(name: str, box) -> Image.Image:
    return load_rgb(PARENT / f"{name}.png").crop(box)


def save720(img: Image.Image, name: str) -> str:
    """1920x1080 素材按项目既有习惯 ×2/3 成 720p。"""
    w = max(1, int(round(img.width * SCALE)))
    h = max(1, int(round(img.height * SCALE)))
    img.resize((w, h), Image.LANCZOS).save(TPL_DIR / f"{name}.png")
    return name


def save_native(img: Image.Image, name: str) -> str:
    """原生 720p 素材直接落盘。"""
    img.save(TPL_DIR / f"{name}.png")
    return name


def cell_boxes() -> dict[str, list[int]]:
    boxes = {}
    for r, (y0, y1) in enumerate(CANVAS_ROWS, start=1):
        for c, (x0, x1) in enumerate(CANVAS_COLS, start=1):
            boxes[str((r - 1) * 3 + c)] = [x0, y0, x1 - x0, y1 - y0]
    return boxes


def cell_center(box) -> list[int]:
    return [box[0] + box[2] // 2, box[1] + box[3] // 2]


def union_center(boxes) -> list[int]:
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return [(x0 + x1) // 2, (y0 + y1) // 2]


def verify_formation_grid(img01: Image.Image, img02: Image.Image) -> None:
    """自证：01（空画布）与 02（目标阵型）逐格像素差，必须正好落在阵型占用的 7 格上。

    用「平均绝对差」而不是亮度均值：暗色立绘（沼波那张横排两格）亮度变化很小，
    但像素差很大，亮度法会漏判。
    """
    g1 = np.asarray(img01.convert("L"), dtype=np.float32)
    g2 = np.asarray(img02.convert("L"), dtype=np.float32)
    filled = []
    for k, (x, y, w, h) in cell_boxes().items():
        sl = (slice(y + 12, y + h - 12), slice(x + 12, x + w - 12))
        if float(np.abs(g2[sl] - g1[sl]).mean()) > 15:
            filled.append(k)
    expect = sorted({c for f in FORMATION for c in f["cells"]}, key=int)
    if sorted(filled, key=int) != expect:
        raise SystemExit(f"画布格位自检失败：02 变亮的格子={filled}，期望={expect}")


def main() -> int:
    require_screens_and_children()
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    layout: dict = {"source": "实战预演开发/tools/make_assets.py", "scale": SCALE}

    new01 = load_rgb(NEW / "01.png")
    new02 = load_rgb(NEW / "02.png")
    if new01.size != TARGET or new02.size != TARGET:
        raise SystemExit(f"01/02 应为 1280x720，实际 {new01.size} / {new02.size}")
    verify_formation_grid(new01, new02)

    # ---------- 1. 子模板（1920x1080 → 720p）----------
    child_map = {
        "01.png": "01_出击",
        "02.png": "02_活动探索",
        "06.png": "06_实战预演卡",
        "07.png": "07_能力测验",
        "08.png": "08_常规测试卡",
        "09.png": "09_确定",
        "10.png": "10_确定",
        "11.png": "11_当前编队",
        "13(1).png": "13_1_返回",
        "13(2).png": "13_2_关卡01",
        "14.png": "14_确定",
        "16.png": "16_确定",
        "17.png": "17_放弃",
        "18.png": "18_确定",
    }
    child_box = {
        "01.png": (1695, 866),
        "02.png": (823, 205),
        "06.png": (774, 297),
        "07.png": (826, 266),
        "08.png": (670, 359),
        "09.png": (1332, 872),
        "10.png": (916, 859),
        "11.png": (249, 878),
        "13(1).png": (50, 34),
        "13(2).png": (316, 484),
        "14.png": (1345, 871),
        "16.png": (917, 865),
        "17.png": (1728, 61),
        "18.png": (1091, 634),
    }

    targets: dict = {}
    for src, tpl in child_map.items():
        img = load_rgb(CHILD / src)
        save720(img, tpl)
        x, y = child_box[src]
        w720, h720 = s720(img.width), s720(img.height)
        targets[tpl] = {
            "source": f"子{src}",
            "center": pt720(x + img.width / 2, y + img.height / 2),
            "box720": [s720(x), s720(y), w720, h720],
            "box1080": [x, y, img.width, img.height],
        }

    # ---------- 2. 角色卡模板（pictures/01.png 原生 720p，只取立绘区）----------
    for name, (col, row) in CARD_SLOTS.items():
        x = CARD_GRID_X[col]
        y = CARD_GRID_Y[row]
        tpl = f"card_{name}"
        save_native(new01.crop((x, y, x + CARD_W, y + CARD_ART_H)), tpl)
        targets[tpl] = {
            "source": f"pictures/01.png 列表 第{row+1}行第{col+1}列（仅立绘区，避开等级数字）",
            "center": [x + CARD_W // 2, y + CARD_ART_H // 2],
            "box720": [x, y, CARD_W, CARD_ART_H],
        }

    # ---------- 3. 页面锚点 ----------
    save720(crop_parent("08", (960, 0, 1920, 1080)), "page08_19_右半")
    save_native(new01.crop((CANVAS_CROP[0], CANVAS_CROP[1],
                            CANVAS_CROP[0] + CANVAS_CROP[2],
                            CANVAS_CROP[1] + CANVAS_CROP[3])), "page12_画布空")
    save_native(new02.crop((CANVAS_CROP[0], CANVAS_CROP[1],
                            CANVAS_CROP[0] + CANVAS_CROP[2],
                            CANVAS_CROP[1] + CANVAS_CROP[3])), "page13_画布满")
    # 只取「进度结算」四个字本身：模板越小匹配越快，且不含每轮都会变的积分数字
    save720(crop_parent("15", (40, 50, 740, 245)), "15_进度结算")
    targets["15_进度结算"] = {
        "source": "父15(40,50,740,245) 仅「进度结算」标题（不含累计积分/立绘）",
        "center": pt720(390, 148),
        "box720": [s720(40), s720(50), s720(700), s720(195)],
    }

    # ---------- 4. 画布格位 + 拖拽计划（01 → 02）----------
    boxes = cell_boxes()
    cells = {k: cell_center(v) for k, v in boxes.items()}
    drags = []
    for item in FORMATION:
        pick = [boxes[c] for c in item["cells"]]
        drags.append(
            {
                "tpl": f"card_{item['card']}",
                "cells": item["cells"],
                "target": union_center(pick),
                "target_box": [
                    min(b[0] for b in pick), min(b[1] for b in pick),
                    max(b[0] + b[2] for b in pick) - min(b[0] for b in pick),
                    max(b[1] + b[3] for b in pick) - min(b[1] for b in pick),
                ],
            }
        )

    thresholds = {
        "11_当前编队": 0.70,     # 「NONE × 5」编队条是半透明底 + 细框，实测 0.884
        "06_实战预演卡": 0.70,    # 卡片随选中状态变亮，留余量
        "15_进度结算": 0.72,     # 结算页有进场动画，阈值放宽一点以「一出现就命中」
        "card_星坠": 0.70,
        "card_沼波": 0.70,
        "card_荧": 0.70,
        "card_进行曲": 0.70,
        "card_随想曲": 0.70,
    }
    fallback_points = {
        "11_当前编队": [113, 627],
    }
    # 搜索 ROI：把匹配面积收小 → 更快、也更不容易误命中
    rois = {
        # 「进度结算」只会出现在左上角
        "15_进度结算": [0, 0, 620, 280],
        # 角色卡只会在右侧列表里
        **{f"card_{n}": [755, 65, 525, 570] for n in CARD_SLOTS},
        # 编队画布固定在左半
        "page12_画布空": [150, 140, 570, 520],
        "page13_画布满": [150, 140, 570, 520],
        # 「关卡加成」页的三张词条卡每局随机，识别只允许看底部「确定」那一块：
        # 这样随机词条怎么变都不影响判定（整页模板在随机词条页只有 0.815 分）
        "10_确定": [556, 546, 208, 158],
        "16_确定": [556, 546, 208, 158],
        # 「关卡详情」页右侧的词条说明也是随机的，只认右下角黄色「确定」
        "09_确定": [860, 538, 420, 165],
        "14_确定": [860, 538, 420, 165],
    }

    layout.update(
        {
            "targets": targets,
            "thresholds": thresholds,
            "fallback_points": fallback_points,
            "rois": rois,
            "pages": {
                "08_19": {"template": "page08_19_右半", "threshold": 0.8},
                "12": {"template": "page12_画布空", "threshold": 0.8},
                "13": {"template": "page13_画布满", "threshold": 0.8},
                "15": {"template": "15_进度结算", "threshold": 0.8},
            },
            "cells": cells,
            "cell_boxes": boxes,
            "drags": drags,
            "carousel": {
                "center": [640, 394],
                "right": [907, 393],
                "left": [373, 393],
                "tol_x": 30,
                "tol_y": 70,
                # 右侧角色列表的滚动用 x：落在第 2/3 列之间的空隙里，避免滚到卡片上把它拿起来
                "char_list_scroll_x": 1100,
            },
            "timing": {
                "click_delay": 0.6,
                "page_timeout": 12.0,
                "drag_hold_ms": 130,
                "drag_duration_ms": 600,
                "carousel_drag_ms": 450,      # 950ms → 450ms：滑动过程时间减半
                "carousel_settle": 0.3,       # 每次滑动后的稳定等待
                "max_carousel_drags": 8,
                "battle_timeout": 240.0,
                "battle_poll": 0.25,          # 结算页轮询间隔
                "card_scan_timeout": 1.2,     # 逐屏找卡时每屏的等待
                "card_scan_max_scrolls": 8,
            },
        }
    )

    # ---------- 5. 清掉过期模板（旧 12_2..12_6 等）----------
    keep = {p + ".png" for p in targets}
    keep |= {v["template"] + ".png" for v in layout["pages"].values()}
    removed = []
    for path in sorted(TPL_DIR.glob("*.png")):
        if path.name not in keep:
            path.unlink()
            removed.append(path.name)

    LAYOUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    LAYOUT_PATH.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "layout.json").write_text(
        json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"模板 {len(keep)} 个，清理过期 {len(removed)} 个：{removed}")
    print("格位中心:", cells)
    print("拖拽计划:", [(d["tpl"], d["cells"], d["target"]) for d in drags])

    # ---------- 6. 预览：01 → 02 的落点核对图 ----------
    for tag, img in (("01", new01), ("02", new02)):
        im = img.copy()
        d = ImageDraw.Draw(im)
        for k, (x, y) in cells.items():
            d.text((x - 4, y - 8), k, fill=(0, 255, 0))
        for drag in drags:
            tx, ty = drag["target"]
            d.line([(tx - 18, ty), (tx + 18, ty)], fill=(255, 60, 60), width=3)
            d.line([(tx, ty - 18), (tx, ty + 18)], fill=(255, 60, 60), width=3)
            d.text((tx + 8, ty + 6), drag["tpl"].replace("card_", ""), fill=(255, 120, 120))
        im.crop((170, 150, 700, 650)).resize((1060, 1000), Image.LANCZOS).save(
            OUT / f"preview_formation_{tag}.png"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
