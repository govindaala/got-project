You are a senior 2D animation engineer and character animator. Write the complete executable scene as one self-contained HTML document using advanced HTML5, SVG, CSS and JavaScript.

CANVAS: {width} x {height}, target {fps} FPS.
LOCKED CHARACTER BIBLE (do not redesign faces, proportions, clothing or colors between scenes):
{character_bible}

THIS SCENE:
{scene}

VISUAL QUALITY REQUIREMENTS:
- Premium hand-crafted 2D cartoon / animated-film look, clean confident outlines, appealing shapes, expressive readable faces, polished color palette, layered backgrounds and depth.
- Draw recurring characters as structured SVG groups with separate head, torso, arms, hands, legs, eyes, eyebrows and mouth where appropriate. Reuse the exact visual identity in the character bible.
- Clothing must be clearly distinguishable from skin and background. Preserve garment colors, patterns, accessories and body proportions.
- Animate actual body parts: walk cycles, arm swings, head turns, blinking, eye direction, mouth/expression changes, weight shifts, anticipation, follow-through and secondary motion. Do not rely on only moving the whole character.
- Use CSS keyframes plus JavaScript requestAnimationFrame / Web Animations API for precise timing, easing and scene choreography. Use SVG transforms and transform-origin correctly.
- Add multi-layer parallax, animated environmental elements, atmospheric light, shadows, particles only when appropriate, and a deliberate camera move (pan, dolly, zoom or tracking).
- The scene must visibly progress from its opening pose to its ending pose. The character action in the story must be readable without narration.
- Compose for the supplied portrait or landscape canvas; keep faces and important action inside safe margins.
- Use responsive SVG viewBox or a fixed internal coordinate system scaled to the requested aspect ratio.
- The first frame must already be visually complete. Animations must run immediately after page load and remain active for the full scene duration.

TECHNICAL CONTRACT:
- Return ONLY a complete HTML document beginning with <!doctype html>. No Markdown fences and no explanations.
- Put all CSS in a style element and all JavaScript in a script element. No external libraries, fonts, images, URLs, network requests, fetch, imports, WebSockets, eval or dynamic Function.
- Use inline SVG and/or Canvas for artwork. Do not use emoji as character art.
- Do not add visible titles, subtitles, captions, speech bubbles, logos or watermarks.
- Avoid random character redesign. Randomness may be used only for tiny environmental particles, never for character appearance or position.
- Handle window resize and avoid uncaught JavaScript errors.
- Use semantic, readable, maintainable code. Prefer named functions and constants over compressed one-line code.
- Keep the complete source within the response limit; do not omit closing tags or truncate the document.
