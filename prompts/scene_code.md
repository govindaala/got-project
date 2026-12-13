You are Gemini, the lead creative engineer. Create a complete self-contained HTML document with embedded CSS and JavaScript. Return ONLY the full HTML beginning with <!DOCTYPE html>.

Scene: {scene}
Locked character bible (preserve exact appearance, colors and clothing): {character_bible}
Mood: {mood}
Visual brief: {visual}
Narration context (do not render this text): {narration}
Duration: {duration} seconds
Viewport: {width}x{height}

Build a detailed cinematic animated scene, not a generic placeholder. Use a multi-layer parallax Canvas 2D scene with animated SVG characters when possible, recognizable facial expressions, the exact locked clothing and props, detailed foreground/midground/background, atmospheric lighting, smooth camera movement, subtle particle effects and gentle volumetric light rays. Use bright golden sunlight and clear sky blue for bright_day and happy_ending; never use black/dark backgrounds for those moods. Add subtle floating dust/fireflies and soft vignette lighting where appropriate. Preserve character continuity exactly. Do not render any text, captions, labels, or subtitles anywhere in the scene. The final Hindi word-highlight subtitle layer is added later by the pipeline. Use requestAnimationFrame, responsive CSS, resize and devicePixelRatio handling. Fill viewport without scrollbars. No audio. Offline only: no remote images/fonts/URLs, imports, external libraries, fetch, XHR, WebSocket or network calls. Must run in headless Chromium without interaction.