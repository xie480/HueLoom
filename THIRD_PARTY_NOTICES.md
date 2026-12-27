# Licensing and third-party notices

The MIT license applies to the original HueLoom source code, scripts, Skill instructions
and documentation authored by Yilena, including programmatically drawn original comic
presets. It does not grant additional rights to third-party material, trademarks,
brand identities (including any third-party marks or fonts used in logo artwork),
characters, game IP, screenshots, prompts supplied by users, or content created using
external models. Users must verify their rights before publishing output.

This release is source-only. It does not contain Python wheels, third-party library
source or binaries, Python itself, browser binaries, ComfyUI, custom nodes, workflow
JSON files, model weights, LoRA weights, reference images, fonts, user databases, account
credentials or login sessions. Installed software remains subject to its own license.
The Windows launcher references existing local software; the logo/favicon artwork
is project branding and does not convey any trademark license.

## External Python packages

The versions are pinned in requirements.txt. License identifiers below are reported
by the corresponding installed distribution metadata; each distribution supplies
its own license notices, including any bundled/transitive components.

| Package | Version | License (package metadata) | Upstream |
|---|---:|---|---|
| FastAPI | 0.135.1 | MIT | https://github.com/fastapi/fastapi |
| Uvicorn | 0.34.2 | BSD-3-Clause | https://github.com/Kludex/uvicorn |
| Pillow | 12.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| Playwright | 1.66.1 | Apache-2.0 | https://github.com/microsoft/playwright-python |
| Requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| websocket-client | 1.9.2 | Apache-2.0 | https://github.com/websocket-client/websocket-client |
| HTTPX | 0.28.1 | BSD-3-Clause | https://github.com/encode/httpx |

## Optional external integrations

- ComfyUI and any installed Anima/Krea 2 workflows, model files and custom nodes
  (including EasyUseAnima) are independent local prerequisites, not licensed or
  redistributed by HueLoom. Users must obtain them lawfully from their authors.
- social-auto-upload by dreammis is an optional, separate installation. At the
  referenced revision ea113097bd14956975129f0008ecccd221d02218 its LICENSE is
  MIT, copyright (c) 2023 dreammis:
  https://github.com/dreammis/social-auto-upload/blob/ea113097bd14956975129f0008ecccd221d02218/LICENSE
  HueLoom does not include the external project, its browser binaries,
  douyin-upload Skill, or user tokens. Installation of that project is optional
  and must preserve the upstream LICENSE.
- Google Chrome, Codex and other provider services are obtained separately,
  under their own terms. Windows system fonts in the comic editor are referred to by
  family name, not distributed.
- Public works linked for exploration are references only; their pictures,
  dialogue, music and other protected expression are not included or relicensed.
