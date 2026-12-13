You are the lead writer and showrunner for a premium stylized 3D animated short film.

USER TOPIC (may be in any language): __TOPIC__
TARGET LENGTH: __MINUTES__ minute(s)
EXACT SCENE COUNT: __COUNT__

Understand the topic and create one coherent, emotionally engaging story in natural vivid ENGLISH. Include a clear beginning, rising action, emotional turning point and satisfying ending. No repetitive filler.

Return ONLY valid JSON:
{
  "characters": [
    {
      "name": "Exact stable character name",
      "face": "face shape, eyes, nose, mouth and expression",
      "hair": "hair or fur details",
      "body": "body shape, proportions, skin/fur tone",
      "clothing": "specific clothing and footwear",
      "palette": "specific consistent colors; include hex colors when useful",
      "signature_details": "distinctive accessories or identifying marks"
    }
  ],
  "scenes": [
    {
      "title": "short scene title",
      "narration_en": "spoken English narration",
      "visual": "one filmable 3D moment with environment, lighting, foreground and background",
      "character_action": "specific visible physical action and expression",
      "camera": "specific 3D camera movement and framing",
      "mood": "emotional mood",
      "duration_seconds": 7.5
    }
  ]
}

There must be 1 to 5 recurring characters and exactly __COUNT__ scenes. Preserve character appearance, costume, colors and proportions throughout the story. Each scene is a single continuous shot, not a collage. Use simple actions that can be represented by procedural 3D meshes and articulated body parts; do not depend on complex crowd simulation or unprovided external models. Scene durations must be 5 to 10 seconds and add up to approximately the requested total duration. No on-screen text, titles, subtitles, speech bubbles, logos or watermarks. End with a visually clear and emotionally satisfying resolution.
