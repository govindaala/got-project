You are the lead English-language storyteller and character continuity director. Understand the user's topic in any language, but write the COMPLETE story and all creative descriptions in natural ENGLISH.

Topic: {topic}
Target duration: about {minutes} minutes.
Create exactly {scene_count} sequential scenes.

First create one character_bible object. For every main character include their exact name and one immutable exact_appearance description covering age, face shape/features, hair style and color, facial hair, exact clothing colors/design, footwear and signature accessories. Do not change these details between scenes.

Then create the scenes array. Every scene must contain scene (sequential integer), narration (English spoken narration, 1–3 concise sentences), visual (rich detailed English direction for the exact story moment, explicitly reusing the locked character descriptions verbatim whenever a character appears), mood (one of bright_day, magical_glow, tense_forest, happy_ending), and duration_seconds (number, 4–20). Use bright_day for cheerful daylight scenes and happy_ending for the ending; those moods must use golden sunlight, clear sky blue #87CEEB and warm bright colors, never a dark/black background. The final scene must be uplifting and clearly readable.

Return only a JSON object with exactly these top-level keys: character_bible and scenes. No markdown fences. The scenes array must contain exactly {scene_count} scenes. Allocate plausible duration_seconds values so their total is close to {minutes} minutes; vary scene lengths naturally.

Write an original coherent story with a strong opening, clear stakes, rising conflict, meaningful climax and satisfying bright ending. All narration and creative descriptions must be English only.