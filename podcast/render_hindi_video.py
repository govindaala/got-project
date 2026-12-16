#!/usr/bin/env python3
"""Assemble Hindi dialogue audio with pre-rendered screenshots on GitHub Actions."""
import argparse, json, subprocess
from pathlib import Path

def run(args):
    p=subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("Command failed: {}\n{}".format(" ".join(map(str,args)),p.stderr[-4000:]))

def probe_duration(path):
    p=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],check=True,text=True,capture_output=True)
    return float(p.stdout.strip())

def validate_media(path):
    if not path.is_file() or path.stat().st_size < 2048:
        raise RuntimeError("Rendered media is missing or unexpectedly small: {}".format(path))
    p=subprocess.run(
        ["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type","-of","json",str(path)],
        check=True,text=True,capture_output=True
    )
    info=json.loads(p.stdout)
    kinds={item.get("codec_type") for item in info.get("streams",[])}
    duration=float(info.get("format",{}).get("duration",0) or 0)
    if not {"video","audio"}.issubset(kinds) or duration <= 0:
        raise RuntimeError("Rendered media lacks a valid video/audio stream: {}".format(path))
    print("MEDIA_FILE_CHECK: PASS; file={}; duration={:.2f}s; size_mb={:.2f}".format(
        path.name,duration,path.stat().st_size/1024/1024
    ))
    return duration

def quote_concat(path):
    return str(path.resolve()).replace("'","'\\''")

def find_pages(artifact_dir, item, vertical):
    # GitHub artifact download can preserve an extra parent directory depending
    # on how the artifact was uploaded. Search recursively from the artifact root
    # instead of assuming browser_screenshots is exactly one directory deep.
    prefix="reel_turn_" if vertical else "turn_"
    stem="{}{:02d}_{}".format(prefix,int(item["turn"]),item["speaker"].lower())
    pages=sorted(artifact_dir.rglob(stem+"_page_*.png"))
    if pages: return pages
    singles=sorted(artifact_dir.rglob(stem+".png"))
    if singles: return [singles[0]]
    available=sorted(p.name for p in artifact_dir.rglob("*.png"))
    raise FileNotFoundError(
        "Missing browser screenshot for turn {}: {}. Artifact root: {}. PNG files found: {}. First names: {}".format(
            item["turn"],stem,artifact_dir,len(available),available[:12]))

def make_segment(item, audio_dir, screen_dir, work_dir, vertical=False, output=None):
    audio=audio_dir/"audio"/item["audio_file"]
    if not audio.exists(): audio=audio_dir/item["audio_file"]
    if not audio.exists(): raise FileNotFoundError("Missing F5 WAV: "+str(audio))
    pages=find_pages(screen_dir.parent,item,vertical)
    duration=probe_duration(audio)
    each=duration/len(pages)
    listing=work_dir/("slides_{:03d}_{}.txt".format(int(item["turn"]),"v" if vertical else "h"))
    lines=[]
    for page in pages:
        lines.extend(["file '{}'".format(quote_concat(page)),"duration {:.6f}".format(each)])
    lines.append("file '{}'".format(quote_concat(pages[-1])))
    listing.write_text("\n".join(lines)+"\n",encoding="utf-8")
    if output is None: output=work_dir/"turn_{:03d}.mp4".format(int(item["turn"]))
    vf=("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p"
        if vertical else
        "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p")
    run(["ffmpeg","-y","-hide_banner","-loglevel","error","-f","concat","-safe","0","-i",str(listing),
         "-i",str(audio),"-vf",vf,"-map","0:v:0","-map","1:a:0","-c:v","libx264","-preset","veryfast",
         "-crf","20","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(output)])
    validate_media(output)
    return output

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--artifact-dir",required=True)
    ap.add_argument("--audio-dir",required=True)
    ap.add_argument("--output-dir",required=True)
    a=ap.parse_args()
    artifact=Path(a.artifact_dir); audio_dir=Path(a.audio_dir); out=Path(a.output_dir)
    screen=artifact/"browser_screenshots"
    print("SCREENSHOT_SEARCH_ROOT:",artifact.resolve(),"direct_folder_exists:",screen.is_dir(),"png_count:",len(list(artifact.rglob("*.png"))))
    out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((audio_dir/"audio_manifest.json").read_text(encoding="utf-8"))
    if not manifest: raise RuntimeError("F5 audio manifest is empty.")
    turns=[int(x["turn"]) for x in manifest]
    if len(turns)!=len(set(turns)):
        raise RuntimeError("F5 audio manifest contains duplicate turn numbers.")
    if any(x.get("speaker") not in ("GEMINI","NVIDIA") or not x.get("audio_file") for x in manifest):
        raise RuntimeError("F5 audio manifest contains an invalid speaker or missing audio filename.")
    segments=[make_segment(x,audio_dir,screen,out) for x in manifest]
    concat=out/"episode_concat.txt"
    concat.write_text("\n".join("file '{}'".format(quote_concat(x)) for x in segments)+"\n",encoding="utf-8")
    episode=out/"GOT_Fasal_Bima_Facebook_Live_Ready.mp4"
    run(["ffmpeg","-y","-hide_banner","-loglevel","error","-f","concat","-safe","0","-i",str(concat),
         "-c","copy","-movflags","+faststart",str(episode)])
    validate_media(episode)
    # Always produce exactly three distinct Reels. Prefer editorial candidates,
    # then fill any missing slots with the next available discussion turns.
    candidates=[]
    cp=artifact/"reel_candidates.json"
    valid_turns={int(x["turn"]): x for x in manifest}
    if cp.exists():
        for c in json.loads(cp.read_text(encoding="utf-8")):
            number=int(c.get("turn", -1))
            if number in valid_turns and number not in [int(y["turn"]) for y in candidates]:
                candidates.append({"turn": number, "speaker": valid_turns[number]["speaker"]})
            if len(candidates)==3: break
    for item in manifest:
        number=int(item["turn"])
        if number not in [int(x["turn"]) for x in candidates]:
            candidates.append({"turn": number, "speaker": item["speaker"]})
        if len(candidates)==3: break
    if len(candidates)!=3:
        raise RuntimeError("Cannot create three distinct Reels: discussion has fewer than three audio turns.")
    reels=[]
    for i,c in enumerate(candidates,1):
        item=next(x for x in manifest if int(x["turn"])==int(c["turn"]))
        target=out/"GOT_Fasal_Bima_Reel_{:02d}.mp4".format(i)
        make_segment(item,audio_dir,screen,out,vertical=True,output=target)
        reels.append(str(target))
    print("MEDIA_FILE_CHECKS: PASS; main_video=1; reels={}".format(len(reels)))
    print("GITHUB_ACTIONS_FFMPEG_COMPLETE")
    print("FINAL_VIDEO:",episode,"size_mb:",round(episode.stat().st_size/1024/1024,1))
    print("REELS:",reels)

if __name__=="__main__": main()
