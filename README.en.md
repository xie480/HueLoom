<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hueloom-logo-dark.svg">
  <img src="docs/assets/hueloom-logo.svg" width="400" alt="HueLoom · 绘序">
</picture>

<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

### From inspiration to finished artwork: one continuous AI creative workflow

**Cloud-based discovery · Local image generation · Preset management · Artwork review · Comic editing · Publishing handoff**

[Product requirements](docs/PRD.md) · [Installation and startup](#installation-and-startup) · [Comic editor guide](docs/comic-editor.md) · [Skill operations](skill/hueloom/references/operations.md) · [Command reference](skill/hueloom/references/commands.md)

</div>

---

## About HueLoom

HueLoom is a local-first workspace for AI illustrations, fan-made short comics, and serialized artwork. It reuses configured ComfyUI workflows directly.

Manage topic discovery, prompts and LoRA presets, batch generation, artwork selection, comic lettering, and publishing handoff in one workflow. HueLoom organizes the creative process; ComfyUI generates the images.

> The current main branch includes the workspace and workflow updates after v0.2.0. The v0.3.0 technical preview has not been released yet.

## Creative workflow

```mermaid
flowchart LR
    A["Cloud topic discovery"] --> B["Topic / series settings"]
    B --> C["Presets · prompts · storyboards"]
    C --> D["Review · add to batch"]
    D --> E["Local ComfyUI generation"]
    E --> F["Review · upscale · lettering"]
    F --> G["Publishing handoff"]
    G --> H["Rating · artwork review"]
    H --> B
```

## Core features

The screenshots below show the actual local GUI running in an isolated environment with synthetic sample assets and tasks, not real GPU-generated results.

### 01 · ComfyUI generation workspace

Anima and Krea 2 share the workspace while retaining independent prompts, LoRAs, presets, and settings. The original workflows remain unchanged.

The redesigned GUI unifies navigation, warm colors, heading hierarchy, and card states across the workspace, preset manager, topic manager, gallery, discovery and tasks, and comic editor. The generation action bar is separate from the parameter scrolling area. LoRA groups support search, group toggles, and enabled counts. Raised cards and shadows distinguish enabled LoRAs and active batch tasks; queued, running, completed, and failed tasks retain their status icons and labels. Parameter changes and submissions avoid recreating controls that are being edited.

| Capability | Details |
| :--- | :--- |
| Positive prompts | Add, remove, name, toggle, and collapse additional slots. Disabled text is retained; folding does not affect generation. Enabled nonempty slots are joined in display order, including Anima test prompts |
| Paste cleanup | Strip @ triggers and complete `<lora:name:weight>` tags when pasting positive prompts; complete prompts and LoRA triggers with an ASCII comma after paste or editing, while leaving empty fields empty |
| Seeds | Random, default (original workflow seed), and custom integer modes. Krea 2 has independent first- and second-pass settings; each batch freezes actual seeds |
| LoRAs and models | Add or remove Anima style / auxiliary-style and Krea 2 first- / second-pass cards dynamically, adjust weights and triggers, and load matching parameters from model previews |
| Generation controls | Existing workflow switches for speed/quality mode, HighRez, face/eye refinement, and final upscaling; free creation does not require a topic |
| Preset trial | When a preset queue is enabled, test the first entry against the current primary prompts with one independent candidate, without changing the queue, current settings or snapshots. Disabled while pending snapshots exist |
| Persistent drafts | Restore the last prompts, LoRAs, presets, parameters, and collapsed-slot states for each model in the same browser, without automatically generating images |

Krea 2 retains independent second-pass and negative prompts; per-line storyboard overrides do not append the extra slots again. Legacy string slots default to enabled. The first visit uses workflow defaults; drafts are separate from official presets and are lost if site data is cleared.

**Anima generation workspace**

![Anima generation workspace](docs/screenshots/01-anima-workbench.png)

**Krea 2 generation workspace**

![Krea 2 generation workspace](docs/screenshots/02-krea2-workbench.png)

**LoRA management**

![LoRA management](docs/screenshots/03-lora-management.png)

<details>
<summary><strong>LoRA cards and original workflow compatibility</strong></summary>

- Use the native Windows picker to select multiple `.safetensors` / `.sft` files. Confirm source paths and the ComfyUI `models/loras` destination before moving; duplicate names are not overwritten, and the model list refreshes afterward. A manual refresh is available without restarting the service.
- Cards support multiple references, cover selection, gallery import, replacement, and unlinking. Unlinking does not delete the original file; uploaded images are stored under ComfyUI's `input/anima_cards`.
- Anima cards compile from the actual API graph; Krea 2 retains the native rgthree first- and second-pass loaders, with empty groups passing the model and CLIP through. Enabled cards with nonzero effective weight prepend triggers to the corresponding positive prompt without overwriting original or negative inputs. Dragging and moving cards change only display order, not load order.
- Independent default layouts are stored in `anima-card-layout.json` and `krea-card-layout.json`. Reference metadata in `anima-card-references.json` is backed up alongside SQLite snapshots; the actual pictures remain in the local asset directory.

</details>

### 02 · Batch tasks and artwork review

- Add a snapshot to the batch to freeze and persist the current model, LoRAs, prompts, parameters, dimensions, and seeds. Edit the settings and add another snapshot; Generate runs saved snapshots serially in insertion order. Unsaved current settings are not added to the batch. With no queued snapshots, generation uses current settings directly.
- Watch node progress, preview archived results, and cancel the current batch without affecting completed artwork. The queue supports pause, resume, and verified retries; failed tasks do not automatically switch models.
- Decide whether to keep or delete each candidate. Compare originals, upscale independently, inspect parameters, retry fixed seeds, leave ratings and notes, or copy the original positive prompt with @ triggers removed.
- Anima final upscaling keeps both versions by default. With overwrite selected, the original is removed only after the new image is successfully archived and integrity-checked; failure or cancellation preserves it. Standalone upscaling also offers a keep-or-overwrite confirmation.
- The gallery organizes works by topic, date, title, and character. Cards show the LoRAs actually used at generation time rather than the current workspace toggles. Preview in-page, zoom with the wheel, or view original size.

**Artwork gallery and review**

- Import artwork through the native foreground Windows file picker. Select PNG/JPG/JPEG/WebP files, confirm their move to `外部导入/YYYY-MM-DD-外部导入/images/` under the artwork root, with no overwrites. Originals are removed only after verified copies and committed archive records. Externally edited artwork has no fabricated generation settings and supports previews, comic editing, selection and publishing preparation.

![Artwork gallery and review](docs/screenshots/05-gallery.png)

Artwork defaults to `D:\AIStudio\Works\题材\YYYY-MM-DD-标题`, with images under `images/` and JSON task manifests under `metadata/`. Legacy flat directories stay compatible; [art_layout_migrate.py](art_layout_migrate.py) supports preview and safe migration. Artwork is not automatically uploaded to chat.

### 03 · Preset management

- Manage LoRA sub-presets and complete generation presets separately. Complete presets persist models, LoRAs, prompts, and generation settings; both preset cards now offer one Load action that imports only the LoRA combination, preserving current prompts, collapsed fields, model, seed and other settings. Display enabled node aliases and filenames, and search either name. Historical topic and startup default restoration retain explicit full-config behavior; preset queues still use their saved snapshots.
- Preset previews support bulk upload, gallery import, cover selection, replacement, and removal. These edits affect display metadata only, not preset versions or topic bindings.
- Historical topics, revisions, and their exact preset references remain available in the collapsed history archive on the exploration page. New work is created independently in the workbench.
- Reuse parameters, compare presets, and suggest the next improvements from past artwork, failures, and ratings without automatically changing active series settings.

**Preset management**

![Preset management](docs/screenshots/04-combination-management.png)

### 04 · Daily topic discovery

Dot's independently scheduled cloud browser can discover topics while the PC is offline, with a recommended 07:00 Beijing-time schedule and no dependency on a local Codex session. It searches public works in configured topic groups and verifies source screenshots, plots, framing, captions, and visible engagement. Inaccessible or insufficient evidence is reported as such.

- The candidate inbox supports the latest exploration day, all dates, or one date, with independent topic-group, short-comic / polished-illustration, and status filters. Review sources, verified character settings, new creative briefs, and historical storyboards.
- New candidates distinguish popular-character illustrations from three short-comic formats: single scene, independent character reactions, and continuous story. Illustrations verify canon and popularity and favor compositions within Anima's stable capabilities. Comics provide a first-person brief (no dialogue for the user); each model's copy button supplies a creative brief to Gemini for developing character dialogue, storyboards and independent per-image prompts. Historical candidates retain their original per-panel instructions. Nothing is generated or published automatically.
- Mark a candidate as adopted or ignored without opening the workbench. Both are explicit, correctable decisions; old deleted tombstones are shown as ignored and are not treated as negative preferences. Adopted candidates can separately transfer the title and characters into the workbench while retaining current prompts, LoRAs, storyboard, and other settings. No topic, generation task, publication, or file deletion occurs automatically. With user authorization, the minimal explicit feedback informs future personalized topic ranking without replacing source verification.
- Authorized structured candidate JSON provides incremental cloud-to-local handoff; packages are retained while offline and imported idempotently upon reconnection. See the [discovery protocol](skill/hueloom/references/discovery-task.md) and [candidate import guide](skill/hueloom/references/candidates.md).

**Discovery and tasks**

![Discovery and tasks](docs/screenshots/07-exploration.png)

### 05 · Comic editing and post-production

Open an artwork copy from results or the gallery. Alternatively, import multiple gallery images in click order or local files in the standalone editor. It includes **127 editable assets** (22 speech bubbles, 17 text effects, 28 sound effects, 30 emotion symbols, 18 scene effects, and 12 narration decorations), plus custom transparent PNGs, safe SVGs, Chinese/Japanese/English lettering, and horizontal or vertical text with right-to-left or left-to-right column order.

- Search, drag, and favorite assets; preview fonts, weight, and effects with the current dialogue. Adjust bubble tails, size, and rotation; use layers, multiselect, and undo/redo.
- The Script tool assigns lines to panels or targets explicit panels, for example `1 | 云朵 | 下雨啦！`. Assignment appends layers.
- Download, save as, or confirm overwrite for one image. Gallery panels may be saved in the original folder as new images kept by default. Batch PNG export writes ordered panels into a new folder under the chosen destination.
- Project copies autosave in IndexedDB for the current browser and site, allowing editing to resume. Clearing site data loses projects; deleting gallery entries does not clear saved editor copies.
- Initiate Image2 edits on explicitly selected existing works through the Codex Skill. The result is registered as a new version without overwriting the original.

**Comic editor**

![Comic editor](docs/screenshots/08-comic-editor.png)

See the [comic editor guide](docs/comic-editor.md).

### 06 · Publishing handoff and review

- Publishing Management offers one-click 2× AnimeSharp upscaling of each original in the current draft, with serial isolated requests. Originals, prior draft revisions and prior packages remain intact; only after every output is verified does the new draft revision reference the enlarged originals. Split position, frame order, cover, crop ratio and captions are preserved. Progress can resume after reload; cancellation does not submit anything. The 40-million-pixel and export limits still apply; model inference may slightly alter baked-in text.

The publishing page includes a local preview profile for a Douyin nickname and avatar, shown in the simulated feed and detail views. It does not change the actual account or posting draft and is not included in the exported submission package.

Choose final assets and optionally edit the title (up to 20 Unicode characters), description, tags, and asset order. Douyin image sets can be prepared locally even with an empty caption; account, schedule, AI disclosure, visibility, and rights acknowledgement are not required for local packaging. The user completes the actual submission on the platform.

| Platform | Publishing method |
| :--- | :--- |
| Douyin | Integrates with [social-auto-upload's douyin-upload Skill](https://github.com/dreammis/social-auto-upload/tree/main/skills/douyin-upload) and sau CLI. MP4 submissions require confirmation; image sets are handed off to the native Creator Center |
| Xiaohongshu | Prepare image/text materials and captions, then hand them off to the authorized Creator Center |
| Bilibili | Prepare submission content and materials, then hand them off to the authorized Creator Center |

Publishing requires confirmation every time, with account sign-in, AI disclosure, asset rights, and actual publication results verified. No unattended auto-posting; review uses only authorized actual engagement data.

---

## Installation and startup

### Prerequisites

- Windows, Python 3.13, uv, Chrome, Codex
- A configured local ComfyUI at `http://127.0.0.1:8188` by default
- Original Anima and Krea 2 workflows, required models, and custom nodes (AnimaLoRACards, EasyUseAnima, rgthree, etc.)

The project reuses existing generation assets and will not download models or replace workflows automatically. HueLoom's Python environment is separate from ComfyUI.

> **HueLoom remains a technical preview.** Anima/Krea 2 support depends on specific node layouts. The project does not bundle these workflows, models, LoRAs, or custom nodes and does not guarantee arbitrary workflows. Obtain compatible workflows and dependencies you are legally permitted to use. After initial configuration, verify the scan, directories, and cards before generating. Do not force-submit if the node layout does not match.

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

Closing the last HueLoom tab (including the standalone comic editor) waits about 20 seconds, then stops both services only when the HueLoom and ComfyUI queues are idle and process ownership can be verified. Refreshing or leaving another tab open does not stop them. CLI-only startup stays active if no browser page has been opened. Unverified queue state or process ownership postpones shutdown. Reopen using the original launcher.

The default read path is `E:\AI\ComfyUI_windows_portable\ComfyUI`. Set `COMFY_ROOT` for another installation and check the workflow filenames in [bridge.py](bridge.py). Initial scans or workflow updates use Chrome to unfold native subgraphs in the background without modifying the original workflow.

### 2. Install the Codex Skill

```powershell
pwsh -File .\install-skills.ps1
```

Publishing integration is optional; see "Platform dependencies" below. The script does not overwrite existing Skills with the same name. HueLoom Skill installation works without the publishing tool.

After installation, use `$hueloom` in a new session to manage HueLoom in natural language. For example:

> Use hueloom to find ideas worth turning into an illustration series. Give me themes and creative briefs first; do not generate images yet.

> Use my selected generation preset to prepare three candidates. Let me review the final prompts and parameters first.

The GUI and Skill share the same local business interface and database, so planning can begin in chat and review can continue in the workspace.

### 3. Connect scheduled daily discovery (recommended)

Topic discovery runs through **Dot's own cloud schedule and browser**. Windows handles image generation, archiving, and authorized publishing only. Skill installation does not create scheduled jobs automatically.

- In a Dot conversation, choose a private discovery-report Page, creative direction, and schedule (recommended 07:00 Beijing time); Dot creates and verifies its own task. When migrating an existing Codex schedule, switch the execution entry point, and pause the old task after verifying the new one.
- Follow the [topic discovery task prompt](skill/hueloom/references/discovery-task.md) to search configured topic groups, targeting three candidates per group (up to 36 across 12 groups), and report actual counts when evidence is insufficient. Append a verifiable execution report with sources, searches, filtering reasons, and blockers regardless of recommendations; notify separately only for high-quality discoveries or actionable blockers.
- Confirmed offline text plans can be synchronized as needed upon reconnecting. Scheduled jobs do not automatically generate images or publish.
- Retain structured candidate JSON and coverage receipts after each run. Once Windows is online and synchronization is authorized, import into the local inbox via [candidate-import](skill/hueloom/references/candidates.md) or "Discovery and tasks → Daily discovery candidates → Import JSON" and verify by reading back. Keep the original package while offline and synchronize idempotently after reconnecting. Page backups or text reports alone do not populate the database.
- New candidates distinguish popular-character illustrations from three short-comic formats: single scene, independent character reactions, and continuous story. Illustrations verify canon and popularity and favor compositions within Anima's stable capabilities. Comics provide a first-person brief (no dialogue for the user); each model's copy button supplies a creative brief to Gemini for developing character dialogue, storyboards and independent per-image prompts. Historical candidates retain their original per-panel instructions. Nothing is generated or published automatically.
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

**Isolated acceptance:** The redesigned GUI has been checked in Windows Chrome at desktop and narrow widths across the workspace, LoRA, presets, topics, gallery, discovery, and comic pages. Checks covered slot folding, paste cleanup, toggles, batch interaction, and preserving editing state during submission. Comic end-to-end tests covered all 127 asset previews, layer persistence, and single/batch export. UI and synthetic fixture checks do not establish real GPU generation or capacity.

**Previous verification:** Actual Anima / Krea 2 generation, standalone upscaling, versioned preset binding, artwork retention boundaries, reference images, and backup restoration. A manual Dot cloud-browser trial accessed public Bilibili and Douyin works and verified screenshots; Douyin and Xiaohongshu searches may require sign-in.

**Still to verify:** Full real-workflow regression after this update, actual platform submission and engagement data, Image2 editing of selected artwork, physical mobile devices, native folder authorization, cross-device font consistency, and peak memory during large batches. Automatic cloud/local two-way synchronization and unattended cross-platform follow-up are not claimed as verified capabilities.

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
