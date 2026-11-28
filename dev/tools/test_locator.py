#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色卡定位逻辑的单元测试（不需要设备/截图）。

验证 `RehearsalEngine._locate_card` 的搜索策略：
    先就地找 → 找不到就「回列表顶部」（连续上滑）→ 再「逐屏向下扫」→ 找到为止
并验证真的找不到时返回 None（不会瞎返回一个假位置）。

用法：maa-cross/python/python.exe 实战预演开发/tools/test_locator.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "maa-cross" / "agent"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import rehearsal.engine as eng  # noqa: E402

LAYOUT = json.loads((ROOT / "maa-cross" / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))


class StubController:
    def post_screencap(self):
        class Job:
            def wait(self):
                return self

            def get(self):
                return None

        return Job()


class StubTasker:
    stopping = False
    running = True

    def __init__(self):
        self.controller = StubController()


class StubContext:
    def __init__(self):
        self.tasker = StubTasker()


def make_engine(found_after_scrolls: int, swipe_log: list):
    """构造一个引擎，只替换 _wait / _swipe_list（不碰真实设备与识别）。"""
    engine = eng.RehearsalEngine(StubContext(), {"max_rounds": 0})
    state = {"scrolls": 0}

    def fake_wait(name, timeout=None, threshold=None, roi=None, note="", poll=None):
        # 滑动到 found_after_scrolls 次之后才「看见」卡
        if state["scrolls"] >= found_after_scrolls:
            return (900, 240, (830, 200, 140, 80))
        return None

    def fake_swipe(down: bool):
        state["scrolls"] += 1
        swipe_log.append("down" if down else "up")

    engine._wait = fake_wait
    engine._swipe_list = fake_swipe
    return engine, state


def main() -> int:
    failures = []

    # 场景 A：第一屏就有
    log_a = []
    eng_a, state_a = make_engine(0, log_a)
    hit = eng_a._locate_card("card_随想曲")
    if not hit or log_a:
        failures.append(f"场景A（首屏就有）应不滚动直接命中，实际 hit={hit} 滚动={log_a}")

    # 场景 B：要向下翻 2 屏
    log_b = []
    eng_b, state_b = make_engine(6, log_b)
    hit = eng_b._locate_card("card_随想曲")
    if not hit:
        failures.append("场景B（需下翻）没有找到卡")
    ups = log_b.count("up")
    downs = log_b.count("down")
    if ups < 4:
        failures.append(f"场景B 应先回顶部（连续上滑 ≥4 次），实际 up={ups}")
    if downs < 2:
        failures.append(f"场景B 下翻次数不足，实际 down={downs}")
    if log_b[:4] != ["up"] * 4:
        failures.append(f"场景B 的滑动顺序不对：{log_b[:6]}")

    # 场景 C：整份列表都没有 → 必须返回 None（不能瞎给位置）
    log_c = []
    eng_c, state_c = make_engine(999, log_c)
    hit = eng_c._locate_card("card_随想曲")
    if hit is not None:
        failures.append(f"场景C（整表都没有）应返回 None，实际 {hit}")
    if state_c["scrolls"] != 4 + int(LAYOUT["timing"]["card_scan_max_scrolls"]):
        failures.append(f"场景C 应扫完 4 次上滑 + max_scrolls 次下翻，实际 {state_c['scrolls']}")

    if failures:
        print("[FAIL]")
        for f in failures:
            print("  -", f)
        return 1
    print("[PASS] 角色卡定位：首屏命中 / 回顶后下翻找到 / 整表没有时返回 None 三种情况都符合预期")
    print(f"       扫描上限 = 4 次上滑 + {LAYOUT['timing']['card_scan_max_scrolls']} 次下翻，"
          f"每屏等待 {LAYOUT['timing']['card_scan_timeout']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
