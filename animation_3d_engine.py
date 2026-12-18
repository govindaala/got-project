from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

import animation_engine as legacy
from animation_agents import ProviderPool, parse_json
from facebook_publisher import publish_video

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
HTML_ROOT = BUILD / "html" / "threejs"
LOG = logging.getLogger("got.animation3d")
FPS = 30
RENDER_WIDTH, RENDER_HEIGHT = (720, 1280) if legacy.ORIENTATION == "vertical" else (1280, 720)
THREE_VERSION = "0.180.0"


def read_prompt(name: str) -> str:
    return (ROOT / "prompts" / name).read_text(encoding="utf-8")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def clean_module(raw: str, export_name: str) -> str:
    code = (raw or "").strip()
    code = re.sub(r"^\s*```(?:javascript|js|mjs)?\s*", "", code, flags=re.I)
    code = re.sub(r"\s*```\s*$", "", code)
    if not code.startswith("export "):
        raise ValueError("AI response is not a JavaScript ES module")
    if f"export function {export_name}(" not in code:
        raise ValueError(f"Module must export function {export_name}()")
    forbidden = (
        r"https?://", r"\bfetch\s*\(", r"XMLHttpRequest", r"\bWebSocket\s*\(",
        r"\beval\s*\(", r"new\s+Function\s*\(", r"\bimport\s*\(",
        r"\brequire\s*\(", r"\bprocess\.", r"\bwindow\.", r"\bdocument\.",
        r"\blocalStorage\b", r"\bMath\.random\s*\(",
    )
    for pattern in forbidden:
        match = re.search(pattern, code, re.I)
        if match:
            raise ValueError(
                f"Generated module uses forbidden construct {match.group(0)!r} "
                f"(security rule: {pattern})"
            )
    import_match = re.search(r"^\s*import\s.*$", code, re.M)
    if import_match:
        raise ValueError(
            f"Generated module contains a forbidden import statement: {import_match.group(0).strip()[:240]}"
        )
    reexport_match = re.search(r"^\s*export\s+.*\sfrom\s+.*$", code, re.M)
    if reexport_match:
        raise ValueError(
            f"Generated module contains a forbidden re-export: {reexport_match.group(0).strip()[:240]}"
        )
    return code


def node_check(source: str, filename: str) -> None:
    path = BUILD / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    result = subprocess.run(
        ["node", "--check", str(path)],
        check=False, capture_output=True, text=True, timeout=30,
    )
    if result.returncode:
        raise ValueError(f"JavaScript syntax check failed for {filename}: {result.stderr[-3000:]}")


