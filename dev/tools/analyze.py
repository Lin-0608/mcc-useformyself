#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""离线分析工具：用归一化互相关(NCC)在父截屏中定位子模板。

用途：
  1. 反查每张「识别与点击」子图来自哪张「实战预演」父截屏、坐标在哪里；
  2. 给出 1920x1080 -> 1280x720 缩放后的模板与坐标，供 pipeline 使用。
仅用于开发期分析，不参与运行时逻辑。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from _datasets import require_screens, require_screens_and_children  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PARENT_DIR = ROOT / "pictures" / "实战预演"
CHILD_DIR = ROOT / "pictures" / "实战预演的识别与点击"
OUT_DIR = ROOT / "实战预演开发" / "out"


def load_gray(path: Path, scale: float = 1.0) -> np.ndarray:
    img = Image.open(path).convert("RGB")
    if scale != 1.0:
        img = img.resize(
            (max(1, int(round(img.width * scale))), max(1, int(round(img.height * scale)))),
            Image.LANCZOS,
        )
    return np.asarray(img, dtype=np.float32).mean(axis=2)


def ncc_match(image: np.ndarray, template: np.ndarray) -> tuple[int, int, float]:
    """返回 (x, y, score)：模板左上角在 image 中的位置与最大 NCC 分数。"""
    ih, iw = image.shape
    th, tw = template.shape
    if th > ih or tw > iw:
        return -1, -1, -1.0

    # 用 FFT 做互相关（'valid' 模式）
    fh, fw = ih + th, iw + tw
    fimg = np.fft.rfft2(image, s=(fh, fw))
    ftpl = np.fft.rfft2(template[::-1, ::-1], s=(fh, fw))
    corr = np.fft.irfft2(fimg * ftpl, s=(fh, fw))
    # 取 valid 区域：corr[th-1:ih, tw-1:iw]
    corr = corr[th - 1:ih, tw - 1:iw]

    ones = np.ones_like(template, dtype=np.float32)
    fones = np.fft.rfft2(ones, s=(fh, fw))
    s1 = np.fft.irfft2(fimg * fones, s=(fh, fw))[th - 1:ih, tw - 1:iw]  # 局部和
    fimg2 = np.fft.rfft2(image * image, s=(fh, fw))
    s2 = np.fft.irfft2(fimg2 * fones, s=(fh, fw))[th - 1:ih, tw - 1:iw]  # 局部平方和

    n = float(th * tw)
    tmean = float(template.mean())
    tvar = float(((template - tmean) ** 2).sum())
    local_mean = s1 / n
    local_var = np.maximum(s2 - n * local_mean ** 2, 0.0)
    denom = np.sqrt(local_var * tvar)
    denom[denom < 1e-6] = 1e-6
    ncc = (corr - tmean * s1) / denom
    idx = int(np.argmax(ncc))
    y, x = np.unravel_index(idx, ncc.shape)
    return int(x), int(y), float(ncc[y, x])


def main() -> int:
    require_screens_and_children()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    parents = sorted(p for p in PARENT_DIR.glob("[0-9][0-9].png"))
    children = sorted(p for p in CHILD_DIR.glob("*.png"))

    # 为提速：父图统一降到 0.5 倍做粗搜，再在 1.0 倍上精修
    half = {p.stem: load_gray(p, 0.5) for p in parents}
    full_cache: dict[str, np.ndarray] = {}

    rows = []
    for c in children:
        tpl_half = load_gray(c, 0.5)
        best = (None, -1.0, None)
        for p in parents:
            x, y, score = ncc_match(half[p.stem], tpl_half)
            if score > best[1]:
                best = (p.stem, score, (x, y))
        pname, score, (hx, hy) = best
        if pname not in full_cache:
            full_cache[pname] = load_gray(PARENT_DIR / f"{pname}.png")
        img = full_cache[pname]
        tpl = load_gray(c)
        th, tw = tpl.shape
        # 在半分辨率命中点附近 ±6 像素（全分辨率 ±12）精修
        cx, cy = hx * 2, hy * 2
        pad = 12
        x0 = max(0, cx - pad)
        y0 = max(0, cy - pad)
        x1 = min(img.shape[1], cx + pad + tw)
        y1 = min(img.shape[0], cy + pad + th)
        sub = img[y0:y1, x0:x1]
        sx, sy, sscore = ncc_match(sub, tpl)
        fx, fy = x0 + sx, y0 + sy
        rows.append(
            {
                "child": c.name,
                "parent": pname,
                "score": round(sscore, 4),
                "x1080": fx,
                "y1080": fy,
                "w1080": tw,
                "h1080": th,
                "center1080": [fx + tw // 2, fy + th // 2],
                "x720": round(fx * 2 / 3),
                "y720": round(fy * 2 / 3),
                "w720": round(tw * 2 / 3),
                "h720": round(th * 2 / 3),
                "center720": [round((fx + tw / 2) * 2 / 3), round((fy + th / 2) * 2 / 3)],
            }
        )

    print(f"{'child':>10} {'parent':>7} {'score':>7} {'x1080':>6} {'y1080':>6} "
          f"{'w':>5} {'h':>5} {'cx720':>6} {'cy720':>6}")
    for r in rows:
        print(f"{r['child']:>10} {r['parent']:>7} {r['score']:>7.4f} {r['x1080']:>6} "
              f"{r['y1080']:>6} {r['w1080']:>5} {r['h1080']:>5} "
              f"{r['center720'][0]:>6} {r['center720'][1]:>6}")

    (OUT_DIR / "child_locations.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
