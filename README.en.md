<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hueloom-logo-dark.svg">
  <img src="docs/assets/hueloom-logo.svg" width="400" alt="HueLoom · 绘序">
</picture>

<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

### From inspiration to finished artwork: one continuous AI creative workflow

**Cloud-based discovery · Local image generation · Preset management · Artwork review · Comic editing · Cross-platform publishing**

[Product requirements](docs/PRD.md) · [Installation and startup](#installation-and-startup) · [Comic editor guide](docs/comic-editor.md) · [Skill operations](skill/hueloom/references/operations.md) · [Command reference](skill/hueloom/references/commands.md)

</div>

---

## About HueLoom

HueLoom is a **local-first creative management system** for AI illustrations, fan-made short comics, and serialized content.

It provides a lightweight, unified creative workspace on top of existing ComfyUI workflows, together with a local Codex Skill and Dot-managed cloud schedules for topic discovery, creative presets, storyboarding, artwork selection, comic lettering, and publishing records. Manage LoRAs, prompts, and tasks without moving around the ComfyUI canvas; add dialogue and effects to generated images without opening another image editor.

- **Quality first:** Reuse existing Anima and Krea 2 workflows without replacing your models or lowering generation settings.
- **Plan in the cloud, execute locally:** Discover topics and retain text plans while the computer is offline, then execute when it reconnects.
- **User control:** Model presets, approved topics, generation plans, artwork retention, and publishing require user confirmation.

## Creative workflow

```mermaid
flowchart LR
    A["Daily topic discovery"] --> B["Topic / series settings"]
    B --> C["Presets · prompts · storyboards"]
    C --> D{"Review generation plan"}
    D --> E["Local ComfyUI generation"]
    E --> F["Candidate artwork review"]
    F --> G["Comic lettering · Image2 editing"]
    G --> H["Publishing handoff"]
    H --> I["Rating · artwork review"]
    I --> B
```

## Core features

When adding Anima or Krea2 LoRA nodes, use the native Windows file picker to select multiple .safetensors / .sft files. Check the source paths and ComfyUI models/loras destination before confirming the move; duplicate names are not overwritten and the list refreshes automatically afterward.

Select, preview, and import multiple LoRA reference images directly from the gallery without changing the original artwork files. The generation action bar stays at the lower-right corner. Unified dialog titles and close buttons do not scroll with their contents.

### 01 · Daily topic discovery

Find ideas worth turning into an ongoing series instead of relying solely on spontaneous inspiration.

- The recommended default is **07:00 Beijing time** daily, using Dot's independently scheduled cloud browser without requiring Windows, a Codex session, or Codex quota.
- Search and open public fan works on Douyin, Xiaohongshu, and Bilibili. Use screenshots to verify plots, captions, framing, and visible engagement data; report sign-in or access restrictions honestly.
- Deduplicate topics, audiences, plot mechanisms, and historical leads. Notify only when an idea is worth exploring.
- Supports manual discovery, custom discovery times, and saving proposals. Filter the daily discovery inbox by date, topic group, short comic / polished illustration category, and status; review source evidence and original storyboards. Ignored or deleted candidates are not restored during later synchronization. Only after the user approves and selects a complete preset does a candidate become an official topic.

The candidate inbox supports the latest exploration day, all dates, or a specific day, independently of the topic group, category, and review status. Closing the last HueLoom tab (including the comic editor) waits about 20 seconds, then stops both local services once the HueLoom and ComfyUI queues are idle. Refreshing or leaving another tab open does not stop the services. CLI-only startup remains active if no browser page has been opened. Unverified process ownership or queue state postpones shutdown. Use the original launcher to reopen HueLoom.

### 02 · ComfyUI generation workspace

The initial release directly supports **Anima** and **Krea 2**, controlling existing workflows rather than reimplementing image generation.

| Capability | Details |
| :--- | :--- |
| Prompts | Edit positive and negative prompts and original Prompt Studio fields; supports standalone test prompts and add/remove, name, and independently enable positive prompt slots, joined in display order with disabled and empty slots skipped. Krea 2 second-stage and negative prompts remain independent. Pasting into positive prompts automatically strips @ trigger words and `<lora:name:weight>` tags; prompt and LoRA trigger fields automatically end with an ASCII comma after pasting or completing an edit, while empty fields stay empty |
| Model presets | Browse original model presets and multiple reference images; load matching parameters in one click |
| LoRA cards | Separate art-style and auxiliary-style categories; toggle independently, adjust weights, inspect triggers, and save display aliases |
| Dynamic cards | Add, remove, or reorder Anima style / auxiliary-style and Krea2 first- and second-pass nodes by dragging or buttons; supports bulk reference upload, replacement, unlinking, and cover selection |
| Visual presets | Browse preset reference images, name and save presets, load by version, and preserve the original connection order |
| Seeds | Random, default (the original workflow seed), or custom integer. Krea 2 has independent first- and second-stage settings; each batch freezes the actual seeds. |
| Generation controls | Original workflow switches for speed/quality mode, HighRez, face/eye refinement, and final upscaling |
| Candidates and storyboards | Multiple candidates, multiple panels, random or fixed-seed retries, and sequential generation |
| Automatic drafts | Anima / Krea 2 remember their last prompts, LoRA toggles and weights, presets, and parameters; restore after refresh or restart in the same browser without automatically generating images |

The first visit uses the actual workflow defaults; subsequent visits restore the same browser's local drafts. Drafts are independent of official presets; clearing site data removes drafts. Rescanning or incompatible source workflow versions may restore original settings. The workspace has consistent custom menus, scrollbars, and a two-column LoRA layout. Images open in an in-page dialog, fit the window by default, and support wheel zoom and viewing at original size.

Everyday generation supports free creation without linking a topic; a blank title receives a random name, the default candidate count is one, and characters and storyboard panels may be left blank.

Optional positive slots support inline names and independent toggles. Enabled nonempty slots are appended in display order after the main positive prompt; disabled text is retained but omitted from generation. Legacy string slots default to enabled. Each slot's text area can be collapsed without disabling it or changing the actual prompt. Workbench drafts retain collapsed state per model; loading a full combination opens slots by default. Full combinations and batch snapshots retain original slots, not fold state. Per-line storyboard overrides replace the main positive prompt, including the extra slots.

Krea2 preserves the native rgthree first- and second-pass loaders. Dynamic cards actually add or remove their LoRA inputs; empty groups pass the model and CLIP through directly, preserving sampling chains and load order. Each card has configurable trigger words, prepended automatically to the corresponding stage's independent positive prompt when enabled with nonzero effective weight; original inputs are not overwritten and negative prompts are unaffected. Older layouts remain compatible. Anima card layouts compile from the actual API graph, automatically wiring previous links, main-chain output, and trigger ports when cards are added or removed. Original ComfyUI JSON is a read-only baseline, and saved complete presets retain their layouts. Dragging or moving cards up/down changes their display position only, not LoRA load order. The picker fetches a new model list from ComfyUI or can explicitly refresh via "Refresh LoRA list" after model file copying without restarting the service.

Reference images are independent metadata for each card and LoRA file, persisted locally in anima-card-references.json. Multiple images upload to ComfyUI's input/anima_cards; removing a reference only unlinks it and does not delete the file. Anima and Krea2 default layouts are stored separately in anima-card-layout.json and krea-card-layout.json; neither the original workflow nor the other layout is modified. Workspace backups save .anima-cards.json metadata alongside SQLite snapshots and restore the matching snapshot. Actual reference image pixels remain in the local asset directory.

### 03 · Topic and preset management

Keep series consistent in style and settings instead of reconfiguring everything each time.

- Save each topic's creative direction, character settings, guidelines, quality goals, and publishing preferences.
- Distinguish **LoRA sub-presets** from **complete generation presets**, which include models, LoRAs, and generation configuration.
- Topics reference explicit preset versions. AI can suggest revisions to topic settings, taking effect only after user approval.
- In preset management, complete presets and LoRA sub-presets support bulk preview uploads, import from the artwork gallery, cover selection, replacement, and removal. Only display metadata changes, not versions, generation settings, or topic bindings. Removing a preview does not delete its original image.
- Preset cards and preset selection dialogs display the enabled LoRA node aliases and full filenames; either can be searched.
- Review historic artwork, reuse previous parameters, and compare identical preset versions. The user explicitly chooses the default preset.

### 04 · Artwork gallery and post-production

- Manage artwork by topic, date, title, and character; each installment records its candidate and final selected assets separately.
- Each candidate requires a keep-or-delete decision. Unreviewed results are not automatically cleaned up. Deleting artwork removes its gallery entry and corresponding metadata, leaving no empty card.
- Add multiple frozen LoRA/prompt/workflow/parameter snapshots to the persistent batch queue; generate to run them serially in insertion order. With no queued snapshot, direct generation remains available. Each LoRA group can be disabled independently.
- Anima final upscaling retains both versions by default; an explicit overwrite option clears the pre-upscale image only after verified successful archiving. Standalone upscaling offers a keep-or-overwrite choice. Failure or cancellation preserves the original.
- Compare originals, upscale independently, inspect generation parameters, copy the original positive prompt in one click (stripping @ triggers without changing the source record), retry fixed seeds, and save ratings and notes.
- Artwork cards display the LoRAs actually used from the immutable generation-time task summary. Traceable standalone upscaling inherits the original record rather than reading current generation toggles.
- Use the Skill to initiate Image2 editing on explicitly selected, retained works, for example to add bubbles/dialogue or adjust the image. Edits are recorded as new versions without overwriting the original.
- Artwork defaults to `D:\AIStudio\Works\题材\YYYY-MM-DD-标题`: `images/` contains images and `metadata/` contains JSON task manifests. Legacy flat directories remain compatible; `art_layout_migrate.py` provides preview and safe migration. Local images are not automatically uploaded into chat.

#### Comic editor · Short comic lettering

Open a copy of the current artwork using **Comic editor** in generation results or the gallery. You can also open the editor from navigation, choose images from the **Artwork gallery** in click order, or use **Local import** to select multiple files. Bottom arrows reorder panels. Autosave only writes the browser copy.

Includes **127 editable assets**: 22 dialogue bubbles, 17 text effects, 28 sound effects, 30 emotion symbols, 18 scene effects, and 12 narration decorations. Supports Chinese, Japanese, and English lettering, horizontal and vertical writing, and custom transparent PNGs and safe SVGs.

1. Search or drag in bubbles, text, sound effects, emotions, effects, and narration from the 127 built-in presets. Star a favorite, or use **Save style** to add adjusted text or graphics to custom assets.
2. On the right, preview fonts, weight, and effects with current dialogue; enter exact numeric values beside sliders. Drag the blue dot to adjust the tail, corner handles to resize, and the top circle to rotate. Hold Shift for multiselect; Ctrl+Z undoes changes.
3. **Script** supports line-by-line dialogue and specified panel numbers, e.g. `1 | 云朵 | 下雨啦！` and `2 | 旁白 | 第二天`. Assignment appends layers.
4. **Export current image** can save PNG, download, or overwrite after confirmation. Gallery panels can be saved as new pending-review images in their original folder. **Batch PNG** writes numbered panels into a new folder under the selected destination. After reviewing the finished comic, select the numbered images manually in the Douyin or Xiaohongshu publishing interface.

Projects autosave in IndexedDB for the current browser and site, supporting multiple projects, layer operations, undo/redo, zooming/panning, and restoration after restart. Continue editing using the same address and browser profile; clearing site data loses projects. Deleting gallery artwork does not clear saved editor copies. See the [operations, limitations, and verification guide](docs/comic-editor.md).

### 05 · One-click cross-platform publishing handoff

Generate a publishing draft from selected final assets, prepare titles, descriptions, tags, asset order, target account, collections, and schedule centrally, and then open the relevant platform's submission workflow.

| Platform | Publishing method |
| :--- | :--- |
| Douyin | Integrates with [social-auto-upload's douyin-upload Skill](https://github.com/dreammis/social-auto-upload/tree/main/skills/douyin-upload) and sau CLI. Supports confirmed MP4 video submission; image sets use the native Creator Center to verify AI disclosure |
| Xiaohongshu | Prepare image/text materials and captions; transfer them to the authorized Creator Center in one click |
| Bilibili | Prepare submission content and materials, then hand off to the authorized Creator Center |

> Publishing is confirmed by the user each time, never unattended auto-posting. Account sign-in, native AI disclosure, asset rights, and final submission must be checked; a result is recorded only after verifying the actual publication link or status.

### 06 · Task queue and AI review

- Freeze complete prompts, model, LoRAs, weights, sizes, seeds, and storyboard before generation; execute each confirmed plan.
- Clicking Generate in the workspace after setting the image count submits immediately, without an extra confirmation dialog. Cancel the whole current batch without affecting completed artwork.
- Watch generation progress live. Once results are saved, preview, retain, delete, or upscale them separately; retaining marks artwork as accepted.
- The queue supports pause, resume, cancel, and verified retries. Failed tasks explain the cause first instead of replacing models or retrying blindly.
- Resume offline cloud plans through unique IDs to prevent duplicate submissions.
- Suggest improvements based on user ratings, failures, past works, and authorized actual engagement data, without automatically changing active series settings.

---

## Installation and startup

### Prerequisites

- Windows, Python 3.13, uv, Chrome, Codex
- A configured local ComfyUI at `http://127.0.0.1:8188` by default
- Original Anima and Krea 2 workflows, required models, and custom nodes (AnimaLoRACards, EasyUseAnima, rgthree, etc.)

The project reuses existing generation assets and will not download models or replace workflows automatically. HueLoom's Python environment is separate from ComfyUI.

> **The first public release is a technical preview.** Anima/Krea 2 support depends on specific node layouts. The project does not bundle these workflows, models, LoRAs, or custom nodes and does not guarantee arbitrary workflows. Obtain compatible workflows and dependencies you are legally permitted to use. After initial configuration, verify the scan, directories, and cards before generating. Do not force-submit if the node layout does not match.

For a first installation, configure paths in PowerShell (replace the examples with your own authorized local installation paths):

```powershell
$env:COMFY_ROOT = 'C:\AI\ComfyUI_windows_portable\ComfyUI'
$env:HUE_HOME = Join-Path $env:LOCALAPPDATA 'HueLoom'
$env:HUE_WORKS = Join-Path $env:HUE_HOME 'works'
$env:HUE_SCRATCH = Join-Path $env:HUE_HOME 'scratch'
```

Optional variables: `HUE_ANIMA_WORKFLOW` and `HUE_KREA2_WORKFLOW` specify the actual compatible JSON filenames within `COMFY_ROOT/user/default/workflows`; `HUE_SAU` specifies the independent publishing tool directory. Use the same environment variables for startup and runtime commands. Existing installation paths retain compatible legacy defaults; otherwise startup uses `%LOCALAPPDATA%\HueLoom`. To double-click the BAT file with custom paths, first configure Windows environment variables and reopen your terminal; the script does not automatically change system environment variables.

For the standalone comic editor, run `pwsh -File .\install.ps1 -SkipScan`, then `pwsh -File .\启动绘序.ps1 -NoComfy` and open `http://127.0.0.1:8177/comic.html`; no ComfyUI is required. Image generation is unavailable without a compatible configured workflow.

### 1. Install the local workspace

Open PowerShell in the project root:

```powershell
pwsh -File .\install.ps1
pwsh -File .\启动绘序.ps1
```

Windows users can double-click `启动绘序.bat` directly without changing .ps1 file associations or system execution policies.

Open **[Local workspace · 127.0.0.1:8177](http://127.0.0.1:8177/)**.

By default, the HueLoom startup script starts ComfyUI if it is not running (with `--disable-auto-launch`) and opens only HueLoom, not the ComfyUI page. An existing service is reused; use `-NoComfy` to start HueLoom alone.

The top ComfyUI status updates every four seconds. On disconnection, manually recheck or confirm the startup/restart of portable ComfyUI. It will not restart automatically, and restart is refused while tasks are running or queued. Recovery retains verified output paths; HUE_COMFY_OUTPUT_DIR can also be set.

The default read path is `E:\AI\ComfyUI_windows_portable\ComfyUI`. Set `COMFY_ROOT` for another installation and check the workflow filenames in [bridge.py](bridge.py). Initial scans or workflow updates use Chrome to unfold native subgraphs in the background without modifying the original workflow.

### 2. Install the Codex Skill

```powershell
pwsh -File .\install-skills.ps1
```

Publishing integration is optional; see "Platform dependencies" below. The script does not overwrite existing Skills with the same name. HueLoom Skill installation works without the publishing tool.

After installation, use `$hueloom` in a new session to manage HueLoom in natural language. For example:

> Use hueloom to find ideas worth turning into an illustration series. Give me themes and storyboards first; do not generate images yet.

> Use my selected generation preset to prepare three candidates. Let me review the final prompts and parameters first.

The GUI and Skill share the same local business interface and database, so planning can begin in chat and review can continue in the workspace.

### 3. Connect scheduled daily discovery (recommended)

Topic discovery runs through **Dot's own cloud schedule and browser**. Windows handles image generation, archiving, and authorized publishing only. Skill installation does not create scheduled jobs automatically.

- In a Dot conversation, choose a private discovery-report Page, creative direction, and schedule (recommended 07:00 Beijing time); Dot creates and verifies its own task. When migrating an existing Codex schedule, switch the execution entry point, and pause the old task after verifying the new one.
- Follow the [topic discovery task prompt](skill/hueloom/references/discovery-task.md) to search configured topic groups, targeting three candidates per group (up to 36 across 12 groups), and report actual counts when evidence is insufficient. Append a verifiable execution report with sources, searches, filtering reasons, and blockers regardless of recommendations; notify separately only for high-quality discoveries or actionable blockers.
- Confirmed offline text plans can be synchronized as needed upon reconnecting. Scheduled jobs do not automatically generate images or publish.
- Retain structured candidate JSON and coverage receipts after each run. Once Windows is online and synchronization is authorized, import into the local inbox via [candidate-import](skill/hueloom/references/candidates.md) or "Discovery and tasks → Daily discovery candidates → Import JSON" and verify by reading back. Keep the original package while offline and synchronize idempotently after reconnecting. Page backups or text reports alone do not populate the database.
- Candidate details provide separate Anima and Krea2 instructions for every illustration or storyboard panel, ready for any AI assistant. Anima outputs English tags; Krea2 outputs English natural language (see the [official Krea 2 prompting guide](https://github.com/krea-ai/krea-2/blob/main/docs/prompting.md)). Both include distinct positive and negative prompts. Existing candidates are supported; no automatic network or image generation.
- The workspace's manual discovery and schedule-editing entries copy Dot instructions for execution in a Dot conversation. Image2 editing and local creation remain Codex Skill tasks. Do not use Codex sessions to run discovery or take over account sign-in.

See the [cloud and publishing operations guide](skill/hueloom/references/operations.md) for detailed configuration and permission boundaries. Scheduled and manual discovery share the [complete execution protocol](skill/hueloom/references/discovery-task.md). Update the prompt of existing Dot jobs while preserving the schedule; when migrating older Codex tasks, create and verify a Dot job before pausing the old one, avoiding duplicate runs.

<details>
<summary><strong>Platform dependencies (social-auto-upload)</strong></summary>

The local publishing tool lives at `D:\Codex\HueLoom\social-auto-upload` and uses a separate Python 3.12 environment. The upstream project is pinned to [ea113097](https://github.com/dreammis/social-auto-upload/tree/ea113097bd14956975129f0008ecccd221d02218).

Install dependencies in that directory:

```powershell
uv sync --frozen --python 3.12
```

Follow the project's instructions to install `tinycss2`, `beautifulsoup4`, and `markdown`; create `conf.py` from `conf.example.py`. Set `PLAYWRIGHT_BROWSERS_PATH` to `D:\Codex\HueLoom\browsers`, then run:

```powershell
.\.venv\Scripts\patchright.exe install chromium
```

For Douyin videos, [publish.py](publish.py) reads the specified publishing draft version and video, then submits after individual confirmation. The user verifies account sign-in, native disclosure, and asset rights; credentials are kept outside the project and artwork directories.

</details>

---

## Architecture

```mermaid
flowchart TB
    subgraph Cloud["Cloud: planning and discovery"]
        Explore["Dot scheduler + cloud browser screenshots"]
        Reports["Private Page · discovery reports / text plans"]
        Explore --> Reports
    end
    subgraph Local["Windows: creation and execution"]
        Skill["Codex / hueloom Skill"]
        GUI["HueLoom GUI · :8177"]
        API["Local FastAPI"]
        DB[("SQLite · versions / tasks / artwork")]
        Worker["Sequential worker"]
        Comfy["ComfyUI · :8188"]
        Works["Artwork archive and review"]
        Publish["Publishing handoff / sau CLI"]
    end
    Reports <-->|"Authorized text handoff / independent incremental backups"| Skill
    Skill <--> API
    GUI <--> API
    API <--> DB
    API --> Worker --> Comfy --> Works
    Works --> API
    API --> Publish
```

<details>
<summary><strong>Data directories, execution, and backups</strong></summary>

| Path | Purpose |
| :--- | :--- |
| `D:\AIStudio\HueLoom` | Local database, edit/video inboxes, and backups |
| `D:\AIStudio\HueLoom\runtime` | Independent Python environment |
| `D:\AIStudio\Works` | Artwork organized by theme and installment |
| `D:\Codex\HueLoom` | Intermediate files, tests, browser, and publishing dependencies |

Use `HUE_HOME`, `HUE_WORKS`, and `COMFY_ROOT` to configure these paths.

- [bridge.py](bridge.py) invokes native `graphToPrompt` and scans the actual workflows and mappings.
- [workflow.py](workflow.py) freezes generation plans and card-chain parameters, keeping original workflows unchanged. The Anima reference adapter uses the appropriate unfolded graph when enabled or bypassed; Krea 2 negative prompts apply only to the stages connected in the original graph.
- [studio.py](studio.py) manages immutable versions, confirmation status, and artwork file digests. Running tasks can be canceled by ComfyUI ID, but arbitrary-step pause/resume is not guaranteed.
- Local output paths come from ComfyUI runtime settings; artwork is archived on the same volume. Independent upscaling reuses the original without repeating the initial sampling pass. Cross-volume migration requires directory planning.

Click "Backup" in the workspace to save a consistent SQLite snapshot. Protect the database, artwork files, original workflows, models, and reference images separately. Backups do not contain image files or sign-in credentials.

Restore with `python restore.py 备份绝对路径 全新目录` (absolute backup path, new directory), without overwriting the original data directory. See [restore.py](restore.py) and the [operations guide](skill/hueloom/references/operations.md).

</details>

## Verification and development

```powershell
$py = 'D:\AIStudio\HueLoom\runtime\Scripts\python.exe'

& $py -B .\skill\hueloom\scripts\loom.py progress
& $py -B .\skill\hueloom\scripts\loom.py assets
& $py -B -m unittest discover -s tests
& $py -B tests/browser_flow.py
& $py -B tests/comic_flow.py
```

**Verified:** 23 backend tests, desktop and narrow-window browser regression tests; end-to-end Chrome tests for the comic editor (127 asset previews, persistent panels and layers, restart recovery, original-size individual/batch exports, and unchanged originals). Previous acceptance included actual Anima/Krea 2 generation, independent upscaling, two-candidate confirmation boundaries, versioned preset binding, reference images, and backup restoration. Tests use independent databases and ports and do not automatically submit actual generation tasks.

**Verified cloud discovery:** A manual Dot cloud-browser trial accessed publicly available Bilibili and Douyin works, analyzed screenshots, and appended verification reports. In-platform searches on Douyin and Xiaohongshu may require sign-in. The first automatic run after migration must be verified separately; access to all platforms is not guaranteed every time.

**Not yet verified:** Complete first scheduled discovery after migration, actual platform publishing and account engagement data, Image2 editing on user-selected artwork, physical mobile devices for comic editing, native folder permission prompts, cross-device font consistency, and peak memory for large batches. Unattended cross-platform follow-up and automatic two-way cloud/local synchronization are not currently claimed as verified capabilities.

<details>
<summary><strong>Troubleshooting</strong></summary>

- Workspace will not open: check port 8177 and `D:\Codex\HueLoom\temp\service.err`.
- Workflow scan fails: check port 8188, Chrome, original workflow version, and plugins; rescan and review the mappings.
- Missing models or cards: restore the original models and rescan; models are not downloaded or replaced automatically. Old snapshots are still traceable.
- Masks Combine Batch reports an empty mask during face/eye refinement: retain the failing configuration and let the user decide whether to adjust the refinement switches.
- Submission times out: verify the platform's work list and review history first. Never resubmit blindly.

</details>

## License

Original project code and documentation are MIT-licensed ([LICENSE](LICENSE)). External dependencies, workflows, models, third-party works, and project branding are not granted additional rights through this license. See the [third-party notices](THIRD_PARTY_NOTICES.md).

---

<div align="center">

**HueLoom · 绘序**

Make every creation an asset for the next.

</div>
