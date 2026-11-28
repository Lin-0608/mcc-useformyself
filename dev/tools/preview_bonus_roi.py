#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""预览「关卡加成」页的识别范围：三张随机词条卡被排除，只认底部「确定」。

产物：实战预演开发/out/roi_bonus_page.png
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
LAYOUT = json.loads((ROOT / "maa-cross" / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))
SRC = ROOT / "pictures" / "MuMu-20261128-213539-904.png"
OUT = ROOT / "实战预演开发" / "out" / "roi_bonus_page.png"


def main() -> int:
    if not SRC.is_file():
        print("缺少随机词条示例截图：", SRC)
        print("发布包里带着 pictures/MuMu-20261128-213539-904.png；若已删除，把任意一张")
        print("「关卡加成」页截图按这个文件名放回 pictures/ 即可。")
        return 2
    im = Image.open(SRC).convert("RGB")
    d = ImageDraw.Draw(im, "RGBA")
    # 三张随机词条卡：整块区域标红叉，表示「不参与识别」
    d.rectangle([180, 120, 1080, 548], outline=(255, 60, 60), width=3)
    for x in (250, 640, 1030):
        d.line([(x - 24, 300), (x + 24, 348)], fill=(255, 60, 60), width=6)
        d.line([(x + 24, 300), (x - 24, 348)], fill=(255, 60, 60), width=6)
    d.text((196, 128), "三张随机词条卡：不参与识别", fill=(255, 90, 90))

    # 识别 ROI + 模板框
    roi = LAYOUT["rois"]["10_确定"]
    d.rectangle([roi[0], roi[1], roi[0] + roi[2], roi[1] + roi[3]],
                outline=(0, 255, 120), width=3)
    box = LAYOUT["targets"]["10_确定"]["box720"]
    d.rectangle([box[0], box[1], box[0] + box[2], box[1] + box[3]],
                outline=(0, 200, 255), width=2)
    d.text((roi[0] + 6, roi[1] - 18), f"识别 ROI {roi}", fill=(0, 255, 120))

    im.save(OUT)
    print(OUT, im.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
