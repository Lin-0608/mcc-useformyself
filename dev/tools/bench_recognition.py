#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用真 MaaFramework 量「模板识别到底多快」，顺带验证模板在 720p 上的实得分。

为什么需要它：「进度结算页识别反应慢」可能是 ①模板匹配本身慢、②阈值太高只能等动画结束、
③轮询间隔太大。②③ 已按代码改过，①用这个脚本量：把某张父截屏 ×2/3 成 720p 当静态画面，
用 CustomController（纯 Python 假控制器，不连设备）喂给 Tasker，反复跑 `实战预演_模板识别`。

用法：
  maa-cross/python/python.exe 实战预演开发/tools/bench_recognition.py                 # 15 ⇒ 15_进度结算
  maa-cross/python/python.exe 实战预演开发/tools/bench_recognition.py 09 09_确定
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "maa-cross"
os.chdir(PROJECT)  # MaaFramework 按 cwd 找 bin/*.dll

from maa.controller import CustomController  # noqa: E402
from maa.resource import Resource  # noqa: E402
from maa.tasker import Tasker  # noqa: E402
from _datasets import require_screens, require_screens_and_children  # noqa: E402

LAYOUT = json.loads((PROJECT / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))
PROBE = "实战预演_模板识别"


class StaticController(CustomController):
    """屏幕内容固定为一张 720p 图片；点击/滑动只记录不执行。"""

    def __init__(self, frame: np.ndarray):
        self._frame = frame
        self.clicks: list[tuple[int, int]] = []
        super().__init__()

    def connect(self) -> bool:
        return True

    def request_uuid(self) -> str:
        return "rehearsal-bench-0001"

    def start_app(self, intent: str) -> bool:
        return True

    def stop_app(self, intent: str) -> bool:
        return True

    def screencap(self) -> np.ndarray:
        return self._frame

    def click(self, x: int, y: int) -> bool:
        self.clicks.append((int(x), int(y)))
        return True

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        return True

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        return True

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        return True

    def touch_up(self, contact: int) -> bool:
        return True

    def click_key(self, keycode: int) -> bool:
        return True

    def input_text(self, text: str) -> bool:
        return True

    def key_down(self, keycode: int) -> bool:
        return True

    def key_up(self, keycode: int) -> bool:
        return True


def load_frame(screen: str) -> np.ndarray:
    img = Image.open(ROOT / "pictures" / "实战预演" / f"{screen}.png").convert("RGB")
    return np.asarray(img.resize((1280, 720), Image.LANCZOS), dtype=np.uint8)


def main() -> int:
    require_screens()
    screen = sys.argv[1] if len(sys.argv) > 1 else "15"
    tpl = sys.argv[2] if len(sys.argv) > 2 else "15_进度结算"
    threshold = float(LAYOUT["thresholds"].get(tpl, 0.78))

    res = Resource()
    res.post_bundle(str(PROJECT / "resource")).wait()
    ctrl = StaticController(load_frame(screen))
    ctrl.post_connection().wait()
    tasker = Tasker()
    if not tasker.bind(res, ctrl):
        raise SystemExit("tasker.bind 失败")

    roi = LAYOUT.get("rois", {}).get(tpl) or [0, 0, 1280, 720]
    override = {
        PROBE: {
            "recognition": "TemplateMatch",
            "template": [f"实战预演/{tpl}.png"],
            "threshold": threshold,
            "roi": roi,
        }
    }
    tasker.post_task(PROBE, override).wait()  # 预热

    costs, scores, hits = [], [], 0
    for _ in range(15):
        t0 = time.perf_counter()
        task_detail = tasker.post_task(PROBE, override).wait().get()
        costs.append((time.perf_counter() - t0) * 1000)
        reco = None
        if task_detail is not None and getattr(task_detail, "nodes", None):
            reco = task_detail.nodes[0].recognition
        if reco is not None and reco.best_result is not None:
            scores.append(float(getattr(reco.best_result, "score", 0.0)))
            hits += 1 if reco.hit else 0

    print(f"画面 = pictures/实战预演/{screen}.png（×2/3 → 720p）  模板 = {tpl}"
          f"（阈值 {threshold}，ROI {roi}）")
    print(f"单次识别耗时：均值 {statistics.mean(costs):.1f}ms  最小 {min(costs):.1f}ms  "
          f"最大 {max(costs):.1f}ms  命中 {hits}/15")
    if scores:
        print("匹配分：" + ", ".join(f"{s:.3f}" for s in scores))
    print("真机截图约 260ms/次；截图 + 识别 + 轮询间隔 就是一轮的周期")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
