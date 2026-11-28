# -*- coding: utf-8 -*-
"""实战预演（周常 · 能力测验 / 常规测试）自动化。

模块结构：
  engine.py   状态机 + Custom Action `rehearsal_run`
  layout.json 由 实战预演开发/tools/make_assets.py 生成的 720p 坐标表
             （模板名 / 点击点 / 拖拽落点 / 页面锚点 / 超时参数）

资源：
  resource/image/实战预演/*.png          1920x1080 截图 ×2/3 后的 720p 识别模板
  resource/pipeline/rehearsal/实战预演.json  入口节点 + 模板识别探针

原始素材（pictures/实战预演、pictures/实战预演的识别与点击）只作备份，运行时不再读取。
"""

from .engine import RehearsalAction, RehearsalEngine

__all__ = ["RehearsalAction", "RehearsalEngine"]
