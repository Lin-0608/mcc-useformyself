# rehearsal（实战预演）

周常任务「实战预演」的 Agent 侧实现。开发过程、坐标表、实测分数、自检工具与回滚方法见
仓库根目录 `实战预演开发/README.md`。

## 文件

- `engine.py`   —— `rehearsal_run` 自定义动作 + 状态机（识别 → 点击/按住滑动 → 等下一屏 → 循环）。
- `layout.json` —— 生成物，不要手写：由 `实战预演开发/tools/make_assets.py` 从 `pictures/` 里
  的父/子截图算出来（720p 点击点、落点、阈值、超时、兜底点）。

## 与 pipeline 的关系

`resource/pipeline/rehearsal/实战预演.json` 里只有两个节点：

- `实战预演`：`DirectHit` + `Custom`(`rehearsal_run`)，任务入口；
- `实战预演_模板识别`：`TemplateMatch` 探针，本模块每次用 `pipeline_override` 覆盖
  `template / threshold / roi` 后调 `context.run_recognition(...)` 复用框架自带的匹配算法
  （同 `通用_OCR探针` 的用法）。

## 约定

- 坐标与模板都在 1280×720 空间（控制器 `display_short_side=720`），不要再乘 1.5。
- 停止信号 = `tasker.stopping` / `running=False`，统一走 `stop_guard.ensure_running()`。
- 失败时会在 `logs/rehearsal_fail/` 留证据帧，并在日志里写明卡在哪一步。
