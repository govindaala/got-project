import math
import os
import re
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 720, 1280, 24
FONT_REG = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"

def font(size, bold=False):
    p = FONT_BOLD if bold else FONT_REG
    if not Path(p).exists():
        p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()

def text_center(d, s, y, f, fill=(255,255,255), max_width=620, max_lines=2):
    words = str(s).split()
    lines, line = [], ""
    for word in words:
        test = (line + " " + word).strip()
        if d.textbbox((0,0), test, font=f)[2] > max_width and line:
            lines.append(line); line = word
        else:
            line = test
    if line: lines.append(line)
    for j, line in enumerate(lines[:max_lines]):
        b = d.textbbox((0,0), line, font=f)
        d.text(((W-(b[2]-b[0]))/2, y+j*(f.size+9)), line, font=f, fill=fill,
               stroke_width=2, stroke_fill=(12,24,48))

def sentences(script):
    parts = [x.strip() for x in re.split(r"(?<=[।!?])\s+", script) if x.strip()]
    return parts or [script.strip()]

def scene_kind(sentence, index):
    s = sentence.lower()
    # Match the specific action before broad words such as Lok Sabha or Parliament.
    if any(k in s for k in ["महिला", "आरक्षण", "33 प्रतिशत", "एक तिहाई"]): return "women"
    if any(k in s for k in ["वोट", "मतदान", "मताधिकार", "मतों का", "मत मूल्य", "पारित", "बहुमत", "सदन में"]): return "vote"
    if any(k in s for k in ["2051", "अनुपात", "राज्यों के बीच", "उत्तर", "दक्षिण"]): return "balance"
    if any(k in s for k in ["50 प्रतिशत", "सीट", "850", "लोकसभा", "विधानसभा"]): return "seats"
    if any(k in s for k in ["राष्ट्रपति", "मंजूरी", "संविधान", "संशोधन", "विधेयक", "अनुच्छेद"]): return "constitution"
    if any(k in s for k in ["मध्य प्रदेश", "एमपी", "प्रदेश", "राज्य"]): return "india"
    if any(k in s for k in ["संसद", "राज्यसभा"]): return "parliament"
    return ["parliament", "seats", "balance", "women", "constitution", "vote", "india"][index % 7]

def draw_person(d, x, y, t, color=(255,194,116), scale=1.0, walking=True):
    bob = int(math.sin(t*9)*7) if walking else 0
    y += bob
    r = int(27*scale)
    d.ellipse((x-r,y-r,x+r,y+r), fill=color, outline=(92,55,39), width=4)
    d.ellipse((x-10*scale,y-7*scale,x-3*scale,y+2*scale), fill=(30,40,60))
    d.ellipse((x+3*scale,y-7*scale,x+10*scale,y+2*scale), fill=(30,40,60))
    d.arc((x-11*scale,y+2*scale,x+11*scale,y+18*scale), 5, 175, fill=(100,48,40), width=3)
    d.rounded_rectangle((x-25*scale,y+25*scale,x+25*scale,y+105*scale), radius=13, fill=(54,133,207), outline=(24,64,112), width=3)
    swing = math.sin(t*9)*17 if walking else 0
    d.line((x-16*scale,y+48*scale,x-37*scale,y+76*scale+swing), fill=color, width=max(5,int(11*scale)))
    d.line((x+16*scale,y+48*scale,x+37*scale,y+76*scale-swing), fill=color, width=max(5,int(11*scale)))
    d.line((x-10*scale,y+100*scale,x-18*scale,y+140*scale+ swing), fill=(35,47,78), width=max(6,int(13*scale)))
    d.line((x+10*scale,y+100*scale,x+18*scale,y+140*scale- swing), fill=(35,47,78), width=max(6,int(13*scale)))

