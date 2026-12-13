# GOT Advanced 2D Cartoon Animation

The video workflow has been rebuilt around browser-executed 2D animation. It does not call the retired NVIDIA FLUX image endpoint and does not require per-scene image-generation quotas.

## Pipeline

1. Read the topic and duration. The default test is one minute (8 scenes); a duration such as `3 minute` in the topic creates 24 scenes.
2. Generate the English story and a locked character bible before any scene code is written.
3. Generate each scene as a complete offline HTML document. Scene authors rotate between Gemini, NVIDIA and Meta AI when their keys are configured.
4. A second provider reviews each scene's HTML/CSS/JavaScript. The original author decides whether to apply technically valid suggestions.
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
- `META_AI` (or `META_AI_API_KEY` / `META_AI_KEY`)

At least one provider key is required. For all three agents to participate, configure all three. Meta Model API and some hosted AI endpoints may incur charges; this workflow does not guarantee that every provider is free.

## Run

GitHub → Actions → **GOT Advanced 2D Cartoon Animation** → Run workflow.

Start with the default one-minute topic. Select vertical or horizontal. The workflow uploads `final_video.mp4`, `english_silent_video.mp4`, generated HTML scenes and story assets as an artifact.

## Code layout

- `pipeline.py`: small entry point.
- `animation_agents.py`: shared long-lived clients and provider fallback.
- `animation_engine.py`: story, per-scene code generation, Chromium recording, Hindi voice and assembly.
- `prompts/animation_*.md`: separate story, scene-code, review and translation prompts.

The rebuild changes only the story-video workflow and its entry point. Other independent podcast, live-relay and publishing workflows remain untouched.
