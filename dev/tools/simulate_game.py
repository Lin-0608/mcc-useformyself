#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实战预演离线联调器：把 pictures/ 里的父截屏当作「游戏画面」，把状态机跑一遍。

为什么需要它：真机只有一台，流程有 20 多个「识别 → 点击/按住滑动 → 等下一屏」步骤，
用离线模拟可以先把「模板能不能认出来 / 点击点是否落在控件里 / 落点是否在标号格子里 /
循环与停止信号是否正确」全部验一遍，再上机。

模拟规则（全部来自任务要求.txt 第 8 条 + 实测坐标）：
  * 画面：父截屏 ×2/3 成 1280x720（可加锐化，模拟真机 720p 渲染差异）
  * 识别：numpy NCC 复现 TemplateMatch（阈值 / ROI / 取最优点）
  * 点击：必须落在该屏对应控件的真实包围盒内，否则记「空点」，画面不变
  * 按住滑动：起点必须落在卡片/角色卡内，终点必须落在目标格子内，否则记「无效拖拽」

用法：
  maa-cross/python/python.exe 实战预演开发/tools/simulate_game.py --rounds 2
  maa-cross/python/python.exe 实战预演开发/tools/simulate_game.py --rounds 0 --stop-after 40
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "maa-cross" / "agent"))
sys.path.insert(0, str(TOOLS))

from analyze import ncc_match  # noqa: E402  复用离线 NCC

import rehearsal.engine as engine  # noqa: E402
from _datasets import require_screens, require_screens_and_children  # noqa: E402

PARENT = ROOT / "pictures" / "实战预演"
TPL_DIR = ROOT / "maa-cross" / "resource" / "image" / "实战预演"
LAYOUT = json.loads((ROOT / "maa-cross" / "agent" / "rehearsal" / "layout.json").read_text("utf-8"))
SCREEN_SIZE = (1280, 720)
SCALE = 2 / 3


# ---------------------------------------------------------------- 画面准备
def make_screens(sharp: float) -> dict[str, np.ndarray]:
    """拼出 720p 画面：父截屏 ×2/3（可锐化）；12/13 直接用原生 720p 的 01.png / 02.png。"""
    screens = {}
    for name in [f"{i:02d}" for i in range(1, 20)]:
        img = Image.open(PARENT / f"{name}.png").convert("RGB")
        img = img.resize(SCREEN_SIZE, Image.LANCZOS)
        if sharp > 0:
            img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=int(sharp), threshold=2))
        rgb = np.asarray(img, dtype=np.uint8)
        screens[name] = rgb[:, :, ::-1].copy()  # 与 MaaFramework 一致：BGR
    # 编队规划：空画布 = 01.png，目标阵型 = 02.png（原生 720p，不缩放不锐化）
    for screen_id, file_name in (("12", "01"), ("13", "02")):
        rgb = np.asarray(Image.open(PARENT.parent / f"{file_name}.png").convert("RGB"),
                         dtype=np.uint8)
        screens[screen_id] = rgb[:, :, ::-1].copy()
    # 「关卡加成」页的另一份实例：三张词条卡与父10 完全不同（洞悉/磐石/反攻），
    # 用来验证「随机词条不影响识别」
    bonus = ROOT / "pictures" / "MuMu-20261128-213539-904.png"
    if bonus.is_file():
        rgb = np.asarray(Image.open(bonus).convert("RGB"), dtype=np.uint8)
        screens["bonus_random"] = rgb[:, :, ::-1].copy()
    return screens


def shift_card_list(screens: dict[str, np.ndarray], dx: int, dy: int) -> None:
    """把父12 右侧角色列表整体平移 (dx,dy)，模拟「每轮卡片位置不一样」。"""
    img = Image.fromarray(screens["12"][:, :, ::-1])
    region = img.crop((770, 80, 1280, 720))
    canvas = img.copy()
    canvas.paste(Image.new("RGB", (510, 640), (0, 0, 0)), (770, 80))
    canvas.paste(region, (770 + dx, 80 + dy))
    arr = np.asarray(canvas, dtype=np.uint8)
    screens["12"] = arr[:, :, ::-1].copy()


TEMPLATES: dict[str, np.ndarray] = {}


def template_gray(name: str) -> np.ndarray:
    if name not in TEMPLATES:
        img = Image.open(TPL_DIR / f"{name}.png").convert("RGB")
        TEMPLATES[name] = np.asarray(img, dtype=np.float32).mean(axis=2)
    return TEMPLATES[name]


def gray_of(image_bgr: np.ndarray) -> np.ndarray:
    return image_bgr[:, :, ::-1].astype(np.float32).mean(axis=2)


