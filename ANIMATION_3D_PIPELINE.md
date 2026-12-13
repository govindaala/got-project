# GOT Three.js + WebGL 2.0 test pipeline

This is an isolated 3D test path. The existing 2D pipeline and its files remain available and are not overwritten.

## Test scope
- Default duration: 1 minute, planned as 8 scenes. Scene durations are normalized to the requested silent-video runtime.
- Three.js r180 with WebGL 2.0.
- Gemini and NVIDIA use the existing configured free-tier model IDs and existing environment secrets only.
- The story and character bible are generated first.
- One shared procedural character module is generated once and reused unchanged in every scene.
- Each scene is a JavaScript ES module that adds 3D geometry, lighting and animation to a shared runtime.
- Node checks generated module syntax before Chromium rendering.
- Chromium uses headless WebGL2 / SwiftShader where available; FFmpeg assembles the silent video.
- Existing Hindi translation, Edge TTS voice, karaoke subtitles and final assembly are reused. If Hindi speech for a scene is longer than its silent visual, the final cut extends that scene's last frame rather than cutting off speech.

## 3D model strategy for this first test
The first test creates characters and props from Three.js geometries/materials. It does not call a paid image or 3D model generation API and does not download external GLB assets. This keeps the test offline at render time and avoids hidden asset costs. Procedural models are a first-pass visual test, not a promise of studio-grade rigged character quality.

## Run
GitHub → Actions → GOT Three.js WebGL2 3D Cartoon Test → Run workflow.
Keep the default one-minute topic and vertical orientation for the first test. The workflow uploads the final video, silent English video, story, character bible, generated JavaScript modules and browser recordings as an artifact.

## Required existing environment secrets
Settings → Environments → YT_TOKEN_ID:
- GEMINI_API_KEY
- NVIDIA_API_KEY

The workflow does not add Meta, a paid model, or a new API provider. Provider free-tier limits and endpoint availability still apply.

## Validation and limitations
- Python modules are syntax-checked and prompt placeholders are preflight-checked before model calls.
- Generated .mjs files are checked with node --check.
- Chromium checks WebGL2 availability, module/runtime errors and first-frame image variance.
- If generated character or scene code fails, a built-in procedural 3D fallback is used. If the runner cannot create a WebGL2 context at all, the workflow fails with a clear error rather than silently outputting 2D.
- The workflow is not considered verified until the user runs it and shares the GitHub Actions result/artifact.

## Compact AI-to-AI communication

Scene coding, peer review and code revision prompts require concise technical English. The reviewer returns up to six actionable bullets or exactly `NO_CHANGES`; review output is capped at 1,200 tokens. Code-generation output remains sized for complete executable modules. Story narration is not compressed, so token savings do not degrade the spoken story.

## Facebook Page auto-publishing

After the final Hindi MP4 is assembled, the 3D workflow publishes it as a native Page video to the exact Page name `पूजा माटी की`.

Required GitHub Environment secret:
- `FB_TOKEN` — either a User access token that can list/manage the target Page, or a Page access token belonging to the exact target Page. The token is never printed in logs.

The publisher first checks `/me`. If the token identifies the target Page, it uses that Page token directly. Otherwise it looks up the exact Page name in `/me/accounts` and uses the returned Page access token. It refuses to publish if the exact Page is not uniquely found. Page ID is discovered automatically; no hard-coded Page ID is needed.

Meta's Page video publishing endpoint requires a Page access token with the Page's `CREATE_CONTENT` task and the `pages_manage_posts`, `pages_read_engagement`, and `pages_show_list` permissions. A successful upload is logged with the returned video ID. If `FB_TOKEN` is absent, video generation still completes and Facebook publishing is explicitly skipped; if Meta rejects a configured token or permission, the workflow reports the error after saving the generated video artifact.

The workflow does not publish to a personal profile. It publishes only to the Page named above.
