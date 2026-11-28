# mcc-useformyself

《交错战线》自动化工具 **MaaCrossCoreX** 的续开发仓库：在
[GJQ1024/MaaCrossCoreX](https://github.com/GJQ1024/MaaCrossCoreX)（底层 [MaaFramework](https://github.com/MaaXYZ/MaaFramework)）
之上新增了一个周常任务 **「实战预演」**，含完整流程逻辑、720p 素材适配、离线自检工具与排查记录。

> 只包含「续开发」这部分内容（新增/修改的文件 + 开发工具 + 素材），**不含**原工程的运行时分发件
> （`python/`、`libs/`、`deps/`、`debug/`、`logs/`、原生 DLL/EXE 等，约 1.5GB）。
> 用法见下面「如何应用」。

---
由于我是一名回归玩家，账号练度一般，所以此项目仅采用【实战预演】能力测验难度7，并只使用预载角色，使用时需自行调整一下自动战斗与难度选择。
本项目不会继续更新，权威更新请参考上游项目，再次感谢上游项目的模板。

## 1. 做了什么

### 前端

任务列表 **周常** 组下新增 **「实战预演」**，带一个选项 **「实战预演_运行参数」**（循环轮数、单轮战斗等待上限）。

### 流程（完全按需求给的 19 张父截屏 + 子模板）

```
主界面「出击」→「活动探索」页签 → 把「实战预演」卡片按住滑到居中 → 点击进入
→ 「能力测验」→ 每轮：
   「常规测试」卡 → 确定（关卡详情）→ 确定（关卡加成）→ 当前编队
   → 编队规划：把 01（空画布）摆成 02（目标阵型）
   → 返回 → 关卡01 → 确定（开战）→ 等「进度结算」→ 点屏幕中心
   → 确定（下一轮关卡加成）→ 放弃 → 弹窗确定 → 回到能力测验 → 循环
```

循环一直进行，**直到 UI 上点「停止」**（= MaaFramework `tasker.stopping`，走 `agent/stop_guard.py`）。

### 目标阵型（`pictures/01.png` → `pictures/02.png`）

| 角色 | 占格 | 落点（两格取并集中心） |
| --- | --- | --- |
| 星坠 | 2 + 5（竖着占两格） | **(422, 320)** |
| 沼波 | 7 + 8（横着占两格） | **(343, 555)** |
| 荧 | 4 | (264, 398) |
| 进行曲 | 6 | (579, 398) |
| 随想曲 | 9 | (579, 555) |

角色卡**每轮位置都可能不同**（上阵一张就从列表消失、后面整体前移），所以每一步都重新识别：
起点 = 本次识别命中的卡片中心，终点 = 固定格心；认不到就整表搜索（回顶 → 逐屏下翻），
绝不拿上一轮的旧坐标兜底。

### 分辨率适配

父/子截图是 1920×1080，而项目控制器固定 720p（`debug/maafw.log` 里 `image_target_height_ = 720`），
所以素材统一 **×2/3** 成 1280×720（与仓库既有 `weekly_*_720.png` 同一规则）；`pictures/01.png`、
`02.png` 本身是原生 720p，直接裁切不缩放。

### 随机内容规避

- 「关卡加成」页的三张词条卡每局随机（如 热血/破绽/止损 ↔ 洞悉/磐石/反攻），**不参与识别**：
  `10_确定` / `16_确定` 的搜索 ROI 收到 `[556,546,208,158]`，只认底部「确定」。
- 「进度结算」页右侧立绘每场会变、累计积分每轮会变，模板只截左上角「进度结算」四个字。
- 「关卡详情」页右侧的词条说明同样随机，`09_确定` / `14_确定` 的 ROI 收到右下角。

实测：整页模板在随机词条页只有 **0.815** 分（会挂），而「确定」按钮模板是 **0.978 / 0.970**。

---

## 2. 目录结构

```
maa-cross/                        ← 工程的功能实现本体（可直接覆盖到 MaaCrossCoreX v1.0.5 解压目录）
├── interface.json                任务列表（周常组新增「实战预演」+ 运行参数选项）
├── appsettings.json
├── README.md                     原项目说明（MaaCrossCoreX）
├── LICENSE / NOTICE / THIRD-PARTY-NOTICES.txt
├── docs/                         原项目文档图
├── default/                      默认方案
├── config/                       功能默认配置（arena_settings / chip_target / job-schedules /
│                                 maa_option / orders_source.example / purchase_whitelist）
├── agent/                        Agent 侧全部逻辑（原有各任务 + 本次新增的 rehearsal 包）
│   ├── main.py                   只多了 2 行：import + 注册 rehearsal_run
│   ├── rehearsal/                ★ 新增：实战预演状态机 + layout.json + 说明
│   └── ...                       原项目其余模块
└── resource/                     识别资源
    ├── pipeline/                 原有各任务 pipeline + ★新增 rehearsal/实战预演.json
    ├── image/                    原有模板 + ★新增 实战预演/（23 个 720p 模板）
    ├── model/ocr/                OCR 模型
    ├── base/  bilibili/          资源变体

dev/                              ← 实战预演开发工作区（实战预演开发）
├── README.md                     ★ 详细开发记录：需求逐条对照、坐标表、实测分数、排查过程、回滚
├── tools/                        素材生成 + 自检工具（见第 4 节）
└── out/                          精选预览图（全流程示意、目标阵型落点、随机词条页 ROI）

pictures/                         三张新增素材（01 空画布、02 目标阵型、随机词条页实例）

```

> **不含**原 Release 的运行时/分发件：`python/`（便携 Python）、`libs/`（.NET/Avalonia 与
> MaaFramework 绑定）、`deps/`（离线 wheel）、根目录的 DLL/EXE、`debug/`、`logs/`，
> 以及本机状态 `config/instances/`、`config/device_identity.json`、`config/config.json`。
> 这些从官方 Release 解压即可，本仓库只放「功能实现」的部分。

## 3. 如何获取

**方式一（推荐，解压即用）**：到 [Releases](../../releases) 下载 `mcc-win-x64.zip` —— 这是**完整可运行包**
（含便携 `python/`、`libs/`、`runtimes/`、`deps/`、原生 DLL/EXE 与全部资源），解压后直接运行
`MaaCrossCoreX.exe`，资源类型选「官服」、控制器选「ADB 默认方式」，勾选「实战预演」即可。
附同名 `.sha256` 校验。

**方式二（覆盖到已有安装）**：下载 [MaaCrossCoreX v1.0.5](https://github.com/GJQ1024/MaaCrossCoreX/releases)
解压，再用本仓库 `maa-cross/` 下的同名路径覆盖过去（`interface.json`、`agent/`、`resource/`、`config/` 等）。

两种方式都注意：
- 若界面里看不到「实战预演」：关闭程序后删掉 `config/instances/default.json`（本机任务缓存）再打开；
- `config/instances/`、`config/device_identity.json`、`config/config.json` 是本机状态，换机器/换设备时让它自动重建即可。

## 4. 开发与自检

`dev/tools/` 下的脚本都可以直接跑（用项目自带的便携 Python：`python/python.exe`）：

| 脚本 | 作用 |
| --- | --- |
| `make_assets.py` | 从素材重新生成 720p 模板 + `layout.json`；内置「01/02 逐格像素差」自检（目标阵型必须正好占 2/4/5/6/7/8/9 格） |
| `simulate_game.py` | **离线整流程联调**：把父截屏当游戏画面，复现 TemplateMatch，点击必须落在控件包围盒内、拖拽必须落进标号格；`--random-bonus` 用随机词条页、`--shift-cards` 平移角色列表 |
| `test_locator.py` | 角色卡定位搜索策略的单测（首屏命中 / 回顶下翻找到 / 整表没有返回 None） |
| `check_cross.py` | 交叉匹配矩阵（该中的中、不该中的不中） |
| `check_resource.py` | 用真 MaaFramework 加载 `resource/`，确认节点与模板齐全 |
| `bench_recognition.py` | 用真 MaaFramework + 纯 Python 假控制器量识别耗时 |
| `analyze.py` / `flow_overview.py` / `preview_bonus_roi.py` / `make_rollback.py` | 素材反查、流程示意、ROI 预览、回滚包生成 |
| `make_release_package.py` | 打「完整可运行包」（含运行时，排除调试产物/本机状态），即 Release 里 `mcc-win-x64.zip` 的来源 |

> `make_assets.py` / `analyze.py` / `simulate_game.py` / `flow_overview.py` / `bench_recognition.py`
> 需要原始素材目录 `pictures/实战预演/`（1920×1080 父截屏）与 `pictures/实战预演的识别与点击/`（子模板）。
> 这两个目录体积大（约 46MB），没有放进仓库，需要时按同名路径放回即可（见 `pictures/README.md`）；
> 缺这两个目录时这些脚本会**给出提示并退出**，不会抛 Traceback。仓库里已包含生成好的 720p 模板，日常不需要重跑。

---

## 5. 已知限制

- 只处理需求给出的页面链路，**不接管通用弹窗**（断线、获得物品、二次确认）。卡住时会在
  `logs/rehearsal_fail/` 留证据帧并在日志里写明卡在哪一步，可自行挂 `[JumpBack]通用-遮罩处理` 那类节点。
- 拖拽是「按住 130ms + 移动 600ms」的手势模拟，个别设备手感差异可能需要调
  `layout.json.timing.drag_hold_ms` / `drag_duration_ms`（或把参数 `use_touch_api` 设为 `false` 退回 `post_swipe`）。
- 角色卡模板只含立绘区（不含 `等级.70`），角色升级不会失效；若游戏改了卡片版式，需要重跑 `make_assets.py`。

更细的排查记录、坐标表、阈值与实测分数见 **[dev/README.md](dev/README.md)**。

---

## 6. 许可与致谢

- 本仓库的「实战预演」部分基于 **MaaCrossCoreX**（作者 GJQ1024）与其依赖 **MaaFramework**（MaaXYZ）开发，
  沿用其许可与免责条款；原项目与框架的版权归各自作者所有。见 `LICENSE`、`NOTICE`、`THIRD-PARTY-NOTICES.txt`。
- 本项目仅为个人练习/自动化用途，请遵守游戏用户协议，风险自负。