def draw_parliament(d, t):
    # domed parliament building with animated flag and moving clouds
    d.ellipse((75,825,645,930), fill=(25,47,77))
    d.rectangle((130,600,590,835), fill=(228,211,174), outline=(112,83,57), width=7)
    d.rectangle((105,575,615,625), fill=(198,174,130), outline=(112,83,57), width=5)
    d.pieslice((245,410,475,645), 180, 360, fill=(213,190,148), outline=(112,83,57), width=6)
    d.rectangle((245,525,475,610), fill=(213,190,148))
    for x in range(165,570,62):
        d.rectangle((x,655,x+30,825), fill=(255,244,214), outline=(140,111,78), width=3)
    d.line((360,410,360,300), fill=(240,240,240), width=7)
    w = int(math.sin(t*5)*14)
    d.polygon([(365,305),(455,320+w),(445,355+w),(365,345)], fill=(255,153,51))
    d.polygon([(365,345),(445,355+w),(445,390+w),(365,380)], fill="white")
    d.polygon([(365,380),(445,390+w),(435,425+w),(365,415)], fill=(19,136,8))

def draw_seat_chart(d, t):
    # seat blocks visibly grow in sequence
    d.rounded_rectangle((80,420,640,850), radius=35, fill=(14,35,72), outline=(112,185,245), width=5)
    d.text((145,455),"सीटों में प्रस्तावित वृद्धि",font=font(30,True),fill=(255,255,255))
    for row in range(4):
        for col in range(10):
            x=140+col*46; y=545+row*54
            if row*10+col < int(40*(0.25+0.75*(0.5+0.5*math.sin(t*1.6)))):
                c=(255,175,72)
            else: c=(75,115,165)
            d.rounded_rectangle((x,y,x+28,y+28),radius=5,fill=c)
    d.text((190,790),"50% बढ़ोतरी का प्रस्ताव",font=font(28,True),fill=(255,224,164))

def draw_balance(d, t):
    # balance scale and two groups of state silhouettes
    d.line((360,465,360,805), fill=(240,205,120), width=18)
    d.ellipse((315,430,405,520), fill=(240,205,120), outline=(110,75,35), width=5)
    sway=math.sin(t*1.2)*20
    d.line((145,560+sway,575,560-sway),fill=(240,205,120),width=14)
    for x,y in [(175,560+sway),(545,560-sway)]:
        d.line((x,y,x-45,730),fill=(240,205,120),width=6)
        d.line((x,y,x+45,730),fill=(240,205,120),width=6)
        d.arc((x-65,690+(sway if x<360 else -sway),x+65,780+(sway if x<360 else -sway)),0,180,fill=(240,205,120),width=8)
    for i in range(4):
        draw_person(d,190+i*35,820, t+i, color=(113,190,232),scale=.55,walking=False)
        draw_person(d,430+i*35,820, t+i, color=(245,165,112),scale=.55,walking=False)

def draw_women(d, t):
    d.rounded_rectangle((95,435,625,850),radius=32,fill=(28,49,85),outline=(240,174,116),width=5)
    d.text((235,475),"महिला प्रतिनिधित्व",font=font(30,True),fill=(255,255,255))
    for i in range(6):
        x=170+i*76
        draw_person(d,x,625+int(math.sin(t*2+i)*7),t+i,color=(244,164+8*(i%2),139),scale=.72,walking=False)
    d.rounded_rectangle((190,790,530,845),radius=20,fill=(153,72,100))
    d.text((275,798),"1/3 आरक्षण",font=font(28,True),fill=(255,255,255))

def draw_vote(d, t):
    d.rounded_rectangle((85,445,635,845),radius=30,fill=(22,44,80),outline=(130,184,230),width=5)
    # ballot box and ballot falling into slot
    d.polygon([(220,620),(500,620),(535,810),(185,810)],fill=(223,229,232),outline=(50,75,105))
    d.rectangle((300,605,420,625),fill=(35,45,62))
    by=500+int((t*95)%105)
    d.polygon([(340,by),(420,by),(415,by+90),(345,by+90)],fill=(255,255,240),outline=(80,80,80))
    d.line((365,by+42,385,by+62,410,by+20),fill=(30,135,80),width=8)
    d.text((220,490),"संसद में मतदान",font=font(30,True),fill=(255,255,255))

