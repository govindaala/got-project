#!/usr/bin/env python3
"""Full GOT script/storyboard with FLUX.2 Klein prompts; no media search."""
import json,os
from pathlib import Path
import z_image_base_pipeline as base
ROOT=Path(__file__).resolve().parent
OUT=ROOT/"z_image_output"
def build():
 OUT.mkdir(parents=True,exist_ok=True)
 history=base.load_published_history()
 research,script=base.discover_unique_script(history)
 plan=base.make_visual_plan(script,research)
 scenes=plan.get("scenes") or []
 if not scenes: raise RuntimeError("Storyboard has no scenes")
 jobs=[]
 for si,scene in enumerate(scenes,1):
  no=int(scene.get("scene_no") or si); shots=scene.get("shots") or []
  if not shots:
   shots=[{"shot_id":f"{no:02d}A","script_text":scene.get("narration_excerpt",""),"visual_description":scene.get("visual_description",""),"duration_seconds":6}]
   scene["shots"]=shots
  for ji,shot in enumerate(shots,1):
   sid=str(shot.get("shot_id") or f"{no:02d}{chr(64+ji)}"); shot["shot_id"]=sid; shot["asset_type"]="image"
   jobs.append({"scene_no":no,"shot_id":sid,"script_text":str(shot.get("script_text") or scene.get("narration_excerpt") or ""),"visual_description":str(shot.get("visual_description") or ""),"duration_seconds":float(shot.get("duration_seconds") or 6),"motion":shot.get("motion") or "slow_zoom_in"})
 prompt="""Act as a senior cinematic documentary director and FLUX.2 Klein prompt engineer. For every input shot write one detailed English image prompt of 110-160 words. Include subject, action, scientifically plausible setting, foreground/midground/background, composition, camera angle, lens character, lighting, atmosphere, textures, depth and cinematic color grade. Preserve recurring character/prop/location continuity. Do not invent evidence; mark reconstructions as editorial reconstruction. Full-bleed vertical 9:16; no text, letters, numbers, captions, logos, watermarks, UI, borders or collage. Return strict JSON: {"visual_style":"...","continuity_guide":"...","prompts":[{"scene_no":1,"shot_id":"01A","image_prompt":"..."}]}. Include every job exactly once, preserving identifiers. Jobs: """+json.dumps(jobs,ensure_ascii=False)+"\nResearch: "+json.dumps(research,ensure_ascii=False)+"\nScript: "+json.dumps({"topic":script.get("topic"),"title":script.get("title")},ensure_ascii=False)
 result,model=base._generate_json(prompt,"FLUX2_KLEIN_PROMPTS")
 lookup={(int(x.get("scene_no",0)),str(x.get("shot_id",""))):str(x.get("image_prompt","")).strip() for x in result.get("prompts",[])}
 if len(lookup)!=len(jobs): raise RuntimeError("Prompt count mismatch")
 for scene in scenes:
  no=int(scene.get("scene_no") or 0)
  for shot in scene.get("shots",[]):
   value=lookup.get((no,str(shot.get("shot_id"))),"")
   if len(value)<350: raise RuntimeError(f"Detailed prompt missing/short: {no}/{shot.get('shot_id')}")
   shot["image_prompt"]=value
 plan["visual_style"]=str(result.get("visual_style") or "photorealistic cinematic science documentary")
 plan["continuity_guide"]=str(result.get("continuity_guide") or "Maintain continuity.")
 script["visual_plan"]=plan
 jobs=[]
 for scene in scenes:
  for shot in scene.get("shots",[]):
   jobs.append({"scene_no":int(scene.get("scene_no")),"shot_id":str(shot["shot_id"]),"image_prompt":shot["image_prompt"],"visual_description":shot.get("visual_description",""),"duration_seconds":float(shot.get("duration_seconds") or 6),"motion":shot.get("motion","slow_zoom_in")})
 package={"script":script,"research":research,"visual_plan":plan,"jobs":jobs,"settings":{"enable_chatterbox":os.getenv("CHATTERBOX_ENABLED","false").lower()=="true"}}
 (OUT/"production_input.json").write_text(json.dumps(package,ensure_ascii=False,indent=2),encoding="utf-8")
 (OUT/"script.json").write_text(json.dumps(script,ensure_ascii=False,indent=2),encoding="utf-8")
 print("FULL_SYSTEM_READY scenes=",len(scenes),"shots=",len(jobs),flush=True)
 return OUT/"production_input.json"
if __name__=="__main__": build()
