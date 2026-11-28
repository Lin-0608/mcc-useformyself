#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""交叉匹配矩阵：检查每个 720p 模板在各屏上会不会「该中的中、不该中的不中」。

重点是避免误命中：例如「放弃」按钮在关卡地图(11/17)和关卡详情(14)上都有，
「返回」箭头在很多页都有，误命中会让状态机提前判到错误页面。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from simulate_game import box720, gray_of, make_screens, template_gray  # noqa: E402
from analyze import ncc_match  # noqa: E402

PAIRS = {
    "01_出击": ["01", "02"],
    "02_活动探索": ["02", "03"],
    "06_实战预演卡": ["03", "04", "05", "06", "07"],
    "07_能力测验": ["07", "08"],
    "08_常规测试卡": ["08", "09", "19"],
    "09_确定": ["09", "10", "14"],
    "10_确定": ["09", "10", "16", "bonus_random"],
    "11_当前编队": ["11", "12", "17"],
    "card_星坠": ["11", "12", "13"],
    "card_沼波": ["12", "13"],
    "card_荧": ["12", "13"],
    "card_进行曲": ["12"],
    "card_随想曲": ["12"],
    "13_1_返回": ["11", "12", "13"],
    "13_2_关卡01": ["11", "12", "14", "17"],
    "14_确定": ["09", "14"],
    "15_进度结算": ["15", "16"],
    "16_确定": ["10", "16", "bonus_random"],
    "09_确定": ["09", "14", "bonus_random"],
    "14_确定": ["09", "14", "bonus_random"],
    "17_放弃": ["11", "14", "17"],
    "18_确定": ["17", "18"],
    "page08_19_右半": ["08", "19", "09"],
    "page12_画布空": ["12", "13"],
    "page13_画布满": ["12", "13"],
}


def main() -> int:
    sharp = float(sys.argv[1]) if len(sys.argv) > 1 else 110.0
    screens = make_screens(sharp)
    print(f"# 画面=父截屏×2/3 + 锐化{sharp:.0f}%  格式: 模板 -> 屏:分数(位置)")
    bad = 0
    for tpl, screen_ids in PAIRS.items():
        tg = template_gray(tpl)
        th, tw = tg.shape
        row = []
        for sid in screen_ids:
            g = gray_of(screens[sid])
            if g.shape[0] < th or g.shape[1] < tw:
                row.append(f"{sid}:too_small")
                continue
            x, y, score = ncc_match(g, tg)
            exp = box720(tpl)
            near = "√" if abs(x - exp[0]) <= 8 and abs(y - exp[1]) <= 8 else " "
            row.append(f"{sid}:{score:.3f}({x},{y}){near}")
        print(f"{tpl:>16} -> " + "  ".join(row))
    print("\n注：√ = 命中位置与 layout.json 记录的包围盒一致（差 ≤8px）")
    return bad


if __name__ == "__main__":
    raise SystemExit(main())