def draw_constitution(d, t):
    # large constitution book with glowing pages
    d.rounded_rectangle((145,525,575,825),radius=25,fill=(94,38,49),outline=(239,190,120),width=9)
    d.polygon([(360,550),(555,575),(555,790),(360,815)],fill=(250,238,204),outline=(160,130,90))
    d.polygon([(360,550),(165,575),(165,790),(360,815)],fill=(255,247,222),outline=(160,130,90))
    for y in range(610,770,35):
        d.line((195,y,335,y+8),fill=(165,145,112),width=4)
        d.line((385,y+8,525,y),fill=(165,145,112),width=4)
    d.line((360,550,360,815),fill=(112,80,55),width=6)
    d.ellipse((290,420,430,560),outline=(255,210,100),width=9)

def draw_india(d, t):
    # stylized India silhouette, state-like grid and Madhya Pradesh highlight
    pts=[(300,420),(370,390),(420,445),(490,465),(475,540),(530,600),(475,670),(455,755),(390,830),(350,780),(300,725),(270,650),(220,590),(245,520)]
    d.polygon(pts,fill=(232,185,111),outline=(255,245,210))
    d.polygon([(295,575),(390,565),(415,650),(340,690),(280,645)],fill=(42,150,110),outline=(255,255,255))
    d.ellipse((330,605,355,630),fill=(255,255,255))
    d.text((235,855),"मध्य प्रदेश सहित राज्यों पर असर",font=font(25,True),fill=(255,255,255))

def _background():
    global _BG
    if _BG is None:
        _BG = Image.new("RGB",(W,H))
        pix = _BG.load()
        for y in range(H):
            q = y/H
            c = (int(16+18*(1-q)),int(34+34*(1-q)),int(67+53*(1-q)))
            for x in range(W): pix[x,y] = c
    return _BG

_BG = None

CINEMATIC_IMAGE_CACHE = {}

