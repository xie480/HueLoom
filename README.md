<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hueloom-logo-dark.svg">
  <img src="docs/assets/hueloom-logo.svg" width="400" alt="HueLoom · 绘序">
</picture>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

### 从灵感到作品，把 AI 创作串成一条完整工作流

**云端发现题材 · 本机生图 · 组合管理 · 作品验收 · 漫画编辑 · 跨平台发布**

[产品需求](docs/PRD.md) · [安装与启动](#安装与启动) · [漫画编辑指南](docs/comic-editor.md) · [Skill 操作指南](skill/hueloom/references/operations.md) · [命令参考](skill/hueloom/references/commands.md)

</div>

---

## 关于绘序

HueLoom 是一套面向 AI 插画、同人小剧场和系列内容创作的 **本地优先创作管理系统**。

它在现有 ComfyUI 工作流之上提供统一的轻量创作工作台，同时借助本机 Codex Skill 与 Dots 自有云端定时任务，管理选题、创作配置、分镜计划、作品筛选、漫画排字和发布记录。无需为了管理 LoRA、提示词或任务来回移动 ComfyUI 画布；完成生图后可直接为小剧场添加台词与特效，不必另开图像编辑器。

- **质量优先**：复用现有 Anima、Krea 2 工作流，不替换用户自己的模型或降低生成配置。
- **云端策划、本机执行**：电脑关机时仍可以探索题材并保留文本计划，恢复连接后再执行。
- **用户掌控**：模型组合、正式题材、生成计划、图片去留及作品发布均由用户确认。

## 创作全流程

```mermaid
flowchart LR
    A["每日题材探索"] --> B["题材 / 系列设定"]
    B --> C["选择组合 · 提示词 · 分镜"]
    C --> D{"核对生成计划"}
    D --> E["ComfyUI 本机生图"]
    E --> F["候选图验收"]
    F --> G["漫画排字 · Image2 后期"]
    G --> H["平台发布交接"]
    H --> I["评分 · 作品复盘"]
    I --> B
```

## 核心功能

新增 Anima / Krea2 LoRA 节点时，可打开 Windows 原生文件选择器多选 .safetensors / .sft 文件。核对源路径和 ComfyUI models/loras 目标后确认剪切移动；同名文件不覆盖，移动后自动刷新列表。

LoRA 参考图可直接从作品图库多选、预览并导入，原作文件保持不变。工作台生成操作栏固定于右下角；统一的弹窗标题和关闭按钮不随内容滚动。

### 01 · 每日题材探索

让创作不只是临时想到什么就画什么，而是持续发现值得做成系列的选题。

- 默认建议每天北京时间 **07:00** 由 Dots 自有定时任务独立运行其云端浏览器，不依赖 Windows、Codex 会话或额度。
- 在抖音、小红书、B 站搜索并实际打开公开同人作品，使用截图核验剧情、文案、镜头及可见互动数据；受登录或访问限制时如实记录。
- 对题材主题、受众、剧情机制和历史线索去重；发现值得尝试的题材才提醒。
- 支持手动探索、调整探索时间、保存灵感提案；每日探索候选收件箱按日期、题材群、小剧场/精美插画类别和状态筛选，来源证据与原创分镜可回看。忽略/删除后不被补传复活；用户确认并选完整组合后，候选才转为正式题材。

关闭最后一个绘序标签页（含独立漫画编辑页）后，服务等待约 20 秒；若仍有生图/排队任务，继续运行直至绘序与 ComfyUI 的队列均为空，再停止两个服务。刷新或保留其他标签页不会触发停服；纯 CLI 启动且未打开网页时不自动退出。若无法确认 ComfyUI 进程归属或队列状态，则保留服务，稍后重试。下次可通过原启动脚本重新打开。

### 02 · ComfyUI 生图工作台

首版直接适配 **Anima** 与 **Krea 2**，基于现有工作流控制参数，而不是重新实现生图流程。

| 能力 | 说明 |
| :--- | :--- |
| 提示词 | 编辑正负向提示词、Prompt Studio 原始字段，支持自由增删正向槽位，按界面顺序拼接，空槽跳过；Anima 测试正向也支持，Krea 2 二采和负向独立；正向粘贴时自动去除 @ 触发词 |
| 模型预设 | 浏览原始模型预设及多张参考图，一键载入匹配参数 |
| LoRA 卡片 | 画风、画风辅助分类展示，独立启停、调整权重、查看触发词、保存显示别名 |
| 动态卡片管理 | Anima 画风 / 画风辅助、Krea2 首采 / 二采节点新增、移除和拖拽/按钮排序；支持多选上传参考图、替换、移除关联和封面设置。 |
| 可视化组合 | 浏览组合参考图、命名与保存组合、按版本载入，保留既有连接顺序 |
| 生成控制 | 快速/质量模式、HighRez、脸部/眼部修复、最终放大等原工作流开关 |
| 候选与分镜 | 多张候选、多个分镜、随机种子或固定种子复试，串行生成 |
| 自动草稿 | Anima / Krea 2 分别记住上次的提示词、LoRA 启停及权重、组合和生成参数，同一浏览器刷新或重启后恢复，不会自动生图 |

首次访问采用实际工作流默认值；后续使用同一浏览器的本地草稿。草稿与正式组合独立，清除站点数据会丢失草稿；重新扫描或不兼容的源工作流版本会回到原始配置。统一自定义菜单、滚动条与双栏 LoRA 布局；图片在当前界面弹窗预览，默认完整适应窗口，支持滚轮缩放及原尺寸查看。

日常生图支持自由创作，无需绑定题材；标题留空自动生成随机名称，候选数默认 1，角色与分镜均可留空。

正向槽位从主正向文本之后按页面顺序拼接，空槽不会产生额外分隔符。每个模型独立保存工作台槽位，完整组合和批次快照也保留原始槽位；逐行分镜覆盖主正向时不会重复附加槽位。

Krea2 保留原生 rgthree 首采、二采加载器，动态卡片实际增删其 LoRA 输入，空组直接透传模型和 CLIP，保留现有采样链和加载顺序。各卡片可配置触发词，启用且实际权重非零时自动前置到对应阶段的独立正向提示词，原输入不被覆盖，负向不受影响；旧布局仍兼容。Anima 卡片布局按实际 API 图编译，新增/移除会自动连接 previous、主链输出及对应触发词端口；原始 ComfyUI JSON 作为只读基线，已保存完整组合保留各自布局。拖拽与上下移只改变页面显示，不修改 LoRA 的加载顺序。新增选择器会从 ComfyUI 重新读取模型清单，也可点击「刷新 LoRA 列表」强制重新查询；复制模型文件后不需要重启服务。

参考图为每张卡片、每个 LoRA 文件的独立元数据，在本机 anima-card-references.json 持久化；多选上传至 ComfyUI 的 input/anima_cards，删除参考图仅解除关联，不删除磁盘文件。Anima 与 Krea2 的默认布局分别保存在 anima-card-layout.json 和 krea-card-layout.json，不修改原始工作流或彼此布局。工作台备份会在 SQLite 快照旁同步保存 .anima-cards.json 元数据，每次恢复时读取对应快照；参考图实际像素文件仍由本机素材目录保留。

### 03 · 题材与组合管理

让系列创作具备一致的风格和设定，而不是每次重新配置。

- 为每个题材保存作品方向、角色设定、创作规范、质量目标、发布平台偏好。
- 区分 **LoRA 子组合** 和 **完整生图组合**，完整组合包含模型、LoRA 及生成配置。
- 题材绑定明确的组合版本；AI 可提出题材设定的修订建议，经用户确认后生效。
- 在组合管理中，当前完整组合和 LoRA 子组合均支持多选上传预览图、从作品图库导入、设置封面、替换及移除。仅修改展示元数据，不改变组合版本、生图参数或题材绑定；移除预览图不删除原图。
- 组合卡片及选择组合弹窗展示已启用 LoRA 的节点展示名和完整文件名，支持使用两种名称搜索。
- 支持查看历史作品、复用历史参数和组合同版本对照。默认组合由用户明确指定，不自动设定。

### 04 · 作品图库与后期编辑

- 按题材、日期、标题和角色管理作品；每期分别记录候选素材和最终选定素材。
- 每张候选图都需要用户作出保留或删除的决定，未验收结果不会被自动清理。删除作品时同步移除图库条目和对应元数据，不保留已删除图片的空卡片。
- 工作台支持「加入批次」持久化锁定当前 LoRA、提示词、工作流及生成参数；继续修改后可再添加，点击生成按快照顺序串行执行，未加入的当前配置不混入队列。队列为空时直接生成；各 LoRA 分组可独立关闭全部节点。
- Anima 最终放大默认保留放大前后图片；勾选覆盖选项才在新图成功归档与完整性核验后移除放大前图片。独立放大提供保留或覆盖确认；失败或取消保留原图。
- 支持原图对比、独立放大、查看生成参数、一键复制原始正向提示词（自动去除 @ 触发词，不修改原始记录）、固定种子复试及评分备注。
- 作品卡片从生成时冻结的任务摘要展示真实使用 LoRA，可追溯的独立放大继承原图记录，不读取当前生图开关。
- 通过 Skill 对明确选定的保留作品发起 Image2 编辑，例如添加气泡、台词或调整画面，编辑结果作为新版本登记，不覆盖原图。
- 作品默认保存在 `D:\AIStudio\Works\题材\YYYY-MM-DD-标题`：`images/` 保存图片，`metadata/` 保存任务 JSON 清单。历史平铺目录仍兼容，可使用 `art_layout_migrate.py` 预览并安全迁移。本机图片不自动上传到聊天。

#### 漫画编辑 · 小剧场排字

从生图结果或图库的 **漫画编辑** 打开当前作品副本，也可以从导航进入，用 **作品图库** 按点击顺序选图，或用 **本地导入** 多选文件。底部箭头调整分镜顺序。工程自动保存只写浏览器副本。

内置 **127 种可编辑素材**，覆盖 22 种对话气泡、17 种文字特效、28 种拟声词、30 种情绪图案、18 种场景特效与 12 种旁白装饰。支持中、日、英文排字与横竖排，可导入自定义透明 PNG 和安全 SVG。

1. 搜索或拖入气泡、文字、拟声、情绪、特效和旁白，共 127 个内置预设。点星标收藏，用 **存样式** 把调好的文字或图案加入自定素材。
2. 右侧用当前台词预览字体、字重和字效，滑块旁可输入精确数值。拖动蓝点调整尾巴，四角缩放，上方圆点旋转。按住 Shift 多选，Ctrl+Z 撤销。
3. **剧本** 支持按行分镜或指定分镜号，例如 `1 | 云朵 | 下雨啦！` 和 `2 | 旁白 | 第二天`。分配会追加图层。
4. **导出本张** 可另存 PNG、下载或确认覆盖。图库分镜可在原文件夹另存为待验收新图。**批量 PNG** 按分镜顺序写入所选目录下的新文件夹。核对成片后自行在抖音或小红书图文发布页按编号选图。

工程自动保存在当前浏览器、当前站点的 IndexedDB，支持多工程切换、图层操作、撤销重做、缩放平移和重启恢复。请使用相同地址和浏览器配置继续编辑，清除站点数据会丢失工程。图库删除不会清除编辑器已保存的副本。详见[操作、限制与验证说明](docs/comic-editor.md)。

### 05 · 一键发起跨平台发布

从已经选定的最终素材生成发布草稿，集中准备标题、描述、标签、素材顺序、目标账号、合集与发布时间，再进入对应平台的投稿流程。

| 平台 | 发布方式 |
| :--- | :--- |
| 抖音 | 对接 [social-auto-upload 的 douyin-upload Skill](https://github.com/dreammis/social-auto-upload/tree/main/skills/douyin-upload) 与 sau CLI。支持已确认的 MP4 视频提交；图集走原生创作中心以核对 AI 声明 |
| 小红书 | 整理图文素材及文案，一键交接至已授权的创作中心 |
| B 站 | 整理投稿内容与素材，交接至已授权的创作中心 |

> 发布是用户逐次确认的操作，而不是无人值守自动发帖。账号登录、平台原生 AI 声明、素材权利及最终投稿均须核对；只有核实真实发布链接或状态后，才登记发布结果。

### 06 · 任务队列与 AI 复盘

- 生成前冻结完整提示词、模型、LoRA、权重、尺寸、种子及分镜，逐次确认后执行。
- 工作台指定张数后点击生成即提交，无额外确认弹窗；当前批次可整批取消，不影响已完成作品。
- 在工作台实时查看生成进度；结果保存后直接预览、保留、删除或独立放大，保留即为验收通过的作品。
- 队列支持暂停、恢复、取消和核对后重试；失败先解释原因，不自动替换模型或盲目重试。
- 云端离线计划通过唯一编号恢复，避免同一个计划重复提交。
- 结合用户评分、失败原因、历史作品及授权取得的实际互动数据提出改进建议，不自动修改已生效的系列设定。

---

## 安装与启动

### 环境要求

- Windows、Python 3.13、uv、Chrome、Codex
- 本机已配置的 ComfyUI，默认服务地址 `http://127.0.0.1:8188`
- 原 Anima 与 Krea 2 工作流及其所需模型、自定义节点（AnimaLoRACards、EasyUseAnima、rgthree 等）

项目复用已有生图资产，不会自动下载模型或替换工作流。HueLoom 的 Python 运行环境独立于 ComfyUI。

> **首次公开发行是技术预览版。** Anima/Krea 2 的适配依赖特定节点布局，本项目不附带这些工作流、模型、LoRA 或自定义节点，不保证任意工作流可用。请自行获取有合法使用权限的兼容工作流和依赖。首次配置后必须通过扫描、目录及卡片核验再生成，节点布局不匹配时不要强制提交。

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
- 候选详情按每张画面或小剧场分镜提供「复制Anima提示词」及「复制Krea2提示词」两份独立 AI 指令。Anima 采用英文标签，Krea2 采用英文自然语言（参考 [Krea 2 官方提示词指南](https://github.com/krea-ai/krea-2/blob/main/docs/prompting.md)），分别输出正负向；历史候选同样支持，不自动联网或生图。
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

**已验证：** 23 项后端测试、桌面与窄窗口浏览器回归；漫画编辑器 Chrome 端到端测试（127 种素材预览、分镜与图层持久化、重启恢复、原尺寸单张/批量导出及原图不变）。历史验收覆盖 Anima/Krea 2 实际生成、独立放大、双候选确认边界、组合版本绑定、参考图及备份恢复。测试通过独立数据库和端口运行，不自动提交真实生成任务。

**已验证的云端探索：** Dots 云端浏览器手动试跑可访问 B 站及抖音公开原作、截图分析并追加核验报告；抖音、小红书站内搜索可能要求登录。首次迁移后的自动排程须另行验收，不保证每次全部平台可访问。

**尚待验证：** 迁移后的首次定时探索完整执行、实际平台投稿及账号互动数据、用户指定作品的 Image2 编辑；漫画编辑器的实体手机、系统目录授权弹窗、跨设备字体一致性与大批量内存峰值。跨平台无人值守回查和云端与本机自动双向同步不作为当前已验证能力。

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