def box720(name: str) -> list[int]:
    item = LAYOUT["targets"].get(name)
    if not item:
        return [0, 0, 1280, 720]
    if "box720" in item:  # 原生 720p 素材（角色卡 / 进度结算 / 画布锚点）
        return list(item["box720"])
    x, y, w, h = item["box1080"]
    return [int(round(x * SCALE)), int(round(y * SCALE)),
            int(round(w * SCALE)), int(round(h * SCALE))]


def center720(name: str) -> tuple[int, int]:
    x, y, w, h = box720(name)
    return x + w // 2, y + h // 2


def inside(pt, box, pad=0) -> bool:
    x, y, w, h = box
    return box[0] - pad <= pt[0] <= x + w + pad and box[1] - pad <= pt[1] <= y + h + pad


# ---------------------------------------------------------------- 模拟“游戏”
class MockGame:
    """按需求第 8 条的页面顺序推进；点击/拖拽有效性用真实包围盒判定。"""

    TARGETS = {
        "01": [("01_出击", "02")],
        "02": [("02_活动探索", "03")],
        "06": [("06_实战预演卡", "07")],
        "07": [("07_能力测验", "08")],
        "08": [("08_常规测试卡", "09")],
        "19": [("08_常规测试卡", "09")],
        "09": [("09_确定", "10")],
        "10": [("10_确定", "11")],
        "11": [("11_当前编队", "12"), ("13_2_关卡01", "14")],
        "13": [("13_1_返回", "11")],
        "14": [("14_确定", "15")],
        "16": [("16_确定", "17")],
        "17": [("17_放弃", "18")],
        "18": [("18_确定", "19")],
    }
    CAROUSEL_NEXT = {"03": "04", "04": "05", "05": "06"}

    def __init__(self, screens, rounds_stop_after: int | None = None, verbose: bool = True,
                 card_shift=(0, 0)):
        self.screens = screens
        self.card_shift = card_shift
        self.screen = "01"
        self.shot_serial = 0
        self.battle_left = 0
        self._pending = None
        self.formation_done: dict[str, str] = {}
        self.actions: list[str] = []
        self.invalid: list[str] = []
        self.verbose = verbose
        self._touch_path: list[tuple[int, int]] = []
        self._match_cache: dict = {}
        self.rounds_entered: list[int] = []
        self.max_actions = rounds_stop_after

    # ---- 识别（复现 TemplateMatch 语义）
    def match(self, tpl_name: str, image_bgr: np.ndarray, threshold: float, roi):
        key = (self.shot_serial, tpl_name, round(threshold, 4), tuple(roi))
        if key in self._match_cache:
            return self._match_cache[key]
        rx, ry, rw, rh = [int(v) for v in roi]
        region = gray_of(image_bgr)[ry:ry + rh, rx:rx + rw]
        tpl = template_gray(tpl_name)
        th, tw = tpl.shape
        result = None
        if region.shape[0] >= th and region.shape[1] >= tw:
            x, y, score = ncc_match(region, tpl)
            if score >= threshold:
                result = (rx + x + tw // 2, ry + y + th // 2, (rx + x, ry + y, tw, th), score)
        self._match_cache[key] = result
        return result

    # ---- 截图
    def screencap(self):
        self.shot_serial += 1
        if self.battle_left > 0:
            self.battle_left -= 1
            if self.battle_left == 0 and self._pending:
                self.screen = self._pending
                self._pending = None
                self._log(f"画面 → {self.screen} 进度结算（战斗结束）")
        return self.screens[self.screen]

    # ---- 点击
    def click(self, x: int, y: int):
        pt = (int(x), int(y))
        self.actions.append(f"click {self.screen} ({x},{y})")
        if self.screen == "15":
            self.screen = "16"
            self._log(f"点结算页中心 → 16")
            return
        if self.screen in ("03", "04", "05"):
            self.invalid.append(f"在 {self.screen} 上点击而不是拖拽：{pt}")
            return
        for target, nxt in self.TARGETS.get(self.screen, []):
            if inside(pt, box720(target)):
                self._log(f"{self.screen}: 点中 {target} → {nxt}")
                if nxt == "15":
                    # 开战：先播几帧「战斗/旧页面」，再切到进度结算，验证任务真的在轮询等待
                    self.battle_left = 3
                    self._pending = "15"
                else:
                    self.screen = nxt
                    if nxt == "12":
                        self.formation_done = {}  # 每次进编队规划都是新的空画布
                    if nxt == "09":
                        self.rounds_entered.append(len(self.rounds_entered) + 1)
                return
        self.invalid.append(f"{self.screen} 上点击 {pt} 没有落在任何控件里")

    # ---- 触摸 / 滑动
    def touch_down(self, x, y):
        self._touch_path = [(int(x), int(y))]

    def touch_move(self, x, y):
        if self._touch_path:
            self._touch_path.append((int(x), int(y)))

    def touch_up(self):
        if self._touch_path:
            self._drag(self._touch_path[0], self._touch_path[-1])
        self._touch_path = []

    def swipe(self, x1, y1, x2, y2):
        self._drag((int(x1), int(y1)), (int(x2), int(y2)))

    def _drag(self, begin, end):
        self.actions.append(f"drag {self.screen} {begin}->{end}")
        if self.screen in self.CAROUSEL_NEXT:
            ok = 600 <= begin[0] <= 1260 and 120 <= begin[1] <= 640 and abs(end[0] - 640) <= 45
            if ok:
                nxt = self.CAROUSEL_NEXT[self.screen]
                self._log(f"{self.screen}: 卡片拖到居中 → {nxt}")
                self.screen = nxt
            else:
                self.invalid.append(f"{self.screen} 拖拽无效：{begin}->{end}")
            return
        if self.screen == "12":
            self._formation_drag(begin, end)
            return
        self.invalid.append(f"{self.screen} 上不该有拖拽：{begin}->{end}")

    def card_box(self, name: str) -> list[int]:
        x, y, w, h = box720(name)
        dx, dy = self.card_shift
        return [x + dx, y + dy, w, h]

    def _formation_drag(self, begin, end):
        cards = {d["tpl"]: d for d in LAYOUT["drags"]}
        hit_card = next((n for n in cards if inside(begin, self.card_box(n))), None)
        if hit_card is None:
            # 落在卡间空隙的竖直滑动是「滚动列表」，不是拖卡
            if abs(end[1] - begin[1]) > abs(end[0] - begin[0]) and begin[0] > 755:
                self._log(f"12: 右侧列表滚动 {begin}->{end}")
                return
            self.invalid.append(f"12 拖拽起点 {begin} 不在任何角色卡内（卡片位置={self.card_shift}）")
            return
        bx, by, bw, bh = self.card_box(hit_card)
        cx, cy = bx + bw // 2, by + bh // 2
        if abs(begin[0] - cx) > 12 or abs(begin[1] - cy) > 12:
            self.invalid.append(
                f"12 {hit_card} 起点 {begin} 不是识别到的卡片中心 {(cx, cy)}（疑似用了旧坐标）")
            return
        if hit_card in self.formation_done:
            self.invalid.append(f"12 角色卡 {hit_card} 被重复上阵")
            return
        spec = cards[hit_card]
        target = tuple(spec["target"])
        if abs(end[0] - target[0]) > 45 or abs(end[1] - target[1]) > 45:
            self.invalid.append(
                f"12 {hit_card} 落点 {end} 偏离 {spec['cells']} 号位合并中心 {target} 太远")
            return
        self.formation_done[hit_card] = "+".join(spec["cells"])
        self._log(f"12: {hit_card} 上阵到 {spec['cells']}（{len(self.formation_done)}/5）")
        if len(self.formation_done) == 5:
            self.screen = "13"
            self._log("12: 5/5 上阵完成 → 13")

    def _log(self, msg):
        if self.verbose:
            print(f"    [game] {msg}")


# -------------------------------------------------------------- 假 Context
class FakeJob:
    def __init__(self, value=None):
        self._value = value

    def wait(self):
        return self

    def get(self):
        return self._value


class FakeController:
    def __init__(self, game: MockGame):
        self.game = game

    def post_screencap(self):
        return FakeJob(self.game.screencap())

    def post_click(self, x, y, contact=0, pressure=1):
        self.game.click(x, y)
        return FakeJob()

    def post_swipe(self, x1, y1, x2, y2, duration, contact=0, pressure=1):
        self.game.swipe(x1, y1, x2, y2)
        return FakeJob()

    def post_touch_down(self, x, y, contact=0, pressure=1):
        self.game.touch_down(x, y)
        return FakeJob()

    def post_touch_move(self, x, y, contact=0, pressure=1):
        self.game.touch_move(x, y)
        return FakeJob()

    def post_touch_up(self, contact=0):
        self.game.touch_up()
        return FakeJob()


class FakeTasker:
    def __init__(self, game: MockGame):
        self.controller = FakeController(game)
        self.stopping = False
        self.running = True
        self.game = game


class FakeDetail:
    def __init__(self, hit=None):
        self.hit = hit is not None
        self.box = hit[2] if hit else None
        self.best_result = None if hit is None else type("Best", (), {"box": hit[2]})


class FakeContext:
    def __init__(self, game: MockGame):
        self.game = game
        self.tasker = FakeTasker(game)

    def run_recognition(self, entry, image, pipeline_override=None):
        node = (pipeline_override or {}).get(entry) or {}
        tpl = node.get("template") or []
        name = Path(tpl[0]).stem if tpl else ""
        hit = self.game.match(name, image, float(node.get("threshold", 0.8)),
                              node.get("roi") or [0, 0, 1280, 720])
        return FakeDetail(hit)

    def run_task(self, entry, pipeline_override=None):
        self.game._log(f"run_task({entry})")
        return None


# ------------------------------------------------------------------- 跑测试
def main() -> int:
    require_screens()
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=2, help="max_rounds 参数；0=不限")
    ap.add_argument("--stop-after", type=int, default=0, help="执行多少步后模拟 UI 停止")
    ap.add_argument("--sharp", type=float, default=110.0, help="锐化强度，模拟真机 720p 渲染")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--log", action="store_true", help="打印任务侧 info 日志")
    ap.add_argument("--random-bonus", action="store_true",
                    help="把关卡加成页（10/16）换成另一份随机词条截图，验证随机词条不影响识别")
    ap.add_argument("--shift-cards", action="store_true",
                    help="把角色列表整体平移(18,16)，验证拖拽起点用的是本次识别到的中心")
    args = ap.parse_args()

    import logging

    logging.basicConfig(
        level=logging.WARNING if (args.quiet or not args.log) else logging.INFO,
        format="    [task] %(levelname)s %(message)s",
    )

    # 让测试几秒跑完：把 sleep 压到 1/60
    real_sleep = time.sleep
    time.sleep = lambda sec: real_sleep(min(0.004, max(0.0, sec) * 0.02))

    screens = make_screens(args.sharp)
    shift = (18, 16) if args.shift_cards else (0, 0)
    if args.random_bonus and "bonus_random" in screens:
        screens["10"] = screens["bonus_random"]
        screens["16"] = screens["bonus_random"]
    if args.shift_cards:
        shift_card_list(screens, *shift)
    game = MockGame(screens, verbose=not args.quiet, card_shift=shift)
    ctx = FakeContext(game)
    params = {"max_rounds": args.rounds, "battle_timeout": 240}

    stop_at = args.stop_after
    if stop_at:
        calls = {"n": 0}
        orig_screencap = game.screencap

        def counting_screencap():
            calls["n"] += 1
            if calls["n"] > stop_at:
                if not ctx.tasker.stopping:
                    game.stop_action_index = len(game.actions)
                ctx.tasker.stopping = True
                ctx.tasker.running = False
            return orig_screencap()

        game.screencap = counting_screencap

    class Argv:
        custom_action_param = json.dumps(params)

    t0 = time.monotonic()
    ok = engine.RehearsalAction().run(ctx, Argv())  # 走真实入口（含 ActionStopped 处理）
    cost = time.monotonic() - t0

    print("\n=== 模拟结果 ===")
    print(f"返回={ok}  用时={cost:.1f}s  到达过的轮次={len(game.rounds_entered)}  "
          f"动作数={len(game.actions)}")
    print(f"每轮上阵记录={game.formation_done}")

    problems = list(game.invalid)
    if args.stop_after:
        # 停止信号：应当以「收到停止」结束，而不是跑完整个流程
        if ok:
            problems.append("停止信号后不应返回 True（应视为被停止）")
        if len(game.rounds_entered) > 2:
            problems.append(f"停止信号后仍继续刷了 {len(game.rounds_entered)} 轮")
        after = len(game.actions) - getattr(game, "stop_action_index", len(game.actions))
        if after > 1:
            problems.append(f"停止信号后仍操作了设备 {after} 次（应 ≤1 次在途动作）")
    else:
        expect_rounds = args.rounds if args.rounds else 1
        if not ok:
            problems.append("流程未正常完成")
        if len(game.rounds_entered) < expect_rounds:
            problems.append(f"只进入 {len(game.rounds_entered)} 轮，期望 {expect_rounds}")
        if not game.formation_done:
            problems.append("没有完成任何一次编队上阵")

    if problems:
        print("\n[FAIL] 发现 %d 个问题：" % len(problems))
        for p in problems:
            print("  -", p)
        return 1
    print("\n[PASS] 点击/拖拽全部落在控件与标号格内，轮次与停止信号符合预期")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
