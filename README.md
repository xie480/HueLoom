<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hueloom-logo-dark.svg">
  <img src="docs/assets/hueloom-logo.svg" width="400" alt="HueLoom · 绘序">
</picture>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

### 从灵感到作品，把 AI 创作串成一条完整工作流

**云端发现题材 · 本机生图 · 组合管理 · 作品验收 · 漫画编辑 · 发布交接**

[产品需求](docs/PRD.md) · [安装与启动](#安装与启动) · [漫画编辑指南](docs/comic-editor.md) · [Skill 操作指南](skill/hueloom/references/operations.md) · [命令参考](skill/hueloom/references/commands.md)

</div>

---

## 关于绘序

HueLoom（绘序）是一套面向 AI 插画、同人小剧场和系列创作的本机工作台，直接复用已配置的 ComfyUI 工作流。

从题材探索、提示词与 LoRA 组合，到批量生图、挑选成片、漫画排字和投稿交接，都可以在同一套工作流中管理。绘序负责组织创作过程，ComfyUI 负责实际生成。

> 当前 main 包含 v0.2.0 之后的新工作台及创作流程更新；v0.3.0 技术预览尚未发布。

## 创作流程

```mermaid
flowchart LR
    A["云端题材探索"] --> B["题材 / 系列设定"]
    B --> C["组合 · 提示词 · 分镜"]
    C --> D["核对 · 加入批次"]
    D --> E["ComfyUI 本机生图"]
    E --> F["验收 · 放大 · 漫画排字"]
    F --> G["平台发布交接"]
    G --> H["评分 · 作品复盘"]
    H --> B
```

## 核心功能

以下为本机隔离运行中的实际界面截图，使用合成示例素材与任务数据，不代表真实 GPU 生图结果。

### 01 · ComfyUI 生图工作台

Anima 与 Krea 2 在同一工作台上分别使用自己的提示词、LoRA、组合和参数，原工作流保持不变。

新版 GUI 统一了工作台、组合管理、图库、探索与任务、漫画编辑的导航、暖色视觉、标题层级和卡片状态。工作台的生成操作栏与参数滚动区分离，LoRA 分组可搜索、批量启停，并显示启用数量；已启用的 LoRA 和运行中的批次任务通过浮起与投影区分，排队、运行、完成与失败状态保留各自的图标和文字。切换参数与提交任务时，避免重建正在编辑的控件。

| 能力 | 说明 |
| :--- | :--- |
| 正向提示词 | 自由增删、命名、启停和收起附加槽位；关闭后保留内容，收起不影响生成。开启的非空槽位按显示顺序拼接，支持 Anima 测试正向 |
| 粘贴清洗 | 粘贴正向内容时移除 @ 触发词和完整 `<lora:名称:权重>` 标签；提示词及 LoRA 触发词在粘贴或编辑完成后补齐英文逗号，空框不补 |
| 种子 | 随机、默认（原工作流种子）、自定义整数三种模式；Krea 2 首采和二采独立设置，批次冻结实际种子 |
| LoRA 与模型 | Anima 画风 / 画风辅助、Krea 2 首采 / 二采动态增删卡片，调节权重与触发词；浏览模型参考图，一键载入参数 |
| 生图控制 | 原流程支持的快速/质量模式、HighRez、脸部/眼部修复、最终放大；自由创作无需绑定题材 |
| 预定批次试生成 | 启用预定队列后可使用第一项与当前主提示词试生成一个候选，不修改队列、当前参数或已有快照；有待生成快照时不可用 |
| 持久化草稿 | 同一浏览器恢复每个模型上次的提示词、LoRA、组合、参数与槽位收起状态；不会自动发起生图 |

Krea 2 独立保留二采和负向提示词；逐行分镜覆盖主正向时不重复附加槽位。旧字符串槽位默认为启用。初次访问读取原工作流设置，草稿与正式组合独立，清除站点数据会丢失草稿。

**Anima 生图工作台**

![Anima 生图工作台](docs/screenshots/01-anima-workbench.png)

**Krea 2 生图工作台**

![Krea 2 生图工作台](docs/screenshots/02-krea2-workbench.png)

**LoRA 管理**

![LoRA 管理](docs/screenshots/03-lora-management.png)

<details>
<summary><strong>LoRA 卡片与原工作流兼容性</strong></summary>

- 支持原生 Windows 选择器多选 `.safetensors` / `.sft` 文件。核对源路径和 ComfyUI `models/loras` 目标目录后移动，同名文件不覆盖，完成后刷新模型列表；也可手动刷新而不必重启服务。
- 卡片支持多张参考图、封面设置、从图库选图、替换和解除关联。解除关联不删除原文件；上传图片存放在 ComfyUI 的 `input/anima_cards`。
- Anima 动态卡片按实际 API 图编译连接；Krea 2 沿用 rgthree 首采、二采加载器，空组透传模型和 CLIP，启用且有效权重非零的卡片触发词前置到对应阶段的正向文本，不改原输入和负向。拖拽及上下移只改变展示顺序，不改变加载顺序。
- Anima、Krea 2 的独立默认布局存放于 `anima-card-layout.json`、`krea-card-layout.json`，参考图元数据为 `anima-card-references.json`，随 SQLite 快照备份；实际图片由本机素材目录保留。

</details>

### 02 · 批次任务与作品验收

- 使用「加入批次」冻结当前模型、LoRA、提示词、参数、尺寸和种子等配置，并持久化快照。继续编辑并加入下一组配置，点击生成时按快照顺序串行执行；未加入的当前配置不混入批次，没有排队快照时直接生成。
- 生成过程中可查看节点进度、预览已归档结果、取消当前批次；取消不影响已完成的作品。队列支持暂停、恢复和核对后重试，失败不自动替换模型。
- 每张候选图由用户选择保留或删除。支持原图对比、独立放大、查看生成参数、固定种子复试、评分备注，以及一键复制去除 @ 触发词的原始正向提示词。
- Anima 最终放大默认保留前后两版；勾选覆盖选项后，仅在新图成功归档并核验完整性时移除原图，失败或取消则保留原图。独立放大同样提供保留或覆盖确认。
- 图库按题材、日期、标题、角色管理作品，卡片展示生成时实际使用的 LoRA，而非当前工作台选项。支持在当前页面预览、滚轮缩放及原尺寸查看。

- 图库的「导入作品」复用原生前置 Windows 文件选择器，多选 PNG/JPG/JPEG/WebP，确认后将原始文件移动到作品根目录下的 `外部导入/YYYY-MM-DD-外部导入/images/`，不覆盖已有文件；只有归档副本和数据库清单核对成功才移除源文件。外部作品不虚构生成参数，可正常预览、漫画编辑、择图及准备投稿。

**作品图库与验收**

![作品图库与验收](docs/screenshots/05-gallery.png)

作品默认按 `D:\AIStudio\Works\题材\YYYY-MM-DD-标题` 归档，`images/` 保存图片，`metadata/` 保存 JSON 任务清单。旧版平铺目录仍兼容，可通过 [art_layout_migrate.py](art_layout_migrate.py) 预览并安全迁移。作品不会自动上传到聊天。

### 03 · 组合管理

- 分开管理 LoRA 子组合和完整生图组合。完整组合保存模型、LoRA、提示词与生成配置；组合卡片的「载入」只替换 LoRA 搭配，保留当前提示词、折叠状态、模型、种子及其他生成配置。展示已启用 LoRA 的节点别名和文件名，支持按两种名称搜索；历史题材与启动默认组合仍可按既有规则恢复完整配置，批次使用保存的快照。
- 组合预览图可多选上传、从作品图库导入、设置封面、替换或移除，只影响展示，不修改组合版本及题材绑定。
- 历史题材、修订版本及原组合绑定保留于探索页的折叠历史入口；新作品直接在工作台独立创作，无需新建题材。
- 可根据历史作品、失败原因和用户评分复用参数、比较组合、提出下一期改进建议，但不自动修改已生效的系列设定。

**组合管理**

![组合管理](docs/screenshots/04-combination-management.png)

### 04 · 每日题材探索

Dots 自有云端浏览器可在电脑离线时独立探索题材，默认建议北京时间 07:00，不占用本机 Codex 会话。按配置的题材群实际检索公开内容，核验原作截图、剧情、构图、文案和可见互动信息；不足或受登录限制时按实际结果记录。

- 每日候选收件箱支持最近探索日、全部日期或指定日期，按题材群、小剧场 / 精美插画、审核状态筛选，并查看来源证据、原创分镜和历史候选。
- 新候选区分热门角色插画与小剧场（三种形式：单图情境、多人反应集、连续小剧场）。插画核验原作与角色热度，构图适配 Anima 稳定生成能力；小剧场先沉淀第一人称创作框架，再复制 Anima / Krea2 对应的 Gemini 创作委托完善剧情、角色台词、分镜和逐图提示词。用户无台词，不自动联网、生图或投稿；旧候选原分镜及逐张指令继续可用。
- 已采用和已忽略候选不会在后续同步中重复出现。已采用项可另行带入工作台，将标题和角色带入并保留提示词、LoRA、分镜及其他参数；不创建题材记录，不自动生图。历史已转题材共用已采用状态。
- 在每日探索候选中直接点击「已采用」或「忽略」标记明确选择，不自动创作、不删除作品。按用户授权将实际反馈作为后续个性化选材依据；历史删除墓碑不计入偏好，重复导入不增加反馈。
- 云端与本机使用经授权的结构化候选 JSON 增量交接，离线时保留原包，恢复在线后幂等补传。详见[探索任务协议](skill/hueloom/references/discovery-task.md)与[候选导入说明](skill/hueloom/references/candidates.md)。

**探索与任务**

![探索与任务](docs/screenshots/07-exploration.png)

### 05 · 漫画编辑与后期

从生图结果或图库打开作品副本，也可以从独立漫画编辑页按点击顺序导入多张图库图片，或从本机文件导入。内置 **127 种可编辑素材**（22 气泡、17 文字特效、28 拟声词、30 情绪图案、18 场景特效、12 旁白装饰），并支持自定义透明 PNG、安全 SVG、中日英文字体与横竖排；竖排可选从右往左或从左往右分列。

- 搜索、拖入、收藏素材，用当前台词预览字体、字重及字效；调整气泡尾巴、尺寸、旋转，支持图层、多选、撤销重做。
- 「剧本」按行分配台词或指定分镜，例如 `1 | 云朵 | 下雨啦！`。分配时追加图层。
- 单张支持下载、另存为或确认覆盖；图库分镜可另存到原文件夹，作为默认保留的新图。批量 PNG 按顺序导出到所选目录下的新文件夹。
- 工程副本自动保存在当前浏览器与站点的 IndexedDB，可恢复编辑；清除站点数据会丢失工程，图库删除不会清除已保存副本。
- 也可通过 Codex Skill 对明确选择的保留作品发起 Image2 编辑，作为新版本登记，不覆盖原图。

**漫画编辑器**

![漫画编辑器](docs/screenshots/08-comic-editor.png)

详见[漫画编辑指南](docs/comic-editor.md)。

### 06 · 发布交接与复盘

- 发布管理中的「一键放大」使用本机 2× AnimeSharp 放大模型顺序处理每张投稿原图，完整保留原图、旧稿件以及已有素材包；全部结果核验后，新的稿件版本才切换到放大原图，原切线百分比、帧顺序、封面、裁切比例与文案不变。支持刷新恢复及取消，不自动投稿。放大后的源图须满足 4000 万像素和投稿素材导出限制；已嵌字可能有轻微变化。

发布管理中的「预览账号」可本地配置抖音昵称和头像，并应用于手机推荐页及详情页模拟。配置不会改变真实抖音账号、投稿草稿或发布流程，也不会随作品素材包导出。

选择最终素材后可编辑标题（最多 20 个 Unicode 字符）、描述、标签和素材顺序。抖音图文支持空文案一键准备本地素材，不要求提前填写投稿账号、时间、AI 声明、可见范围和版权确认；正式提交由用户在平台完成。

| 平台 | 发布方式 |
| :--- | :--- |
| 抖音 | 对接 [social-auto-upload 的 douyin-upload Skill](https://github.com/dreammis/social-auto-upload/tree/main/skills/douyin-upload) 与 sau CLI；支持确认后的 MP4 提交，图集交接原生创作中心 |
| 小红书 | 整理图文素材及文案，交接已授权的创作中心 |
| B 站 | 整理投稿内容及素材，交接已授权的创作中心 |

发布须用户逐次确认，核对账号登录、AI 声明、素材权利与真实发布结果。无无人值守自动投稿；作品复盘只使用已授权取得的实际互动数据。

---

## 安装与启动

### 环境要求

- Windows、Python 3.13、uv、Chrome、Codex
- 本机已配置的 ComfyUI，默认服务地址 `http://127.0.0.1:8188`
- 原 Anima 与 Krea 2 工作流及其所需模型、自定义节点（AnimaLoRACards、EasyUseAnima、rgthree 等）

项目复用已有生图资产，不会自动下载模型或替换工作流。HueLoom 的 Python 运行环境独立于 ComfyUI。

> **绘序仍处于技术预览阶段。** Anima/Krea 2 的适配依赖特定节点布局，本项目不附带这些工作流、模型、LoRA 或自定义节点，不保证任意工作流可用。请自行获取有合法使用权限的兼容工作流和依赖。首次配置后必须通过扫描、目录及卡片核验再生成，节点布局不匹配时不要强制提交。

首次安装可以在 PowerShell 中设置路径（示例请替换为本机合法安装位置）：

```powershell
$env:COMFY_ROOT = 'C:\AI\ComfyUI_windows_portable\ComfyUI'
$env:HUE_HOME = Join-Path $env:LOCALAPPDATA 'HueLoom'
$env:HUE_WORKS = Join-Path $env:HUE_HOME 'works'
$env:HUE_SCRATCH = Join-Path $env:HUE_HOME 'scratch'
```

可选变量：`HUE_ANIMA_WORKFLOW`、`HUE_KREA2_WORKFLOW` 为 `COMFY_ROOT/user/default/workflows` 内实际兼容 JSON 文件名；`HUE_SAU` 为独立安装的投稿工具目录。保留同一组环境变量启动和运行命令。现有安装路径存在时兼容原默认值，否则启动脚本默认使用 `%LOCALAPPDATA%\HueLoom`。需要双击 BAT 时，请先在 Windows 环境变量中设置自定义路径并重新打开终端；不会自动改变系统环境变量。

仅需要独立漫画编辑器时可运行 `pwsh -File .\install.ps1 -SkipScan`，然后 `pwsh -File .\启动绘序.ps1 -NoComfy`，在 `http://127.0.0.1:8177/comic.html` 打开，无需 ComfyUI。未配置兼容工作流时，生图功能不可用。


### 1. 安装本机工作台

在项目根目录打开 PowerShell：

```powershell
pwsh -File .\install.ps1
pwsh -File .\启动绘序.ps1
```

Windows 用户可直接双击 `启动绘序.bat`，不需要修改 `.ps1` 文件关联或系统执行策略。

打开 **[本机工作台 · 127.0.0.1:8177](http://127.0.0.1:8177/)**。

启动绘序默认自动启动未运行的 ComfyUI（添加 `--disable-auto-launch`），只打开绘序页面，不弹出 ComfyUI 网页。已运行的进程直接复用；若只想启动绘序，使用 `-NoComfy`。

顶部 ComfyUI 状态每 4 秒检查一次。断开时可手动重新检测或确认启动/重启便携版 ComfyUI；不自动重启，有运行或排队任务时拒绝重启。恢复时保留已核对的输出目录，也可设置 HUE_COMFY_OUTPUT_DIR。

关闭最后一个绘序浏览器标签页（包括单独打开的漫画编辑器）后，服务等待约 20 秒；仅当绘序与 ComfyUI 队列均为空、进程归属可核验时才停止两个服务。刷新页面或仍有其他标签页不会停服；纯 CLI 启动但未打开网页时保持运行。队列或进程归属未知则延迟退出，可通过原启动脚本重新打开。

默认读取 `E:\AI\ComfyUI_windows_portable\ComfyUI`。为其他安装位置配置 `COMFY_ROOT`，并在 [bridge.py](bridge.py) 核对工作流文件名。首次扫描或更新工作流时会使用 Chrome 在后台展开原生子图，不改动原流程。

### 2. 安装 Codex Skill

```powershell
pwsh -File .\install-skills.ps1
```

投稿插件为可选依赖，详见下方「平台依赖」。脚本不会覆盖同名的已有 Skill；未安装投稿工具仍可安装绘序 Skill。

安装后在新会话中使用 `$hueloom`，即可通过自然语言管理绘序。例如：

> 使用 hueloom，帮我探索值得做成系列插画的题材。先给我选题和分镜，不要直接生图。

> 使用我指定的生图组合，准备 3 张候选图。先让我核对最终提示词和参数。

GUI 与 Skill 使用同一套本机业务接口和数据库。用户可以在聊天中规划，也可以在工作台继续验收。

### 3. 接入每日定时探索（推荐）

题材探索由 **Dots 自身的云端定时任务与云端浏览器** 执行，Windows 仅负责生图、归档和经授权的发布。安装 Skill 不会自动创建定时任务。

- 在 Dots 对话中选择自己的私有探索记录 Page、创作方向及运行时间（默认建议 07:00 北京时间），由 Dots 创建并核验自有任务。已有 Codex 调度迁移时切换执行入口，新任务确认可用后暂停旧任务。
- 每次按[题材探索任务提示词](skill/hueloom/references/discovery-task.md)实际按已配置题材群检索，每群目标 3 项（12 群最多 36 项），证据不足时按实际数量记录。无论是否有推荐，都追加可核验的运行报告（来源、查询、筛选理由、阻塞）；只有优质发现或需处理的阻塞才另行提醒。
- 用户确认的离线文本计划可以在下次连通本机时按需同步；定时任务不会自动生图或发布。
- 每次保留结构化候选 JSON 及覆盖回执，Windows 在线且获得同步授权时，通过 [candidate-import](skill/hueloom/references/candidates.md) 或「探索与任务 → 每日探索候选 → 导入 JSON」新增到本机收件箱，回读确认；离线保留原包，联网后幂等补传。Page 备份或文本报告本身不会入库。
- 新候选区分热门角色插画与小剧场（三种形式：单图情境、多人反应集、连续小剧场）。插画核验原作与角色热度，构图适配 Anima 稳定生成能力；小剧场先沉淀第一人称创作框架，再复制 Anima / Krea2 对应的 Gemini 创作委托完善剧情、角色台词、分镜和逐图提示词。用户无台词，不自动联网、生图或投稿；旧候选原分镜及逐张指令继续可用。
- 工作台内的手动探索、修改时间入口复制 Dots 指令，请在 Dots 对话中执行；Image2 编辑和本机创作仍交给 Codex Skill。不要通过 Codex 会话代跑探索，不接管账户登录。

详细配置及权限边界见 [云端与发布操作指南](skill/hueloom/references/operations.md)。定时任务与手动探索共用[完整执行协议](skill/hueloom/references/discovery-task.md)；已有 Dots 自有任务更新原提示词并保留排程；旧 Codex 任务迁移时另建并核验 Dots 自有任务后暂停旧任务，不重复执行。

<details>
<summary><strong>平台发布依赖（social-auto-upload）</strong></summary>

本机发布工具位于 `D:\Codex\HueLoom\social-auto-upload`，采用独立 Python 3.12 环境，原项目锁定版本为 [ea113097](https://github.com/dreammis/social-auto-upload/tree/ea113097bd14956975129f0008ecccd221d02218)。

在该目录安装依赖：

```powershell
uv sync --frozen --python 3.12
```

按项目操作说明补装 `tinycss2`、`beautifulsoup4`、`markdown`，从 `conf.example.py` 新建 `conf.py`。设置 `PLAYWRIGHT_BROWSERS_PATH` 为 `D:\Codex\HueLoom\browsers`，然后运行：

```powershell
.\.venv\Scripts\patchright.exe install chromium
```

抖音视频由 [publish.py](publish.py) 读取指定版本的发布草稿和视频；逐项确认后提交。账号登录、原生声明和素材权利由用户核对，登录凭据不放入项目或作品目录。

</details>

---

## 系统架构

```mermaid
flowchart TB
    subgraph Cloud["云端：策划与探索"]
        Explore["Dots 自有调度 + 云端浏览器截图"]
        Reports["私有 Page · 探索报告 / 文本计划"]
        Explore --> Reports
    end
    subgraph Local["Windows：创作与执行"]
        Skill["Codex / hueloom Skill"]
        GUI["HueLoom GUI · :8177"]
        API["FastAPI 本机接口"]
        DB[("SQLite · 版本 / 任务 / 作品")]
        Worker["串行执行器"]
        Comfy["ComfyUI · :8188"]
        Works["作品归档与验收"]
        Publish["投稿交接 / sau CLI"]
    end
    Reports <-->|"经授权的文本交接 / 独立增量备份"| Skill
    Skill <--> API
    GUI <--> API
    API <--> DB
    API --> Worker --> Comfy --> Works
    Works --> API
    API --> Publish
```

<details>
<summary><strong>数据目录、执行机制与备份</strong></summary>

| 路径 | 用途 |
| :--- | :--- |
| `D:\AIStudio\HueLoom` | 本机数据库、编辑/视频收件箱及备份 |
| `D:\AIStudio\HueLoom\runtime` | 独立 Python 运行环境 |
| `D:\AIStudio\Works` | 按题材及期数归档的作品 |
| `D:\Codex\HueLoom` | 中间文件、测试、浏览器及发布依赖 |

支持通过 `HUE_HOME`、`HUE_WORKS`、`COMFY_ROOT` 配置相应目录。

- [bridge.py](bridge.py) 调用原生 `graphToPrompt`，扫描实际工作流及映射。
- [workflow.py](workflow.py) 冻结生成计划与卡链参数，保持原工作流不变。Anima 参考适配器启用和旁路使用对应的展开图；Krea 2 负向提示词只在原图连接的阶段生效。
- [studio.py](studio.py) 管理不可变版本、确认状态及作品文件摘要。运行中的任务支持按 ComfyUI ID 取消，但不能保证从任意采样步暂停续算。
- 本机输出目录从 ComfyUI 运行设置获取，同卷归档至作品库。独立放大复用原图，不重新执行首采。跨卷迁移前需重新规划目录。

点击工作台「备份」可保存 SQLite 一致快照。数据库、作品文件、原工作流、模型与参考图应分别保护；备份不包含图片文件和登录凭据。

恢复使用 `python restore.py 备份绝对路径 全新目录`，不覆盖原数据目录。详见 [restore.py](restore.py) 与 [操作指南](skill/hueloom/references/operations.md)。

</details>

## 验证与开发

```powershell
$py = 'D:\AIStudio\HueLoom\runtime\Scripts\python.exe'

& $py -B .\skill\hueloom\scripts\loom.py progress
& $py -B .\skill\hueloom\scripts\loom.py assets
& $py -B -m unittest discover -s tests
& $py -B tests/browser_flow.py
& $py -B tests/comic_flow.py
```

**隔离验收：** 新版 GUI 已在 Windows Chrome 中核验工作台及 LoRA、组合、题材、图库、探索和漫画页面的桌面与窄窗口布局，以及槽位收起、粘贴清洗、启停、批次交互和提交期间状态保留。漫画端到端测试覆盖 127 种素材预览、图层持久化及单张/批量导出。界面与合成数据验收不代表真实 GPU 生图或容量验收。

**此前验证：** Anima / Krea 2 实际生成、独立放大、组合版本绑定、图片去留边界、参考图及备份恢复。Dots 手动云端探索已实际访问 B 站及抖音公开原作并核验截图；抖音、小红书搜索可能要求登录。

**仍需实测：** 本次更新后完整真实工作流回归、实际平台投稿与互动数据、指定作品的 Image2 编辑、实体手机、原生目录授权、跨设备字体一致性及大批量内存峰值。自动双向云端/本机同步和无人值守跨平台回查不列为已验证能力。

<details>
<summary><strong>常见问题</strong></summary>

- 无法打开工作台：检查 8177 端口及 `D:\Codex\HueLoom\temp\service.err`。
- 工作流扫描失败：确认 8188、Chrome、原工作流版本及插件；点击重新扫描后核对映射。
- 模型或卡片缺失：补齐原模型并重扫，不自动下载或替换。旧快照仍可追溯。
- 脸眼修复的 Masks Combine Batch 报空蒙版：保持失败配置，由用户决定是否调整修复开关。
- 投稿超时：先核实平台作品列表及审核记录，禁止盲目重发。

</details>

## 许可证

项目原创代码及文档采用 MIT（[LICENSE](LICENSE)）；外部依赖、工作流、模型、第三方作品与项目标识不因此获得额外授权。详见 [第三方声明](THIRD_PARTY_NOTICES.md)。

---

<div align="center">

**HueLoom · 绘序**

让每一次创作，都能积累为下一次创作的资产。

</div>
