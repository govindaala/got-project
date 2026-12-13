# GOT Advanced 2D Cartoon Animation

The video workflow uses browser-executed 2D animation. It does not call the retired NVIDIA FLUX image endpoint and does not require per-scene image-generation quotas.

## Free-tier AI models configured

Only these two providers/models are configured in this pipeline:

- Google Gemini API: `gemini-3.5-flash-lite` (the user's AI Studio Free Tier model).
- NVIDIA NIM API: `nvidia/nemotron-3.5-bolt-e4b` (NVIDIA's Free Endpoint model; previously tested successfully by the user).

Meta AI and the paid/uncertain model `moonshotai/kimi-k3.1-pro` are not used by this workflow. No paid model is configured as a fallback.

Free Endpoint / Free Tier does not mean unlimited usage. Provider quotas, rate limits, endpoint availability and account eligibility still apply. The workflow switches between the two configured providers when one is unavailable or rate-limited.

## Pipeline

1. Read the topic and duration. The default test is one minute (8 scenes); a duration such as `3 minute` in the topic creates 24 scenes.
2. Generate the English story and a locked character bible before any scene code is written.
3. Generate each scene as a complete offline HTML document. Scene authors alternate between Gemini and NVIDIA.
4. The other configured provider reviews each scene's HTML/CSS/JavaScript. Review is optional and cannot block the video if the review request fails.
5. Open each scene in headless Chromium and record the browser animation. Validate the first frame and JavaScript errors; use a built-in SVG animation if generated code cannot run.
6. Assemble the silent English video.
7. Only after the silent video is assembled, translate narration into Hindi, generate Hindi speech and burn word-by-word karaoke subtitles into the final video.

## Animation technology

- HTML5 for the scene document.
- SVG and Canvas for drawn characters, faces, clothes, props and backgrounds.
- Advanced CSS keyframes and transforms for secondary movement and styling.
- JavaScript, requestAnimationFrame and Web Animations API for choreography, timing, expressions, camera moves and motion.

Java and JavaScript are different languages. Browsers execute JavaScript, not Java applets. A Java backend would add infrastructure without improving the animation running inside Chromium, so this browser-rendered system deliberately uses JavaScript.

## Required GitHub Environment secrets

In Settings → Environments → YT_TOKEN_ID:

- `GEMINI_API_KEY`
- `NVIDIA_API_KEY`

At least one provider key is required. For both free-tier providers and automatic fallback, configure both secrets. The Meta AI secret is no longer required by this workflow.

## Run

GitHub → Actions → **GOT Advanced 2D Cartoon Animation** → Run workflow.

Start with the default one-minute topic. Select vertical or horizontal. The workflow uploads `final_video.mp4`, `english_silent_video.mp4`, generated HTML scenes and story assets as an artifact.

## Code layout

- `pipeline.py`: small entry point.
- `animation_agents.py`: Gemini/NVIDIA clients and provider fallback.
- `animation_engine.py`: story, per-scene code generation, Chromium recording, Hindi voice and assembly.
- `prompts/animation_*.md`: separate story, scene-code, review and translation prompts.

The rebuild changes only the story-video workflow and its entry point. Other independent podcast, live-relay and publishing workflows remain untouched.


---

## Separate Three.js + WebGL 2.0 test

A separate 3D workflow has been added without replacing the existing 2D workflow.

- Workflow: **GOT Three.js WebGL2 3D Cartoon Test**
- Entry point: pipeline_3d.py
- Engine: animation_3d_engine.py
- Three.js is pinned to r180 and served locally to Chromium; no CDN is used during scene rendering.
- The first test builds procedural 3D characters and props from Three.js geometries. It does not purchase or call an external 3D asset-generation service.
- A single character factory module is reused across all scenes to improve character continuity.
- Generated JavaScript modules are checked with Node before rendering; Chromium checks WebGL2, runtime errors and the first rendered frame.
- If AI-generated scene code fails, the pipeline retries that scene with a built-in procedural 3D fallback. If WebGL2 itself is unavailable, the run fails clearly rather than silently switching to 2D.

See ANIMATION_3D_PIPELINE.md for the detailed architecture, test limits and run instructions. The first run should use the default one-minute / eight-scene topic.