def make_story(agents: ProviderPool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    minutes = legacy.duration_minutes()
    count = minutes * 8
    prompt = read_prompt("animation_3d_story.md")
    prompt = (prompt.replace("__TOPIC__", legacy.TOPIC)
                    .replace("__MINUTES__", str(minutes))
                    .replace("__COUNT__", str(count)))
    raw, author = agents.ask_zai("3D story and character bible", prompt, max_tokens=12000)

    # A successful HTTP response is not necessarily valid JSON. Keep the story
    # stage alive and ask Z.AI to repair its own complete response instead of
    # terminating the entire video run on a formatting mistake.
    json_repair_attempt = 0
    while True:
        try:
            data = parse_json(raw)
            if not isinstance(data, dict):
                raise ValueError("Story response root must be a JSON object")
            break
        except (ValueError, json.JSONDecodeError) as exc:
            json_repair_attempt += 1
            LOG.warning(
                "Z.AI story response was not valid JSON (repair attempt %s); requesting a complete JSON-only correction: %s",
                json_repair_attempt, exc,
            )
            repair_prompt = (
                "You previously generated the story and recurring character bible, but your response "
                "was not valid JSON. Return the COMPLETE corrected JSON object only—no Markdown fences, "
                "no explanation, and no text before or after it. Preserve the original story, all "
                "characters, and all scenes. Ensure every property is separated by commas, all strings "
                "use valid JSON double quotes, and there are no trailing commas. Required root keys: "
                '"characters" (array) and "scenes" (array).\n\n'
                "Parser error: " + str(exc) + "\n\n"
                "Your previous response to correct:\n" + raw
            )
            raw, author = agents.ask_zai(
                f"3D story JSON correction attempt {json_repair_attempt}",
                repair_prompt, temperature=0.1, max_tokens=12000,
            )

    characters_raw = data.get("characters", [])
    scenes_raw = data.get("scenes", [])
    if not isinstance(characters_raw, list) or not 1 <= len(characters_raw) <= 5:
        raise ValueError("Story must contain between one and five recurring characters")
    if not isinstance(scenes_raw, list) or len(scenes_raw) != count:
        raise ValueError(f"Expected exactly {count} scenes; received {len(scenes_raw) if isinstance(scenes_raw, list) else 'invalid'}")

    characters = []
    for item in characters_raw:
        if not isinstance(item, dict):
            raise ValueError("Invalid character bible entry")
        name = str(item.get("name", "")).strip()
        if not name:
            raise ValueError("Every character must have a stable non-empty name")
        characters.append({
            "name": name,
            "face": str(item.get("face", "")).strip(),
            "hair": str(item.get("hair", "")).strip(),
            "body": str(item.get("body", "")).strip(),
            "clothing": str(item.get("clothing", "")).strip(),
            "palette": str(item.get("palette", "")).strip(),
            "signature_details": str(item.get("signature_details", "")).strip(),
        })

    scenes = []
    for index, row in enumerate(scenes_raw, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Invalid scene entry {index}")
        narration = str(row.get("narration_en", "")).strip()
        visual = str(row.get("visual", "")).strip()
        action = str(row.get("character_action", "")).strip()
        if not narration or not visual or not action:
            raise ValueError(f"Scene {index} is missing narration, visual or character action")
        scenes.append({
            "scene": index,
            "title": str(row.get("title", f"Scene {index}")).strip(),
            "narration_en": narration,
            "visual": visual,
            "character_action": action,
            "camera": str(row.get("camera", "gentle cinematic push-in")).strip(),
            "mood": str(row.get("mood", "warm")).strip(),
            "duration_seconds": max(5.0, min(10.0, float(row.get("duration_seconds", 7.5)))),
        })

    # Normalize scene durations so the silent visual track matches the requested runtime.
    target_seconds = float(minutes * 60)
    for _ in range(12):
        delta = target_seconds - sum(item["duration_seconds"] for item in scenes)
        if abs(delta) < 0.01:
            break
        if delta > 0:
            adjustable = [item for item in scenes if item["duration_seconds"] < 10.0]
        else:
            adjustable = [item for item in scenes if item["duration_seconds"] > 5.0]
        if not adjustable:
            raise ValueError("Scene durations cannot be normalized to the requested runtime")
        adjustment = delta / len(adjustable)
        for item in adjustable:
            item["duration_seconds"] = round(
                max(5.0, min(10.0, item["duration_seconds"] + adjustment)), 3
            )
    if abs(sum(item["duration_seconds"] for item in scenes) - target_seconds) > 0.05:
        raise ValueError("Could not normalize 3D scene durations to the requested video length")

    write_json(BUILD / "character_bible.json", {"characters": characters, "created_by": author})
    write_json(BUILD / "story_english.json", {
        "topic": legacy.TOPIC, "minutes": minutes, "characters": characters, "scenes": scenes,
    })
    LOG.info("3D story locked: %s scenes, %s recurring characters", len(scenes), len(characters))
    return scenes, characters


def fallback_characters_module() -> str:
    return r"""export function createCharacters(THREE, bible) {
  const result = Object.create(null);
  const makeMat = (color, roughness = 0.82) => new THREE.MeshStandardMaterial({ color, roughness });
  const addMesh = (parent, geometry, material, x, y, z) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  };
  for (const spec of bible) {
    const root = new THREE.Group();
    root.name = spec.name;
    root.userData.characterName = spec.name;
    const rig = new THREE.Group();
    rig.name = "rig";
    root.add(rig);
    const palette = String(spec.palette || "");
    const hex = palette.match(/#[0-9a-f]{6}/i);
    const shirt = makeMat(hex ? hex[0] : "#c77a32");
    const skin = makeMat("#a96f4e");
    const trousers = makeMat("#46536d");
    const dark = makeMat("#30241e");
    const eyes = makeMat("#171513", 0.35);
    const torso = addMesh(rig, new THREE.CapsuleGeometry(0.31, 0.48, 4, 10), shirt, 0, 1.03, 0);
    torso.scale.set(1.12, 1, 0.72);
    const head = addMesh(rig, new THREE.SphereGeometry(0.31, 18, 14), skin, 0, 1.72, -0.015);
    const hair = addMesh(rig, new THREE.SphereGeometry(0.315, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.48), dark, 0, 1.84, 0.015);
    hair.scale.set(1.02, 0.9, 1.02);
    addMesh(rig, new THREE.SphereGeometry(0.045, 8, 8), eyes, -0.105, 1.75, -0.275);
    addMesh(rig, new THREE.SphereGeometry(0.045, 8, 8), eyes, 0.105, 1.75, -0.275);
    addMesh(rig, new THREE.SphereGeometry(0.045, 8, 8), skin, 0, 1.66, -0.30);
    const leftArm = addMesh(rig, new THREE.CapsuleGeometry(0.085, 0.43, 3, 8), skin, -0.40, 1.10, 0);
    leftArm.rotation.z = -0.18;
    const rightArm = addMesh(rig, new THREE.CapsuleGeometry(0.085, 0.43, 3, 8), skin, 0.40, 1.10, 0);
    rightArm.rotation.z = 0.18;
    const leftLeg = addMesh(rig, new THREE.CapsuleGeometry(0.105, 0.42, 3, 8), trousers, -0.16, 0.40, 0);
    const rightLeg = addMesh(rig, new THREE.CapsuleGeometry(0.105, 0.42, 3, 8), trousers, 0.16, 0.40, 0);
    addMesh(rig, new THREE.BoxGeometry(0.23, 0.10, 0.38), dark, -0.16, 0.08, -0.04);
    addMesh(rig, new THREE.BoxGeometry(0.23, 0.10, 0.38), dark, 0.16, 0.08, -0.04);
    root.userData.rig = { head, torso, leftArm, rightArm, leftLeg, rightLeg };
    result[spec.name] = root;
  }
  return result;
}"""


def fallback_scene_module() -> str:
    return r"""export function createScene(ctx) {
  const T = ctx.THREE;
  const { scene, camera, characters } = ctx;
  scene.background = new T.Color("#9bc9e8");
  scene.fog = new T.Fog("#9bc9e8", 13, 38);
  scene.add(new T.HemisphereLight("#eaf5ff", "#71804b", 2.0));
  const sun = new T.DirectionalLight("#fff0cf", 2.3);
  sun.position.set(-4, 9, 6);
  scene.add(sun);
  const ground = new T.Mesh(new T.PlaneGeometry(50, 50), new T.MeshStandardMaterial({color:"#6c9850", roughness:1}));
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -0.03;
  scene.add(ground);
  const trunk = new T.Mesh(new T.CylinderGeometry(0.20, 0.32, 2.0, 10), new T.MeshStandardMaterial({color:"#765039"}));
  trunk.position.set(1.7, 1, -2);
  scene.add(trunk);
  const crown = new T.Mesh(new T.SphereGeometry(1.0, 16, 12), new T.MeshStandardMaterial({color:"#4e8a4b", roughness:0.9}));
  crown.position.set(1.7, 2.45, -2);
  crown.scale.set(1.25, 1.1, 1.0);
  scene.add(crown);
  const character = Object.values(characters)[0];
  if (character) {
    character.position.set(-0.8, 0, 0);
    character.scale.setScalar(1.1);
    scene.add(character);
  }
  camera.position.set(0, 3.2, 8.5);
  camera.lookAt(0.2, 1.25, -0.3);
  const rig = character?.userData?.rig || {};
  return {
    update(time) {
      if (character) character.position.y = Math.abs(Math.sin(time * 2.2)) * 0.035;
      if (rig.leftArm) rig.leftArm.rotation.z = -0.18 + Math.sin(time * 2.4) * 0.32;
      if (rig.rightArm) rig.rightArm.rotation.z = 0.18 - Math.sin(time * 2.4) * 0.32;
      crown.rotation.y = Math.sin(time * 0.25) * 0.08;
    },
    dispose() {}
  };
}"""


class SceneModuleValidationError(RuntimeError):
    """Z.AI returned code, but the generated JavaScript failed local validation."""


def _telegraphic_review(review: dict[str, Any], limit: int = 8) -> dict[str, Any]:
    """Reduce inter-agent feedback to short, imperative directives."""
    def items(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        result = []
        for item in value[:limit]:
            if isinstance(item, dict):
                text = " | ".join(f"{key}:{str(val).strip()}" for key, val in item.items() if val not in (None, "", [], {}))
            else:
                text = str(item).strip()
            if text:
                result.append(text[:320])
        return result
    return {
        "decision": str(review.get("decision", "UNKNOWN"))[:24],
        "critical_issues": items(review.get("critical_issues")),
        "fixes": items(review.get("fixes")),
        "suggestions": items(review.get("suggestions")),
        "reason": str(review.get("reason", ""))[:360],
    }

def make_character_module(agents: ProviderPool, bible: list[dict[str, Any]]) -> str:
    bible_json = json.dumps(bible, ensure_ascii=False, indent=2)
    prompt = read_prompt("animation_3d_characters.md").replace("__CHARACTER_BIBLE__", bible_json)
    # Keep asking Z.AI to repair invalid factory source; never silently replace
    # the locked character designs with a generic fallback model.
    feedback = ""
    attempt = 0
    while True:
        attempt += 1
        request = prompt
        if feedback:
            request += "\n\nFACTORY VALIDATION FAILED. Return a complete corrected module. "
            request += "Do not use Math.random(), random(), crypto randomness, or any nondeterministic source. "
            request += "Use deterministic geometry and preserve every bible detail. Exact error: " + feedback
        raw, author = agents.ask_zai(
            f"Shared 3D character factory validation attempt {attempt}", request,
            temperature=0.15, max_tokens=14000,
        )
        try:
            code = clean_module(raw, "createCharacters")
            node_check(code, f"preflight/characters_ai_attempt_{attempt}.mjs")
            LOG.info("Shared character factory generated by %s and passed validation on attempt %s", author, attempt)
            return code
        except Exception as exc:
            feedback = str(exc)
            LOG.warning("Z.AI character factory failed validation on attempt %s; requesting correction: %s", attempt, exc)
            write_json(BUILD / f"character_factory_validation_failure_{attempt}.json", {
                "attempt": attempt, "error": feedback, "source": raw,
            })


def generate_scene_module(
    agents: ProviderPool, scene_data: dict[str, Any], bible: list[dict[str, Any]],
    scene_dir: Path, feedback: str = "", attempt: int = 1,
) -> str:
    bible_json = json.dumps(bible, ensure_ascii=False, indent=2)
    scene_json = json.dumps(scene_data, ensure_ascii=False, indent=2)
    prompt = read_prompt("animation_3d_scene.md")
    prompt = (prompt.replace("__WIDTH__", str(RENDER_WIDTH))
                   .replace("__HEIGHT__", str(RENDER_HEIGHT))
                   .replace("__FPS__", str(FPS))
                   .replace("__CHARACTER_BIBLE__", bible_json)
                   .replace("__SCENE_JSON__", scene_json))
    if feedback.strip():
        prompt += (
            "\n\nMANDATORY REVISION DIRECTIVES: implement every P1 and applicable P2 DO instruction. "
            "Do not merely acknowledge or explain. If impossible, state blocker and use closest safe alternative. "
            "Return complete corrected module only. Preserve story, identity, Three.js r180, offline and runtime rules.\n"
            + feedback.strip()
        )
    # A Z.AI transport/API failure is deliberately allowed to propagate. It must
    # never trigger a fallback render or waste Gemini review calls.
    raw, author = agents.ask_zai(
        f"3D scene {scene_data['scene']} JavaScript module", prompt,
        temperature=0.25, max_tokens=14000,
    )
    (scene_dir / f"scene_generated_attempt_{attempt}.txt").write_text(raw, encoding="utf-8")
    try:
        code = clean_module(raw, "createScene")
        node_check(code, f"preflight/scene_{scene_data['scene']:03d}.mjs")
    except Exception as exc:
        raise SceneModuleValidationError(str(exc)) from exc

    LOG.info("3D scene %s module generated by %s and passed static validation", scene_data["scene"], author)
    return code


def make_runtime_html(scene_data: dict[str, Any], bible: list[dict[str, Any]]) -> str:
    scene_json = json.dumps(scene_data, ensure_ascii=False).replace("</", "<\\/")
    bible_json = json.dumps(bible, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>GOT Three.js Scene {scene_data['scene']}</title>
<style>
html,body{{margin:0;width:100%;height:100%;overflow:hidden;background:#101820}}
canvas{{display:block;width:100%;height:100%}}
</style>
</head>
<body>
<canvas id="stage"></canvas>
<!-- This classic watchdog runs before module imports, so import failures are observable. -->
<script>
(() => {{
  const report = (kind, detail) => {{
    const message = kind + ": " + String(detail || "unknown error");
    window.__BOOT_ERROR__ = window.__BOOT_ERROR__ || message;
    console.error("[GOT 3D boot]", message);
  }};
  window.addEventListener("error", (event) => {{
    report("window error", event.message || (event.target && event.target.src) || "script/resource load failed");
  }}, true);
  window.addEventListener("unhandledrejection", (event) => {{
    const reason = event.reason && (event.reason.stack || event.reason.message) || event.reason;
    report("unhandled rejection", reason);
  }});
  window.__BOOT_WATCHDOG__ = setTimeout(() => {{
    if (window.__SCENE_READY__ !== true && !window.__SCENE_ERROR__ && !window.__BOOT_ERROR__) {{
      window.__BOOT_TIMEOUT__ = "Scene module did not initialize within 60 seconds";
    }}
  }}, 60000);
}})();
</script>
<script type="module">
import * as THREE from "../vendor/three.module.mjs";
import {{ createScene }} from "./scene.mjs";
import {{ createCharacters }} from "./characters.mjs";

const sceneData = {scene_json};
const characterBible = {bible_json};
const width = {RENDER_WIDTH};
const height = {RENDER_HEIGHT};
const duration = {float(scene_data['duration_seconds'])};
const canvas = document.getElementById("stage");

try {{
  const webgl2 = canvas.getContext("webgl2", {{antialias:true, alpha:false, powerPreference:"low-power"}});
  if (!webgl2) throw new Error("WebGL 2.0 context is unavailable in this Chromium runner");
  const renderer = new THREE.WebGLRenderer({{canvas, context:webgl2, antialias:true, powerPreference:"low-power"}});
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, width / height, 0.1, 150);
  camera.position.set(0, 3.2, 8.5);
  camera.lookAt(0, 1.1, 0);
  const characters = createCharacters(THREE, characterBible);
  for (const characterSpec of characterBible) {{
    const character = characters && characters[characterSpec.name];
    if (!character || !character.isObject3D) {{
      throw new Error("Character factory did not return a THREE.Object3D for: " + characterSpec.name);
    }}
  }}
  const controller = createScene({{THREE, scene, camera, renderer, sceneData,
    characterBible, characters, width, height, duration}}) || {{}};
  if (typeof controller.update !== "function") throw new Error("createScene(ctx) must return an object with update(time, delta)");
  window.__WEBGL2__ = renderer.capabilities.isWebGL2;
  if (!window.__WEBGL2__) throw new Error("Three.js renderer did not initialize WebGL2");
  window.__SCENE_READY__ = true;
  clearTimeout(window.__BOOT_WATCHDOG__);
  let start = 0;
  let previous = 0;
  function frame(now) {{
    if (!start) start = now;
    const time = (now - start) / 1000;
    const delta = previous ? Math.min(0.05, (now - previous) / 1000) : 0;
    previous = now;
    controller.update(time, delta);
    renderer.render(scene, camera);
    if (time < duration + 0.25) requestAnimationFrame(frame);
    else window.__SCENE_DONE__ = true;
  }}
  requestAnimationFrame(frame);
}} catch (error) {{
  window.__SCENE_ERROR__ = String(error && error.stack || error);
  clearTimeout(window.__BOOT_WATCHDOG__);
  console.error("[GOT 3D scene]", window.__SCENE_ERROR__);
}}
</script>
</body>
</html>
"""


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return


def start_static_server() -> tuple[ThreadingHTTPServer, str]:
    handler = partial(QuietHandler, directory=str(HTML_ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


async def record_browser(
    url: str, scene_dir: Path, output_webm: Path, seconds: float,
    scene_data: dict[str, Any], bible: list[dict[str, Any]],
) -> float:
    output_webm.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for attempt in range(1):
            # A generated scene that fails in Chromium must be sent back to Z.AI.
            # Never substitute a generic fallback and then ask reviewers to judge it.
            browser = await playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox", "--disable-dev-shm-usage",
                    "--use-gl=angle", "--use-angle=swiftshader",
                    "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader",
                ],
            )
            context = await browser.new_context(
                viewport={"width": RENDER_WIDTH, "height": RENDER_HEIGHT},
                device_scale_factor=1,
                record_video_dir=str(output_webm.parent),
                record_video_size={"width": RENDER_WIDTH, "height": RENDER_HEIGHT},
            )
            recording_started = time.monotonic()
            page = await context.new_page()
            page_errors: list[str] = []
            console_errors: list[str] = []
            failed_requests: list[str] = []
            bad_responses: list[str] = []
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("requestfailed", lambda request: failed_requests.append(
                f"{request.method} {request.url}: {request.failure}"
            ))
            page.on("response", lambda response: bad_responses.append(
                f"{response.status} {response.url}"
            ) if response.status >= 400 and not response.url.endswith("/favicon.ico") else None)
            try:
                # Do not wait for the module load event: a broken import can prevent it.
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_function(
                    "() => window.__SCENE_READY__ === true || Boolean(window.__SCENE_ERROR__) "
                    "|| Boolean(window.__BOOT_ERROR__) || Boolean(window.__BOOT_TIMEOUT__)",
                    timeout=65000,
                )
                scene_start_offset = __import__("time").monotonic() - recording_started
                boot_state = await page.evaluate("""() => ({
                    sceneError: window.__SCENE_ERROR__ || "",
                    bootError: window.__BOOT_ERROR__ || "",
                    bootTimeout: window.__BOOT_TIMEOUT__ || "",
                    webgl2: window.__WEBGL2__ === true,
                    ready: window.__SCENE_READY__ === true
                })""")
                if (boot_state["sceneError"] or boot_state["bootError"]
                        or boot_state["bootTimeout"] or page_errors or failed_requests or bad_responses):
                    raise RuntimeError(
                        "Browser initialization diagnostics: "
                        + json.dumps({
                            **boot_state,
                            "pageErrors": page_errors[-10:],
                            "consoleErrors": console_errors[-10:],
                            "failedRequests": failed_requests[-10:],
                            "badResponses": bad_responses[-10:],
                        }, ensure_ascii=False)
                    )
                webgl2_ok = boot_state["webgl2"]
                if not webgl2_ok:
                    raise RuntimeError(
                        "Three.js did not report a working WebGL 2.0 renderer; "
                        + json.dumps({
                            "pageErrors": page_errors[-10:],
                            "consoleErrors": console_errors[-10:],
                            "failedRequests": failed_requests[-10:],
                            "badResponses": bad_responses[-10:],
                        }, ensure_ascii=False)
                    )
                await page.wait_for_timeout(700)
                if page_errors:
                    raise RuntimeError(f"JavaScript animation frame error: {page_errors}")
                late_scene_error = await page.evaluate("window.__SCENE_ERROR__ || ''")
                if late_scene_error:
                    raise RuntimeError(f"Scene runtime error after first frame: {late_scene_error}")
                validation = scene_dir / f"validation_attempt_{attempt}.png"
                await page.screenshot(path=str(validation))
                pixels = np.asarray(Image.open(validation).convert("RGB"))
                if float(pixels.std()) < 4.0:
                    raise RuntimeError("Rendered first frame appears blank or nearly uniform")

                # Capture actual early, middle and late frames for independent Gemini visual QA.
                review_frames = [
                    scene_dir / "review_frame_01.jpg",
                    scene_dir / "review_frame_02.jpg",
                    scene_dir / "review_frame_03.jpg",
                ]
                await page.screenshot(path=str(review_frames[0]), type="jpeg", quality=82)
                middle_wait = max(100, int(seconds * 500) - 700)
                await page.wait_for_timeout(middle_wait)
                await page.screenshot(path=str(review_frames[1]), type="jpeg", quality=82)
                late_wait = max(100, int(seconds * 400) - 500)
                await page.wait_for_timeout(late_wait)
                await page.screenshot(path=str(review_frames[2]), type="jpeg", quality=82)
                remaining_wait = max(0, int(seconds * 1000) - 700 - middle_wait - late_wait)
                if remaining_wait:
                    await page.wait_for_timeout(remaining_wait)
                if page_errors:
                    raise RuntimeError(f"JavaScript animation failed during playback: {page_errors}")
                final_scene_error = await page.evaluate("window.__SCENE_ERROR__ || ''")
                if final_scene_error:
                    raise RuntimeError(f"Scene runtime error during playback: {final_scene_error}")
                video = page.video
                await context.close()
                await browser.close()
                if video is None:
                    raise RuntimeError("Playwright did not create a browser video")
                recorded = Path(await video.path())
                if output_webm.exists():
                    output_webm.unlink()
                shutil.move(str(recorded), str(output_webm))
                LOG.info("Scene %s WebGL2 browser recording ready (trim offset %.2fs)", scene_data["scene"], scene_start_offset)
                return scene_start_offset
            except Exception as exc:
                LOG.warning(
                    "Scene %s render attempt %s failed: %s | pageErrors=%s | consoleErrors=%s | "
                    "failedRequests=%s | badResponses=%s",
                    scene_data["scene"], attempt + 1, exc,
                    page_errors[-10:], console_errors[-10:], failed_requests[-10:], bad_responses[-10:],
                )
                await context.close()
                await browser.close()
                raise RuntimeError(
                    f"Generated scene {scene_data['scene']} failed real WebGL2 rendering; regenerate it with this diagnostic: {exc}"
                ) from exc


def render_scene(
    agents: ProviderPool, scene_data: dict[str, Any], bible: list[dict[str, Any]],
    characters_module: str, base_url: str,
) -> Path:
    index = scene_data["scene"]
    scene_dir = HTML_ROOT / f"scene_{index:03d}"
    scene_dir.mkdir(parents=True, exist_ok=True)
    node_check(characters_module, f"preflight/characters_scene_{index:03d}.mjs")

    feedback = ""
    attempt = 0
    relative = f"/scene_{index:03d}/index.html"
    webm = legacy.RAW_DIR / f"scene_{index:03d}.webm"
    import asyncio

    # No fixed review-attempt cap. The GitHub Actions runner itself has a
    # platform maximum runtime; each generation/review cycle continues until
    # NVIDIA's final reviewer approves the scene or a non-retryable error occurs.
    while True:
        attempt += 1
        LOG.info("Scene %s quality cycle: generation attempt %s (unlimited)", index, attempt)
        try:
            scene_module = generate_scene_module(
                agents, scene_data, bible, scene_dir,
                feedback=feedback, attempt=attempt,
            )
        except SceneModuleValidationError as exc:
            LOG.error("Z.AI generated invalid JavaScript for scene %s (attempt %s): %s",
                      index, attempt, exc)
            feedback = (
                feedback.strip() + "\n\n" if feedback.strip() else ""
            ) + (
                "LOCAL JAVASCRIPT VALIDATION FAILED. Fix this exact error and return a complete "
                "valid createScene(ctx) module: " + str(exc)
                + ". Do not use imports, browser globals or external resources."
            )
            write_json(scene_dir / f"module_validation_failure_{attempt}.json", {
                "attempt": attempt, "error": str(exc), "source": "zai_generated_code",
            })
            continue

        (scene_dir / "scene.mjs").write_text(scene_module, encoding="utf-8")
        (scene_dir / "characters.mjs").write_text(characters_module, encoding="utf-8")
        (scene_dir / "index.html").write_text(make_runtime_html(scene_data, bible), encoding="utf-8")

        try:
            start_offset = asyncio.run(record_browser(
                base_url + relative, scene_dir, webm,
                scene_data["duration_seconds"], scene_data, bible,
            ))
        except Exception as exc:
            diagnostic = str(exc)
            write_json(scene_dir / f"render_validation_failure_{attempt}.json", {
                "attempt": attempt, "error": diagnostic,
                "instruction": "Fix the browser/WebGL2 runtime error in the complete generated scene module.",
            })
            feedback = (
                "REAL CHROMIUM WEBGL2 RENDER FAILED. Do not use a fallback scene. "
                "Fix the exact runtime error and return a complete corrected createScene(ctx) module. "
                "Preserve the scene brief, character identity and action. Error: " + diagnostic
            )
            LOG.warning("Scene %s failed actual WebGL2 rendering on cycle %s; sending diagnostics to Z.AI: %s",
                        index, attempt, diagnostic)
            continue
        rendered_scene_module = (scene_dir / "scene.mjs").read_text(encoding="utf-8")
        used_fallback_scene = False
        frame_paths = [scene_dir / f"review_frame_{n:02d}.jpg" for n in (1, 2, 3)]
        if not all(path.is_file() and path.stat().st_size > 1000 for path in frame_paths):
            raise RuntimeError(f"Scene {index} did not produce all three visual-review frames")

        review_prompt = read_prompt("animation_3d_review.md")
        review_prompt = (
            review_prompt.replace("__CHARACTER_BIBLE__", json.dumps(bible, ensure_ascii=False, indent=2))
                         .replace("__SCENE_JSON__", json.dumps(scene_data, ensure_ascii=False, indent=2))
                         .replace("__MODULE_SOURCE__", rendered_scene_module)
        )
        review_prompt += "\n\nSHARED CHARACTER FACTORY SOURCE (also part of the scene implementation):\n" + characters_module
        if feedback.strip():
            review_prompt += "\n\nPRIOR CYCLE FEEDBACK (compare; do not repeat unresolved vague advice):\n" + feedback.strip()[:5000]
        review_prompt += (
            f"\n\nCYCLE:{attempt}. Actual early/mid/late frames attached. Inspect frames + source. "
            "Output compact JSON only. Each defect: P1|TARGET|DO: exact imperative edit|WHY: short|CHECK: pass condition. "
            "P2 for polish. No vague advice, essays, duplicates or restating brief. On repeat rejection, identify failed prior fix and prescribe a different correction. "
            "Coder MUST implement all P1 and applicable P2. "
            f"FALLBACK:{used_fallback_scene}. "
        )

        # Groq GPT-OSS is text-only: it reviews source/requirements, never rendered frames.
        groq_advice: dict[str, Any]
        try:
            raw_groq = agents.review_scene_groq(review_prompt)
            parsed_groq = parse_json(raw_groq)
            groq_advice = parsed_groq if isinstance(parsed_groq, dict) else {
                "decision": "ADVISORY_UNAVAILABLE",
                "suggestions": ["Groq returned a non-object response."],
            }
        except Exception as exc:
            LOG.warning("Groq text advisory unavailable on scene %s cycle %s: %s",
                        index, attempt, exc)
            groq_advice = {
                "decision": "ADVISORY_UNAVAILABLE",
                "suggestions": [f"Groq advisory review error: {exc}"],
            }
        groq_advice["cycle"] = attempt
        write_json(scene_dir / f"groq_advisory_attempt_{attempt}.json", groq_advice)
        LOG.info("Groq GPT-OSS text advisory scene %s cycle %s: decision=%s (non-binding)",
                 index, attempt, groq_advice.get("decision", "UNKNOWN"))

        # Gemini is advisory only. A rejection never blocks the scene by itself.
        gemini_advice: dict[str, Any]
        try:
            raw_advice = agents.review_scene(review_prompt, frame_paths)
            parsed_advice = parse_json(raw_advice)
            gemini_advice = parsed_advice if isinstance(parsed_advice, dict) else {
                "decision": "ADVISORY_UNAVAILABLE",
                "suggestions": ["Gemini returned a non-object response."],
            }
        except Exception as exc:
            LOG.warning("Gemini advisory review unavailable on scene %s cycle %s: %s",
                        index, attempt, exc)
            gemini_advice = {
                "decision": "ADVISORY_UNAVAILABLE",
                "suggestions": [f"Gemini advisory review error: {exc}"],
            }
        gemini_advice["cycle"] = attempt
        write_json(scene_dir / f"gemini_advisory_attempt_{attempt}.json", gemini_advice)
        LOG.info("Gemini advisory scene %s cycle %s: decision=%s (non-binding)",
                 index, attempt, gemini_advice.get("decision", "UNKNOWN"))

        nvidia_prompt = (
            review_prompt
            + "\n\nGEMINI ADVISORY (NON-BINDING; YOU MUST INDEPENDENTLY VERIFY):\n"
            + json.dumps(_telegraphic_review(gemini_advice), ensure_ascii=False, separators=(",", ":"))
            + "\n\nGROQ GPT-OSS TEXT ADVISORY (NON-BINDING; TEXT-ONLY, NO IMAGE INSPECTION):\n"
            + json.dumps(_telegraphic_review(groq_advice), ensure_ascii=False, separators=(",", ":"))
            + "\n\nYOU ARE THE FINAL AUTHORITY. Independently inspect the complete JavaScript "
              "source and all three actual rendered frames. Gemini may be wrong; do not reject "
              "only because Gemini said REVISE, and do not approve only because Gemini said APPROVE. "
              "Approve only if the scene meets the story requirements, the code is safe/valid, "
              "all critical visual details are correct, and no critical issue remains. "
              "Return compact JSON only: decision, score, visual_score, continuity_score, critical_issues[], fixes[], suggestions[], reason. "
              "Every fix MUST be imperative: P1|TARGET|DO: exact change|WHY: short|CHECK: pass condition. P2 for polish. "
              "No vague advice, essays or duplicates. On repeat cycle, identify failed prior fix and prescribe a different correction. "
              "Coder MUST implement all P1 and applicable P2. APPROVE only if all scores >=8, no critical issue and no fallback."
        )
        raw_final = agents.final_review_scene(nvidia_prompt, frame_paths)
        try:
            parsed_final = parse_json(raw_final)
            final_review = parsed_final if isinstance(parsed_final, dict) else {}
        except Exception as exc:
            final_review = {
                "decision": "REVISE", "score": 0, "visual_score": 0,
                "continuity_score": 0, "critical_issues": [f"NVIDIA response was not valid JSON: {exc}"],
                "fixes": [], "suggestions": [], "reason": "Invalid NVIDIA review response",
            }

        decision = str(final_review.get("decision", "")).strip().upper()
        try:
            score = float(final_review.get("score", 0))
            visual_score = float(final_review.get("visual_score", 0))
            continuity_score = float(final_review.get("continuity_score", 0))
        except (TypeError, ValueError):
            score = visual_score = continuity_score = 0.0
        approved = (
            decision == "APPROVE" and score >= 8.0
            and visual_score >= 8.0 and continuity_score >= 8.0
            and not final_review.get("critical_issues")
            and not used_fallback_scene
        )
        final_review["attempt"] = attempt
        final_review["used_fallback_scene"] = used_fallback_scene
        final_review["approved"] = approved
        write_json(scene_dir / f"nvidia_final_review_attempt_{attempt}.json", final_review)
        LOG.info(
            "NVIDIA FINAL REVIEW scene %s cycle %s: decision=%s score=%.1f visual=%.1f continuity=%.1f",
            index, attempt, decision, score, visual_score, continuity_score,
        )

        if approved:
            mp4 = legacy.CLIP_DIR / f"silent_{index:03d}.mp4"
            legacy.command([
                "ffmpeg", "-y", "-i", str(webm), "-ss", f"{start_offset:.3f}",
                "-t", f"{scene_data['duration_seconds']:.3f}", "-an", "-vf",
                f"scale={legacy.WIDTH}:{legacy.HEIGHT}:force_original_aspect_ratio=decrease,"
                f"pad={legacy.WIDTH}:{legacy.HEIGHT}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-movflags", "+faststart", str(mp4),
            ], 900)
            LOG.info("Scene %s APPROVED by NVIDIA final reviewer and converted to silent MP4", index)
            return mp4

        last_review = final_review
        nvidia_directives = _telegraphic_review(final_review)
        gemini_directives = _telegraphic_review(gemini_advice)
        groq_directives = _telegraphic_review(groq_advice)
        feedback = (
            f"REVISION:{attempt}|NVIDIA_FINAL:" + json.dumps(nvidia_directives, ensure_ascii=False, separators=(",", ":"))
            + "|GEMINI_ADVICE:" + json.dumps(gemini_directives, ensure_ascii=False, separators=(",", ":"))
            + "|GROQ_TEXT_ONLY:" + json.dumps(groq_directives, ensure_ascii=False, separators=(",", ":"))
            + f"|FALLBACK:{used_fallback_scene}. IMPLEMENT every P1 and applicable P2. NVIDIA is final authority; verify advice against brief/frames. Resolve conflicts for NVIDIA + brief + runtime/security. Return complete corrected module only."
        )
        LOG.warning("NVIDIA requested scene %s revision on cycle %s; regenerating with Z.AI",
                    index, attempt)


def preflight() -> None:
    required = [
        "animation_3d_story.md", "animation_3d_characters.md",
        "animation_3d_scene.md", "animation_3d_review.md",
    ]
    for name in required:
        if not (ROOT / "prompts" / name).is_file():
            raise FileNotFoundError(f"Missing prompt: {name}")
    story = read_prompt("animation_3d_story.md")
    for token in ("__TOPIC__", "__MINUTES__", "__COUNT__"):
        if token not in story:
            raise ValueError(f"3D story prompt is missing {token}")
    for name, tokens in (
        ("animation_3d_characters.md", ["__CHARACTER_BIBLE__"]),
        ("animation_3d_scene.md", ["__WIDTH__", "__HEIGHT__", "__FPS__", "__CHARACTER_BIBLE__", "__SCENE_JSON__"]),
        ("animation_3d_review.md", ["__CHARACTER_BIBLE__", "__SCENE_JSON__", "__MODULE_SOURCE__"]),
    ):
        prompt = read_prompt(name)
        if any(token not in prompt for token in tokens):
            raise ValueError(f"Prompt placeholders are incomplete: {name}")
    node_check(fallback_characters_module(), "preflight/fallback_characters.mjs")
    node_check(fallback_scene_module(), "preflight/fallback_scene.mjs")
    three_package = ROOT / "node_modules" / "three" / "package.json"
    three_build = ROOT / "node_modules" / "three" / "build"
    three_module = three_build / "three.module.js"
    three_core = three_build / "three.core.js"
    if not three_package.is_file() or not three_module.is_file() or not three_core.is_file():
        raise FileNotFoundError("Pinned Three.js package or required build modules are missing")
    package_data = json.loads(three_package.read_text(encoding="utf-8"))
    if package_data.get("version") != THREE_VERSION:
        raise ValueError(f"Expected Three.js {THREE_VERSION}, found {package_data.get('version')}")
    sample_scene = {
        "scene": 1, "title": "Preflight", "duration_seconds": 7.5,
        "narration_en": "A test line.", "visual": "A simple test scene.",
        "character_action": "The character waves.", "camera": "medium shot", "mood": "warm",
    }
    runtime_html = make_runtime_html(sample_scene, [{"name": "Preflight Character"}])
    script_match = re.search(r'<script type="module">(.*?)</script>', runtime_html, re.S)
    if not script_match:
        raise ValueError("Generated Three.js runtime HTML has no module script")
    node_check(script_match.group(1), "preflight/runtime.mjs")
    LOG.info("3D prompts, pinned Three.js, runtime HTML and built-in JavaScript fallbacks passed preflight")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    preflight()
    legacy.prepare()
    vendor = HTML_ROOT / "vendor"
    vendor.mkdir(parents=True, exist_ok=True)
    three_source = ROOT / "node_modules" / "three" / "build" / "three.module.js"
    if not three_source.is_file():
        raise FileNotFoundError("Three.js package is missing. Install three@0.180.0 before running.")
    three_core_source = ROOT / "node_modules" / "three" / "build" / "three.core.js"
    if not three_core_source.is_file():
        raise FileNotFoundError("Three.js core module is missing: three.core.js")
    shutil.copy2(three_source, vendor / "three.module.mjs")
    shutil.copy2(three_core_source, vendor / "three.core.js")
    LOG.info("Three.js runtime files staged: three.module.mjs + three.core.js")
    agents = ProviderPool()
    scenes, bible = make_story(agents)
    characters_module = make_character_module(agents, bible)
    write_json(BUILD / "character_bible.json", {"characters": bible})
    server, base_url = start_static_server()
    try:
        silent_clips = [
            render_scene(agents, scene, bible, characters_module, base_url)
            for scene in scenes
        ]
    finally:
        server.shutdown()
        server.server_close()

    legacy.concat_clips(silent_clips, ROOT / "english_silent_video.mp4")
    LOG.info("Silent English 3D film assembled. Starting Hindi translation, voice and karaoke subtitles.")
    legacy.translate_story(agents, scenes)
    legacy.make_final_video(scenes)
    LOG.info("FINAL 3D VIDEO READY: %s", ROOT / "final_video.mp4")
    fb_video_id = publish_video(ROOT / "final_video.mp4", legacy.TOPIC)
    if fb_video_id:
        LOG.info("Facebook publishing complete for Page '%s'.", os.getenv("FB_PAGE_NAME", "पूजा माटी की"))


if __name__ == "__main__":
    main()