def draw_scene(fact, sentence, kind, t, frame, scene_no, scene_count):
    # AI-generated documentary stills receive a subtle Ken Burns zoom. If the
    # image API is not configured, keep the deterministic local illustration.
    stills = fact.get("cinematic_images", [])
    documentary_background = False
    if stills:
        path = stills[min(scene_no, len(stills) - 1)]
        try:
            if path not in CINEMATIC_IMAGE_CACHE:
                CINEMATIC_IMAGE_CACHE[path] = Image.open(path).convert("RGB")
            source = CINEMATIC_IMAGE_CACHE[path]
            scale = max(W / source.width, H / source.height) * (1.0 + 0.035 * math.sin(t * 0.35))
            resized = source.resize((int(source.width * scale), int(source.height * scale)), Image.Resampling.LANCZOS)
            left = max(0, (resized.width - W) // 2)
            top = max(0, (resized.height - H) // 2)
            im = resized.crop((left, top, left + W, top + H))
            shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sd = ImageDraw.Draw(shade)
            sd.rectangle((0, 0, W, 220), fill=(0, 0, 0, 115))
            sd.rectangle((0, 1010, W, H), fill=(0, 0, 0, 150))
            im = Image.alpha_composite(im.convert("RGBA"), shade).convert("RGB")
            documentary_background = True
        except Exception as exc:
            print(f"Could not load cinematic still {path}: {exc}")
            im = _background().copy()
    else:
        im = _background().copy()

    d = ImageDraw.Draw(im)
    if not documentary_background:
        for i in range(24):
            x=(i*139+frame*2)%W; y=(i*197+frame)%H
            d.ellipse((x,y,x+3,y+3),fill=(95,135,175))
        d.ellipse((-90,1030,810,1370),fill=(23,48,77))
        if kind=="parliament": draw_parliament(d,t)
        elif kind=="seats": draw_seat_chart(d,t)
        elif kind=="balance": draw_balance(d,t)
        elif kind=="women": draw_women(d,t)
        elif kind=="vote": draw_vote(d,t)
        elif kind=="constitution": draw_constitution(d,t)
        else: draw_india(d,t)
        x=70+int((frame*3.0)%(W-140))
        draw_person(d,x,945,t,color=(255,197,126),scale=.68,walking=True)
    # top headline and current narration beat
    d.rounded_rectangle((24,28,W-24,190),radius=26,fill=(5,13,32),outline=(117,174,220),width=3)
    text_center(d,fact.get("headline",fact.get("topic","परिसीमन")),55,font(32,True))
    d.rounded_rectangle((35,1070,W-35,1225),radius=24,fill=(5,14,34),outline=(93,145,190),width=3)
    text_center(d,sentence,1080,font(22,True),(255,230,170),max_width=620,max_lines=3)
    # progress dots show scene changes
    for i in range(scene_count):
        x0=(W-(scene_count*22-6))//2+i*22
        d.ellipse((x0,220,x0+13,233),fill=(255,190,88) if i==scene_no else (90,115,145))
    return im

def create_cartoon_animation(fact,audio_path,output_path,work_dir):
    work=Path(work_dir); frames=work/"cartoon_frames"; frames.mkdir(parents=True,exist_ok=True)
    for old in frames.glob("frame_*.jpg"): old.unlink()
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(audio_path)],capture_output=True,text=True,check=True)
    duration=max(6.0,min(120.0,float(probe.stdout.strip())+0.5))
    beats=sentences(fact.get("script",""))
    timed_captions=[]
    try:
        from speech_timing import align_narration
        aligned=align_narration(audio_path,fact.get("script",""),os.getenv("WHISPER_MODEL","base"))
        timed_captions=aligned.get("captions",[])
        boundaries=[
            (max(0.0,item["start"]),min(duration,item["end"]),item["sentence"],
             scene_kind(item["sentence"],i))
            for i,item in enumerate(aligned["sentences"])
        ]
        print(f"Local Whisper alignment active: {len(timed_captions)} timed caption cues")
    except Exception as exc:
        print(f"Whisper alignment unavailable; using sentence-duration fallback: {exc}")
        weights=[max(1,len(re.sub(r"\s","",s))) for s in beats]
        total=sum(weights)
        boundaries=[]; acc=0.0
        for i,w in enumerate(weights):
            start=acc
            acc += duration*w/total
            boundaries.append((start,acc,beats[i],scene_kind(beats[i],i)))
    # Extend the final visual to cover the complete narration, including trailing silence.
    if boundaries:
        last=boundaries[-1]
        boundaries[-1]=(last[0],duration,last[2],last[3])
    count=int(duration*FPS)
    print(f"Rendering {len(boundaries)} changing cartoon scenes across {duration:.1f}s")
    for i in range(count):
        t=i/FPS
        idx=next((j for j,b in enumerate(boundaries) if b[0] <= t < b[1]),len(boundaries)-1)
        _,_,sentence,kind=boundaries[idx]
        active_caption=sentence
        for cue in timed_captions:
            if cue["start"] <= t <= cue["end"]:
                active_caption=cue["text"]
                break
        # ShortGPT-style audio-timed caption overlays on the active semantic scene.
        current=draw_scene(fact,active_caption,kind,t,i,idx,len(boundaries))
        if idx>0 and t-boundaries[idx][0] < 0.28:
            prev_caption=boundaries[idx-1][2]; prev_kind=boundaries[idx-1][3]
            previous=draw_scene(fact,prev_caption,prev_kind,t,i,idx-1,len(boundaries))
            alpha=min(1.0,(t-boundaries[idx][0])/0.28)
            current=Image.blend(previous,current,alpha)
        current.save(frames/f"frame_{i:05d}.jpg",quality=87,optimize=True)
        if i%90==0: print(f"Animated frames: {i}/{count}")
    subprocess.run(["ffmpeg","-y","-framerate",str(FPS),"-i",str(frames/"frame_%05d.jpg"),"-an","-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p","-movflags","+faststart",str(output_path)],check=True)
    for f in frames.glob("frame_*.jpg"): f.unlink()
    frames.rmdir()
    print(f"Scene-based cartoon animation ready: {duration:.1f}s; {len(beats)} scenes")
