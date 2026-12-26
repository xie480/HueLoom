# HueLoom · 绘序

在 Windows 上用同一个工作台管理生图组合、题材、任务、作品和发布记录。[产品需求](docs/PRD.md) 保留需求评审时的范围，本文说明本机已经接通的路径和验收限制。

## 从哪里开始

在项目目录运行 `pwsh -File .\启动绘序.ps1`，或访问 [本机工作台](http://127.0.0.1:8177/)。服务只监听本机。关闭页面不取消任务。重新打开页面时，以数据库中的执行状态为准。

1. 在工作台选择 Anima 或 Krea 2。Anima 模型预设来自原文件，模型切换会更新采样参数和追加词。快速档跳过质量阶段。独立放大在图库针对一张 Anima 结果执行。
2. 选择已有 LoRA 子组合，核对所有成员和权重。应用时启用全部成员，替换旧卡片状态。组合详情把参考图 EXIF 和锁定参数分开显示。缺卡或模型不可用时不要自行替换。
3. 确认模型、提示词、开关后保存完整组合。全局默认只在组合管理显式指定。创建正式题材须绑定具体版本。从题材进入工作台会载入该版本；本次修改保存在任务快照，不改原组合。
4. 写入标题，种子留空为随机。填写多行分镜时，每行分别覆盖主正向。先核对最终计划，再确认生成。关闭确认窗只保留待确认记录。队列可暂停、恢复或取消，已运行任务支持按 ComfyUI ID 取消。已运行的采样不能在任意步冻结并续算。
5. 在作品图库选择保留、成片或删除。未处理结果一直保留。删除仅面向勾选的受管文件，文件身份变化、硬链接或有效发布引用会阻止删除。界面同时报告文件长度和卷可用空间变化，后者可能受其他磁盘写入影响。
6. 固定种子重试会载入已有参数，继续创作则清空种子。两种操作都要重新核对。图库筛选支持输入题材、角色、标题和日期，选择多张后可对比。AI 复盘使用评分、备注、失败原因及用户授权的互动数据。

## 2026-12-26 工作台交互升级

- 统一自定义选择菜单和文件搜索框，支持键盘导航。模型预设、LoRA 和组合的真实参考图以横向图片带呈现，点击在页内弹窗查看原图，默认完整适应窗口，支持左右切换、滚轮缩放、原尺寸及放大后拖动。无参考图的预设显式提示，不编造。
- Anima 只展示画风和画风辅助 LoRA 两栏，精修 LoRA 仍保留原工作流参数，Krea 2 按首采、二采分区。显示分组不修改卡链或权重。
- “选择载入组合”打开可搜索的组合浏览弹窗；从已启用卡保存命名子组合，已载入组合可重命名，新版本不自动更换题材或默认组合绑定。
- LoRA 卡上的“命名”仅保存画序显示别名，使用工作流名和节点 ID 定位，不改动 ComfyUI 文件。更换模型文件时只显示对应的参考图，不串图。自建组合没有真实合成预览时，区分成员参考与组合出图。

## 部署与升级

本机要求 Windows、Python 3.13、uv、Chrome 及运行在 127.0.0.1:8188 的原 ComfyUI。安装环境与 ComfyUI Python 分离。默认读取 E:\AI\ComfyUI_windows_portable\ComfyUI，可用 COMFY_ROOT 指定根目录。保留 AnimaLoRACards、EasyUseAnima、rgthree 等原插件及两套工作流。重扫时 Chrome 在后台原生展开子图，通常使用已缓存的 JSON，不常驻第二个画布。

```powershell
pwsh -File .\install.ps1
pwsh -File .\install-skills.ps1
pwsh -File .\启动绘序.ps1
```

正式运行环境在 D:\AIStudio\HueLoom\runtime。中间文件、测试目录和浏览器依赖放在 D:\Codex\HueLoom。工作流文件名在 bridge.py 中。更换工作流后用右上角重新扫描，旧快照依然可追溯，版本变化后需手动核对映射。不要手工修改运行库。

首次安装 Skill 需先准备下述 social-auto-upload 目录。安装脚本拒绝覆盖同名 hueloom。安装后在新会话使用 `$hueloom`，或直接调用 [命令脚本](skill/hueloom/scripts/loom.py)。[命令契约](skill/hueloom/references/commands.md) 包含各命令输入及键名。

```powershell
$py = 'D:\AIStudio\HueLoom\runtime\Scripts\python.exe'
& $py -B .\skill\hueloom\scripts\loom.py progress
& $py -B .\skill\hueloom\scripts\loom.py assets
& $py -B -m unittest discover -s tests
& $py -B tests/browser_flow.py
```

## 数据与执行

```mermaid
flowchart LR
  Cloud[每日探索和个人页面] -->|按需同步文字计划| Skill[hueloom]
  Skill --> API[FastAPI 8177]
  Browser[工作台] --> API
  API --> DB[(SQLite)]
  DB --> Queue[串行执行器]
  Queue -->|确认过的 API 图| Comfy[ComfyUI 8188]
  Comfy --> Archive[作品与元数据]
  Archive --> Browser
```

- bridge.py 调用已安装前端扩展的 graphToPrompt。workflow.py 使用原图版本、卡链和 Prompt Studio 函数生成计划，按映射写入运行副本。Anima 参考适配器的旁路与启用各用一份展开图。Krea 的负向只在原图连接的阶段生效。
- studio.py 用 records 保存不可变版本，jobs 保存确认时间、远端编号与完整计划，art 保存作品状态及文件摘要。等待中的任务持久保留，失败会暂停后续队列。回执不明确时按本机任务号查队列和历史，不直接重发。
- 原始输出目录来自 ComfyUI 运行参数，本机为 D:\Codex\ComicStudio\output。按任务分目录并同卷移动至 D:\AIStudio\Works\题材\YYYY-MM-DD-标题。图库缩略图按需在内存生成。ComfyUI 自身的临时预览缓存由原程序管理，绘序不扫描删除历史缓存。
- 默认数据目录为 D:\AIStudio\HueLoom，可用 HUE_HOME 和 HUE_WORKS 指定数据及作品目录。独立放大使用同卷硬链接，不重新执行首采。跨卷迁移需重新规划目录。

## 云端、后处理与发布

[个人页面](https://chatgpt.com/space/page_fd18c95ea9b481919a791904a4771189) 仅保存文字。云端每天北京时间 07:00 搜索公开线索，无有价值发现时保持安静。正式题材及默认组合不自动创建。GUI 中手动探索、修改时间和 Image2 编辑会复制指令，在 Codex 中交由 Skill 执行。页面不会自行获得你的 ChatGPT 登录权限。离线计划按需通过 sync 导入，本机重新核对后确认，重复编号不会再次创建任务。详见 [操作说明](skill/hueloom/references/operations.md)。

Image2 编辑仅对明确选定的保留图执行，结果从 edits 收件箱登记为新版本。平台交接前在图库依次选择素材并保存发布草稿，核对账号、顺序、合集、原生 AI 声明和授权。交接只打开创作中心并列出本地路径。发布状态及授权数据须根据真实平台记录填写。

本机 [social-auto-upload](https://github.com/dreammis/social-auto-upload/tree/ea113097bd14956975129f0008ecccd221d02218) 位于 D:\Codex\HueLoom\social-auto-upload，使用独立 Python 3.12 环境。复建时在该目录运行 uv sync --frozen --python 3.12，补装 tinycss2、beautifulsoup4、markdown，从 conf.example.py 新建 conf.py。设置 PLAYWRIGHT_BROWSERS_PATH 为 D:\Codex\HueLoom\browsers，再运行 .venv\Scripts\patchright.exe install chromium。账号登录由用户亲自操作，凭据不放进项目或作品目录。

抖音视频通过 publish.py 交给 sau，读取 videos 目录下的 MP4，执行前在终端逐项核对版本。抖音图集命令没有原生声明选项；小红书图文和 B 站原生投稿走创作中心。不可用的声明、未登录或身份验证均须停止。真实发布链接、审核状态、收益资格和互动数据不能从上传退出码推断。

## 备份、恢复与排障

点击备份生成 SQLite 一致快照，位置在数据目录的 backup。另行保护作品、原工作流、模型和参考图。快照不含图片文件和 sau 登录目录。手动输入的内容会按原文存储，勿将凭据粘贴进备注或提示词。

恢复使用 `python restore.py 备份绝对路径 全新目录`，只接受本机 backup 下的可信文件。保留原库。恢复后的排队任务改为暂停，运行中任务标记待核对。停止当前服务后才可将 HUE_HOME 指向恢复目录。核对作品路径和 ComfyUI 历史后再继续。

- 打不开服务时检查 D:\Codex\HueLoom\temp\service.err 及 8177 端口。扫描失败检查 8188、Chrome、插件加载和源文件版本。
- #2166 缺少 rucarachiv4-6.safetensors。补齐原模型并恢复对应卡位后再重扫。不会自动下载、替换或指定为默认。
- Masks Combine Batch 报 non-empty TensorList 表示收到空蒙版。保留原失败配置，是否换画面或调整修复开关由用户决定。
- 登录过期时，在对应平台亲自登录。投稿超时先核对平台历史，避免重复发送。

## 2026-12-26 本机验收

15 项自动化测试通过。额外的浏览器用例在独立目录和端口创建完整组合、绑定题材并核对两个不同种子的候选，Skill 读取到两个待确认任务，未启动生成。真实备份已恢复到独立目录，完整性检查为 ok，包含 7 条作品记录。

四个模型的蓝釉茶壶任务均完成，Krea 2 保存首采与二采两个输出。独立放大、#2191 双卡自动放大完成。#2154 双卡质量档在 1530:1823 收到空蒙版而失败，按用户要求暂不处理脸眼修复。七次后端图均与冻结提交快照一致。没有自动查看、验收或删除上述图片。

Chrome 在 1440×900、390×844 两种视口检查五页、组合和 Krea 切换。一次回归的启动到首张卡就绪耗时 236 ms，页面切换 39–207 ms，包含 Playwright 调用开销。该轮 JS 堆约 4 MB，屏蔽作品图片请求并启用减少动画。不是完整浏览器内存或真机性能基准。

未实测平台投稿、登录状态、收益和实际互动数据，未执行用户作品 Image2 编辑，未观察到首次云端定时运行。跨平台自动回查、云端与 GUI 无人值守双向同步不在当前已验证能力内。
