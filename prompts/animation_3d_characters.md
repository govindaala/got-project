ROLE: procedural 3D character engineer. Use concise technical English. Return code only.

TASK: build one reusable character-factory module from the locked bible. Same module reused in every scene; preserve identity exactly.

LOCKED CHARACTER BIBLE:
__CHARACTER_BIBLE__

REQUIRED MODULE CONTRACT:
- Return ONLY JavaScript source. No Markdown fences, no explanations.
- Export exactly: export function createCharacters(THREE, characterBible) { ... }
- Return a plain object keyed by each character's exact "name" string. Each value is a THREE.Group.
- Build models from Three.js geometries and MeshStandardMaterial only. No external models, textures, fonts, URLs, imports, network calls, loaders or image dependencies.
- Use a consistent stylized cinematic 3D cartoon look: appealing proportions, rounded forms, clean silhouette, expressive face, coherent materials and polished color palette.
- Preserve each character's face, skin/fur tone, hair, body proportions, clothing, colors and signature details from the bible.
- Construct body parts as separate meshes grouped under a root THREE.Group. Use a child THREE.Group named "rig" and store references in root.userData.rig with keys head, torso, leftArm, rightArm, leftLeg, rightLeg when applicable. These references must be actual THREE.Object3D instances so scene code can animate them.
- Put the root origin at the character's feet. Character height should be approximately 2.0 world units. Face the character toward negative Z by default.
- Use reasonable geometry/material counts; avoid excessive polygons and expensive real-time shadows.
- Add eyes, brows, nose, mouth, hair/headwear and clothing details as distinct meshes where practical. Avoid text and emoji.
- Do not use Math.random, random(), crypto randomness, seeded pseudo-random helpers, or any random source anywhere. Use fixed explicit coordinates and deterministic loops only.
- Translate every concrete bible feature into visible geometry. For example: hats need a crown AND a broad brim; beards need a visible beard mesh; aprons need a distinct front garment; belt accessories need a visible attached mesh. Do not omit details because another garment overlaps them.
- If a character is a non-human entity (tree, animal, spirit, vehicle, etc.), model that entity as its own recognizable THREE.Group rather than a humanoid substitute. Include its defining silhouette, face/features, materials, signature details and animation-ready rig references.
- Before returning, mentally audit each bible field (face, hair/headwear, body, clothing, palette, signature_details) and ensure each is represented by visible meshes.
- Support 1 to 5 characters. If a bible entry is sparse, create a coherent generic stylized character rather than failing.
- Add userData.characterName and userData.rig on each root group.
- Do not mutate the input bible.

SECURITY / RUNTIME:
- This is a browser ES module. Do not use Node APIs, process, require, eval, Function, fetch, XMLHttpRequest, WebSocket, dynamic import or external dependencies.
- Keep code readable, defensive and compatible with Three.js r180.
- Avoid top-level browser side effects. The only exported API is createCharacters.
