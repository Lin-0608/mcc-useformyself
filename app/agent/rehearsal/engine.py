# -*- coding: utf-8 -*-
"""实战预演流程状态机（Custom Action: rehearsal_run）。

一、需求到代码的对照（任务要求.txt 第 8 条）
    ①  识别父01（主界面）→ 点击子01（出击）            → _enter_home()
    ②  识别子02（活动探索页签）→ 点击                    → _enter_activity()
    ③  活动探索页：子06 未居中 → 从「居中右侧模块中心」按住滑动到「居中位置」，
        反复直到子06 居中 → 点击子06 → 父07              → _open_rehearsal()
    ④  识别子07（能力测验）→ 点击 → 父08                → 同上
    ⑤  以下 08 → 19 为一轮，循环直到 UI 停止：          → _run_round()
        子08 常规测试卡 → 子09 确定 → 子10 确定 → 子11 当前编队
        → 父12 编队规划（左半画布为空）→ 5 次「按住滑动」上阵，把 pictures/01.png
          的空画布摆成 pictures/02.png 的目标阵型（见下）→ 父13（左半画布与 02 一致）
        → 子13(1) 返回 → 父11 → 子13(2) 关卡01 → 父14
        → 子14 确定（开战）→ 等父15 进度结算 → 点屏幕中心 → 父16
        → 子16 确定 → 父17 → 子17 放弃 → 父18 → 子18 确定 → 父19（与父08 同页）

二、目标阵型（pictures/02.png，由 01.png 的空画布摆出来）
    星坠   → 2+5 号格（一张卡竖着占两格，落点取两格并集中心）
    沼波   → 7+8 号格（一张卡横着占两格，落点取两格并集中心）
    荧     → 4 号格
    进行曲 → 6 号格
    随想曲 → 9 号格
    格子编号见 layout.json 的 cells / cell_boxes（1280x720 实测格线）。

三、为什么要 Python 状态机而不是纯 pipeline JSON
    「06 是否居中 / 拖拽起点是本次识别到的卡片位置 / 一张卡占两格时的合并落点」这三类
    都存在运行时才知道的坐标，pipeline 的固定 target 表达不了；其余「识别→点击」
    仍复用 MaaFramework 的 TemplateMatch（走 pipeline_override 的探针节点
    `实战预演_模板识别`），与 pipeline 写法一致，也不重复实现匹配算法。

    角色卡位置每轮都可能不同（上阵后该卡会从列表移除、后面整体前移），所以
    **每次拖拽前都重新识别**，起点=本次命中中心，终点=固定格心；识别不到就先滚动
    列表再认，绝不拿上一轮的旧坐标兜底。

四、终止信号
    UI 上的「停止」= MaaFramework tasker.stop()，落成 tasker.stopping=True /
    tasker.running=False。本模块与项目既有 Custom Action 一样用 stop_guard
    （stop_guard.cancelled / ensure_running）匹配该信号：每一轮、每一次等待都会
    检查，命中断点后立即抛 ActionStopped 结束，不再点击设备。

五、分辨率
    父/子截图都是 1920x1080，而本项目的控制器固定 720p（日志
    `image_target_height_ = 720`）。所以这批素材统一 ×2/3 成 720p、坐标统一 ×2/3，
    与仓库既有 `weekly_*_720.png` 的做法一致；原始 pictures/ 目录只作备份。
    pictures/01.png、02.png 本身已是原生 720p，直接裁切、不再缩放。
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from maa.custom_action import CustomAction

from stop_guard import ActionStopped, ensure_running

log = logging.getLogger("rehearsal")

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[1]
LAYOUT_PATH = HERE / "layout.json"
FRAME_DIR = PROJECT_ROOT / "logs" / "rehearsal_fail"

# 模板识别探针节点（定义在 resource/pipeline/rehearsal/实战预演.json）
PROBE_NODE = "实战预演_模板识别"
SCREEN_W, SCREEN_H = 1280, 720
SCREEN_CENTER = (SCREEN_W // 2, SCREEN_H // 2)


def _as_dict(raw) -> dict:
    """custom_action_param 兼容 override 双重编码（同 my_action.cost_guard）。"""
    if isinstance(raw, dict):
        return raw
    raw = raw or "{}"
    try:
        data = json.loads(raw)
        if isinstance(data, str):
            data = json.loads(data)
    except (TypeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _as_int(value, default: int) -> int:
    try:
        return int(str(value).strip() or default)
    except (TypeError, ValueError):
        return default


def _as_float(value, default: float) -> float:
    try:
        return float(str(value).strip() or default)
    except (TypeError, ValueError):
        return default


class RehearsalEngine:
    def __init__(self, context, params: dict):
        self.ctx = context
        self.layout = json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))
        self.targets: dict = self.layout["targets"]
        self.pages: dict = self.layout["pages"]
        self.drags: list = self.layout["drags"]
        self.carousel: dict = self.layout["carousel"]
        self.timing: dict = self.layout["timing"]

        self.max_rounds = max(0, _as_int(params.get("max_rounds"), 0))
        self.battle_timeout = max(
            30.0, _as_float(params.get("battle_timeout"), self.timing["battle_timeout"])
        )
        self.threshold = _as_float(params.get("threshold"), 0.78)
        self.page_threshold = _as_float(params.get("page_threshold"), 0.80)
        self.click_retry = max(0, _as_int(params.get("click_retry"), 1))
        self.use_touch_api = str(params.get("use_touch_api", "true")).lower() != "false"
        self.char_list_scroll_x = int(
            (self.layout.get("carousel") or {}).get("char_list_scroll_x") or 1030
        )

        self._image = None
        self._last_score = 0.0
        self.round_no = 0
        self.poll = float(self.timing.get("battle_poll") or 0.3)

    # ------------------------------------------------------------------ 基础
    @property
    def _controller(self):
        return self.ctx.tasker.controller

    def _shot(self):
        self._image = self._controller.post_screencap().wait().get()
        return self._image

    def _find(self, name: str, threshold: float | None = None, roi=None):
        """在最新截图上做一次模板匹配；返回 (cx, cy, box) 或 None。"""
        ensure_running(self.ctx)
        if self._image is None:
            self._shot()
        if threshold is None:
            threshold = self.layout.get("thresholds", {}).get(name, self.threshold)
        if roi is None:
            roi = (self.layout.get("rois") or {}).get(name)
        override = {
            PROBE_NODE: {
                "recognition": "TemplateMatch",
                "template": [f"实战预演/{name}.png"],
                "threshold": float(threshold),
                "roi": list(roi) if roi else [0, 0, SCREEN_W, SCREEN_H],
            }
        }
        detail = self.ctx.run_recognition(PROBE_NODE, self._image, pipeline_override=override)
        best = getattr(detail, "best_result", None) if detail is not None else None
        self._last_score = float(getattr(best, "score", 0.0) or 0.0)
        if detail is None or not getattr(detail, "hit", False):
            return None
        box = getattr(detail, "box", None) or getattr(
            getattr(detail, "best_result", None), "box", None
        )
        if not box:
            return None
        x, y, w, h = int(box[0]), int(box[1]), int(box[2]), int(box[3])
        if w <= 0 or h <= 0:
            return None
        return (x + w // 2, y + h // 2, (x, y, w, h))

    def _wait(self, name: str, timeout: float | None = None, threshold: float | None = None,
              roi=None, note: str = "", poll: float | None = None):
        """轮询直到识别到 name；超时返回 None（由调用方决定是否算失败）。"""
        poll = self.poll if poll is None else poll
        timeout = self.timing["page_timeout"] if timeout is None else timeout
        deadline = time.monotonic() + max(0.5, timeout)
        while True:
            ensure_running(self.ctx)
            started = time.monotonic()
            self._shot()
            hit = self._find(name, threshold, roi)
            if hit:
                return hit
            if time.monotonic() >= deadline:
                log.warning("等待「%s」超时（%.1fs，最近一次匹配分 %.3f）%s",
                            name, timeout, self._last_score, note)
                return None
            # 截图+识别本身可能就超过 poll：只补差额，避免「轮询间隔 + 耗时」叠加
            idle = poll - (time.monotonic() - started)
            if idle > 0:
                time.sleep(idle)

    def _wait_any(self, names, timeout: float | None = None, note: str = ""):
        """等待任意一个模板命中；返回 (命中的模板名, (cx, cy, box)) 或 (None, None)。"""
        names = list(names)
        timeout = self.timing["page_timeout"] if timeout is None else timeout
        deadline = time.monotonic() + max(0.5, timeout)
        while True:
            ensure_running(self.ctx)
            started = time.monotonic()
            self._shot()
            for name in names:
                hit = self._find(name)
                if hit:
                    return name, hit
            if time.monotonic() >= deadline:
                log.warning("等待 %s 任一命中超时（%.1fs）%s", names, timeout, note)
                return None, None
            idle = self.poll - (time.monotonic() - started)
            if idle > 0:
                time.sleep(idle)

    def _click(self, x: int, y: int, delay: float | None = None):
        ensure_running(self.ctx)
        log.info("点击 (%d, %d)", int(x), int(y))
        self._controller.post_click(int(x), int(y)).wait()
        self._image = None
        time.sleep(self.timing["click_delay"] if delay is None else max(0.0, delay))

    def _drag(self, x1: int, y1: int, x2: int, y2: int, duration: int | None = None,
              hold_ms: int | None = None, steps: int = 12):
        """「按住滑动」：先按住 hold_ms，再分步移动到终点，停顿后抬起。

        走 touch_down/move/up（Maatouch / MuMu 扩展都支持），失败退回 post_swipe，
        保证任何控制器上都不会「按下去不松手」。
        """
        duration = int(duration if duration is not None else self.timing["drag_duration_ms"])
        hold_ms = int(hold_ms if hold_ms is not None else self.timing.get("drag_hold_ms", 130))
        ensure_running(self.ctx)
        log.info("按住滑动 (%d, %d) → (%d, %d)，按住 %dms + 拖动 %dms",
                 int(x1), int(y1), int(x2), int(y2), hold_ms, duration)
        if self.use_touch_api:
            try:
                self._controller.post_touch_down(int(x1), int(y1), 0, 1).wait()
                try:
                    time.sleep(max(0.0, hold_ms / 1000.0))
                    move_ms = max(120, duration - hold_ms)
                    for i in range(1, steps + 1):
                        r = i / steps
                        nx = int(round(x1 + (x2 - x1) * r))
                        ny = int(round(y1 + (y2 - y1) * r))
                        self._controller.post_touch_move(nx, ny, 0, 1).wait()
                        time.sleep(max(0.0, move_ms / 1000.0 / steps))
                    time.sleep(0.12)
                finally:
                    try:
                        self._controller.post_touch_up(0).wait()
                    except Exception as exc:  # noqa: BLE001 抬起失败只记录
                        log.warning("抬起触点失败：%s", exc)
                self._image = None
                time.sleep(0.15)
                return
            except Exception as exc:  # noqa: BLE001 触摸接口不可用则退回 swipe
                log.warning("touch 接口不可用，退回 post_swipe：%s", exc)
                try:
                    self._controller.post_touch_up(0).wait()
                except Exception:  # noqa: BLE001
                    pass
        self._controller.post_swipe(int(x1), int(y1), int(x2), int(y2), duration).wait()
        self._image = None
        time.sleep(0.2)

    def _fallback_center(self, name: str):
        """识别不到模板时的兜底点击点：优先用 layout 里指定的稳定位置。"""
        point = (self.layout.get("fallback_points") or {}).get(name)
        if point:
            return tuple(point)
        item = self.targets.get(name) or {}
        center = item.get("center")
        return tuple(center) if center else None

    def _save_frame(self, label: str):
        try:
            FRAME_DIR.mkdir(parents=True, exist_ok=True)
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)[:40]
            path = FRAME_DIR / f"{safe}_{time.strftime('%Y%m%d_%H%M%S')}.png"
            try:
                image = self._shot()
            except Exception:  # noqa: BLE001 停止过程中截不到图就用缓存帧
                image = self._image if self._image is not None else self._shot()
            try:
                import cv2  # noqa: F401

                cv2.imwrite(str(path), image)
            except Exception:  # noqa: BLE001
                from PIL import Image

                Image.fromarray(image[:, :, ::-1]).save(path)
            log.warning("实战预演留帧：%s", path)
            return path
        except Exception as exc:  # noqa: BLE001 留帧失败不影响收尾
            log.warning("实战预演留帧失败：%s", exc)
            return None

    def _fail(self, reason: str) -> bool:
        self._save_frame("fail")
        log.error("实战预演失败：%s", reason)
        return False

    # -------------------------------------------------------------- 识别 + 点击
    def _click_template(self, name: str, expect=None, note: str = "", timeout: float | None = None,
                        fallback=None, expect_timeout: float | None = None) -> bool:
        """识别 name → 点它中心 → 等 expect（可为模板/模板列表）。失败重试一次。"""
        for attempt in range(self.click_retry + 1):
            hit = self._wait(name, timeout, note=note)
            if hit:
                self._click(hit[0], hit[1])
            elif fallback:
                log.warning("未识别到「%s」，按 720 基准坐标兜底点击 %s", name, tuple(fallback))
                self._click(int(fallback[0]), int(fallback[1]))
            else:
                log.error("未识别到「%s」%s", name, note)
                return False

            if expect is None:
                return True
            expect_list = [expect] if isinstance(expect, str) else list(expect)
            found, _hit = self._wait_any(expect_list, expect_timeout, note=note)
            if found:
                return True
            if attempt < self.click_retry:
                log.warning("点击「%s」后未出现 %s，重试一次", name, expect_list)
        return False

    def _click_point(self, x: int, y: int, expect, note: str = "",
                     timeout: float | None = None) -> bool:
        for attempt in range(self.click_retry + 1):
            self._click(x, y)
            expect_list = [expect] if isinstance(expect, str) else list(expect)
            found, _hit = self._wait_any(expect_list, timeout, note=note)
            if found:
                return True
            if attempt < self.click_retry:
                log.warning("点击 (%d,%d) 后未出现 %s，重试一次", x, y, expect_list)
        return False

    # ---------------------------------------------------------------- 阶段 1/2
    def _enter_home(self) -> bool:
        log.info("[1] 识别主界面「出击」")
        hit = self._wait("01_出击", timeout=self.timing["page_timeout"])
        if hit is None:
            log.warning("未识别到主界面「出击」，先跑一次「子任务_进入首页」再重试")
            try:
                self.ctx.run_task("子任务_进入首页")
            except Exception as exc:  # noqa: BLE001
                log.warning("回主界面失败：%s", exc)
            self._image = None
            hit = self._wait("01_出击", timeout=self.timing["page_timeout"])
        if hit is None:
            return False
        self._click(hit[0], hit[1])
        return bool(self._wait("02_活动探索", self.timing["page_timeout"], note="出击页"))

    def _enter_activity(self) -> bool:
        """点击「活动探索」页签；用「页签是否还在 / 06 卡片是否出现」判断有没有跳页。"""
        log.info("[2] 点击「活动探索」页签")
        for attempt in range(2):
            hit = self._wait("02_活动探索", self.timing["page_timeout"], note="活动探索页签")
            if hit is None:
                # 页签认不到：可能已停在活动探索页，交给后面的卡片拖拽流程判定
                log.warning("未识别到「活动探索」页签，按已在活动探索页继续")
                return True
            self._click(hit[0], hit[1])
            time.sleep(1.2)
            self._shot()
            if self._find("06_实战预演卡", threshold=0.70) or not self._find("02_活动探索"):
                return True
            log.warning("点击后仍停在出击页（页签还在），重试第 %d 次", attempt + 1)
        return False

    # ------------------------------------------------------------------ 阶段 3
    def _center_rehearsal_card(self) -> bool:
        """06 未居中就「按住右侧模块中心 → 居中位置」，直到 06 居中后点击。"""
        log.info("[3] 活动探索页：把「实战预演」卡片拖到居中后点击")
        tol_x = int(self.carousel["tol_x"])
        tol_y = int(self.carousel["tol_y"])
        center = tuple(self.carousel["center"])
        max_drag = int(self.timing["max_carousel_drags"])
        for i in range(max_drag + 1):
            ensure_running(self.ctx)
            self._shot()
            hit = self._find("06_实战预演卡", threshold=0.70)
            if hit:
                cx, cy = hit[0], hit[1]
                if abs(cx - center[0]) <= tol_x and abs(cy - center[1]) <= tol_y:
                    log.info("「实战预演」卡片已居中（%d,%d），点击进入", cx, cy)
                    self._click(cx, cy)
                    return True
                if cx > center[0]:
                    # 需求写法：从「居中右侧模块」的中心按住滑到居中位置
                    begin = (cx, cy)
                    log.info("「实战预演」卡片在居中位置右侧（%d,%d），从卡片中心按住滑到居中",
                             cx, cy)
                else:
                    # 拖过头了（卡片跑到居中左侧），从左侧模块中心往右推回居中
                    begin = tuple(self.carousel["left"])
                    log.info("「实战预演」卡片在居中位置左侧（%d,%d），从左侧模块中心往右推回",
                             cx, cy)
            else:
                if i >= max_drag:
                    break
                # 卡片还没出现在可视区：按 720 基准「居中右侧模块中心」固定拖一次
                begin = tuple(self.carousel["right"])
                log.info("未识别到「实战预演」卡片，按固定右侧模块中心 %s 按住滑到居中位置",
                         begin)
            self._drag(begin[0], begin[1], center[0], begin[1],
                       duration=self.timing["carousel_drag_ms"])
            time.sleep(float(self.timing.get("carousel_settle") or 0.3))
        return False

    def _open_rehearsal(self) -> bool:
        if not self._center_rehearsal_card():
            return False
        if not self._wait("07_能力测验", self.timing["page_timeout"], note="实战预演页"):
            return False
        log.info("[4] 点击「能力测验」")
        return self._click_template(
            "07_能力测验",
            expect=["08_常规测试卡", "page08_19_右半"],
            note="能力测验页",
        )

    # ------------------------------------------------------------------ 阶段 5
    def _swipe_list(self, down: bool):
        """在右侧角色列表里滚动一格（只用于「认不到卡」时的兜底，尽量不触发卡片拿起）。"""
        x = self.char_list_scroll_x
        y1, y2 = (600, 300) if down else (300, 600)
        ensure_running(self.ctx)
        log.info("滚动右侧角色列表（%s）", "向下" if down else "向上")
        self._controller.post_swipe(x, y1, x, y2, 300).wait()
        self._image = None
        time.sleep(0.25)

    def _locate_card(self, tpl: str):
        """定位角色卡：位置每轮都可能不同（上阵一张就少一张、列表会前移甚至滚出屏幕），
        所以只认「本次识别到的中心」，不用旧坐标兜底。

        搜索策略：先就地找 → 回到列表顶部 → 逐屏向下扫。
        """
        hit = self._wait(tpl, timeout=2.5)
        if hit:
            return hit
        scan_timeout = float(self.timing.get("card_scan_timeout") or 1.2)
        max_down = int(self.timing.get("card_scan_max_scrolls") or 8)
        log.info("「%s」当前不在可视区，回到列表顶部后逐屏向下找", tpl)
        for _ in range(4):
            self._swipe_list(down=False)
            hit = self._wait(tpl, timeout=scan_timeout)
            if hit:
                return hit
        for i in range(max_down):
            self._swipe_list(down=True)
            hit = self._wait(tpl, timeout=scan_timeout)
            if hit:
                return hit
        log.error("整份角色列表（含上/下翻 %d 屏）都没有「%s」，最近匹配分 %.3f",
                  max_down, tpl, self._last_score)
        return None

    def _formation(self) -> bool:
        """父12 编队规划：按 12(1) 标号把 5 个角色按住滑进 4/5/6/9/2 号位。

        角色卡在右侧列表里的位置**每轮都可能不同**，所以每一步都重新识别，
        起点 = 本次识别到的卡片中心，终点 = 12(1) 上标号的固定格心。
        """
        log.info("[5.4] 编队规划：等待左半画布")
        page_hit = self._wait("page12_画布空", timeout=6.0, threshold=self.page_threshold,
                              note="编队规划（左半画布）")
        if page_hit is None:
            names = [d["tpl"] for d in self.drags]
            name, hit = self._wait_any(names, timeout=6.0, note="编队规划角色列表")
            if hit is None:
                return False
            log.info("左半画布未命中（可能已上阵），按角色卡「%s」确认已在编队页", name)

        for drag in self.drags:
            ensure_running(self.ctx)
            hit = self._locate_card(drag["tpl"])
            if hit is None:
                log.error("在右侧列表里找不到角色卡「%s」，本轮编队无法完成", drag["tpl"])
                self._save_frame("missing_" + "_".join(drag["cells"]))
                return False
            src = (hit[0], hit[1])
            dst = tuple(drag["target"])
            log.info("上阵：%s（本次识别到 %s）→ %s 号位 %s",
                     drag["tpl"], src, "+".join(drag["cells"]), dst)
            self._drag(src[0], src[1], dst[0], dst[1],
                       duration=self.timing["drag_duration_ms"])
            time.sleep(0.35)

        time.sleep(0.8)
        if self._wait("page13_画布满", timeout=4.0, threshold=self.page_threshold,
                      note="编队规划（已上阵）") is None:
            log.warning("未识别到「02 目标阵型画布」，继续按流程返回（不在此处判失败）")
        else:
            log.info("左半画布已与 pictures/02.png 一致（5 人 7 格，阵型正确）")
        return True

    def _run_round(self) -> bool:
        log.info("[5.1] 识别「常规测试」卡片")
        if not self._click_template(
            "08_常规测试卡",
            expect=["09_确定", "10_确定"],
            note="常规测试详情页",
        ):
            return False

        log.info("[5.2] 识别并点击「确定」（关卡详情）")
        if not self._click_template("09_确定", expect=["10_确定", "11_当前编队", "13_2_关卡01"],
                                    note="关卡加成页"):
            return False

        log.info("[5.3] 识别并点击「确定」（关卡加成）")
        # 三张词条卡每局随机、不参与识别（见 layout.rois["10_确定"] 只框底部「确定」）；
        # 万一按钮位置有微小偏移，还有固定坐标兜底
        if not self._click_template("10_确定", expect=["11_当前编队", "13_2_关卡01", "17_放弃"],
                                    note="关卡地图页",
                                    fallback=self._fallback_center("10_确定")):
            return False

        log.info("[5.4] 识别并点击「当前编队」")
        if not self._click_template(
            "11_当前编队",
            expect=["page12_画布空", "card_星坠", "card_沼波"],
            note="编队规划页",
            timeout=6.0,
            fallback=self._fallback_center("11_当前编队"),
        ):
            return False

        if not self._formation():
            return False

        log.info("[5.5] 点击「返回」回到关卡地图")
        if not self._click_template(
            "13_1_返回",
            expect=["13_2_关卡01", "11_当前编队"],
            note="关卡地图页",
            timeout=6.0,
            fallback=self._fallback_center("13_1_返回"),
        ):
            return False

        log.info("[5.6] 识别并点击「关卡01」")
        if not self._click_template(
            "13_2_关卡01",
            expect=["14_确定", "17_放弃"],
            note="关卡详情页",
            timeout=6.0,
            fallback=self._fallback_center("13_2_关卡01"),
        ):
            return False

        log.info("[5.7] 识别并点击「确定」开战，等待结算页")
        if not self._click_template(
            "14_确定",
            expect=["15_进度结算"],
            note="进度结算页（战斗中请稍候）",
            expect_timeout=self.battle_timeout,
            timeout=6.0,
            fallback=self._fallback_center("14_确定"),
        ):
            return False

        log.info("[5.8] 点击结算页中心")
        if not self._click_point(
            SCREEN_CENTER[0],
            SCREEN_CENTER[1],
            expect=["16_确定", "17_放弃", "08_常规测试卡"],
            note="关卡加成/关卡地图页",
        ):
            return False

        log.info("[5.9] 识别并点击「确定」（下一轮关卡加成）")
        if not self._click_template(
            "16_确定",
            expect=["17_放弃", "13_2_关卡01"],
            note="关卡地图页",
            timeout=6.0,
            fallback=self._fallback_center("16_确定"),
        ):
            return False

        log.info("[5.10] 识别并点击「放弃」")
        if not self._click_template(
            "17_放弃",
            expect=["18_确定"],
            note="放弃确认弹窗",
            timeout=6.0,
            fallback=self._fallback_center("17_放弃"),
        ):
            return False

        log.info("[5.11] 识别并点击弹窗「确定」，回到能力测验页")
        if not self._click_template(
            "18_确定",
            expect=["08_常规测试卡", "page08_19_右半"],
            note="能力测验页（父19）",
            timeout=6.0,
            fallback=self._fallback_center("18_确定"),
        ):
            return False

        log.info("第 %d 轮完成", self.round_no)
        return True

    # -------------------------------------------------------------------- 主流程
    def _return_home(self) -> None:
        """正常收尾（达到循环上限）时尽力回主界面，失败只记日志。"""
        try:
            log.info("收尾：尝试返回主界面")
            self.ctx.run_task("通用-返回主页")
        except Exception as exc:  # noqa: BLE001
            log.warning("收尾返回主界面失败（不影响任务结果）：%s", exc)

    def run(self) -> bool:
        log.info("==== 实战预演开始（720p 模板 ×2/3 适配）====")
        if not self._enter_home():
            return self._fail("未能进入游戏主界面（未识别到「出击」）")
        if not self._enter_activity():
            return self._fail("未能进入活动探索页（未识别到「活动探索」页签）")
        if not self._open_rehearsal():
            return self._fail("未能把「实战预演」卡片拖到居中并进入能力测验")

        while True:
            ensure_running(self.ctx)
            if self.max_rounds and self.round_no >= self.max_rounds:
                log.info("达到循环上限 %d 轮，正常结束", self.max_rounds)
                self._return_home()
                return True
            self.round_no += 1
            log.info("---- 第 %d 轮 ----", self.round_no)
            if not self._run_round():
                return self._fail(f"第 {self.round_no} 轮流程中断")
            log.info("---- 第 %d 轮结束，回到能力测验页继续 ----", self.round_no)


class RehearsalAction(CustomAction):
    """pipeline 节点「实战预演」调用的入口动作。"""

    def run(self, context, argv) -> bool:
        params = _as_dict(getattr(argv, "custom_action_param", None))
        if not LAYOUT_PATH.is_file():
            log.error("实战预演缺少坐标表：%s（用 实战预演开发/tools/make_assets.py 生成）",
                      LAYOUT_PATH)
            return False
        try:
            return RehearsalEngine(context, params).run()
        except ActionStopped:
            log.info("收到 UI 停止信号，实战预演立即结束（不再操作设备）")
            return False
        except Exception:  # noqa: BLE001
            log.exception("实战预演异常中断")
            try:
                RehearsalEngine(context, params)._save_frame("exception")  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
            return False
