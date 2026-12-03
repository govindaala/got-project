import math
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 720, 1280, 15

def font(size, bold=False):
    p = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
    if not Path(p).exists():
        p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()

def centered(d, s, y, f, color):
    b=d.textbbox((0,0),s,font=f); d.text(((W-b[2]+b[0])/2,y),s,font=f,fill=color,stroke_width=2,stroke_fill=(15,25,55))

def mascot(d, t):
    x=360; y=int(910+math.sin(t*3)*12)
    d.ellipse((x-76,y-80,x+76,y+72),fill=(255,197,105),outline=(130,76,43),width=6)
    for ex in (x-28,x+28):
        d.ellipse((ex-12,y-18,ex+12,y+12),fill=(255,255,255))
        d.ellipse((ex-5,y-9,ex+5,y+8),fill=(30,45,75))
    d.arc((x-30,y+3,x+30,y+48),5,175,fill=(110,55,40),width=5)
    d.rounded_rectangle((x-53,y+65,x+53,y+210),radius=35,fill=(65,153,222),outline=(30,75,135),width=6)
    wave=int(math.sin(t*4)*20)
    d.line((x-42,y+105,x-105,y+145+wave),fill=(255,197,105),width=18)
    d.line((x+42,y+105,x+105,y+130-wave),fill=(255,197,105),width=18)
    d.line((x-20,y+200,x-35,y+245),fill=(40,65,110),width=18)
    d.line((x+20,y+200,x+35,y+245),fill=(40,65,110),width=18)

_BG = None

def _background():
    global _BG
    if _BG is None:
        _BG = Image.new("RGB",(W,H))
        bd = ImageDraw.Draw(_BG)
        for y in range(H):
            q=y/H
            color=(int(26*(1-q)+7*q),int(66*(1-q)+14*q),int(119*(1-q)+43*q))
            bd.line((0,y,W,y),fill=color)
    return _BG

def draw_scene(fact,t,n):
    topic=(fact.get("topic","")+" "+fact.get("headline","")).lower()
    im=_background().copy(); d=ImageDraw.Draw(im,"RGBA")
    # Gradient background is cached; only the stars and scene elements move.
    for i in range(35):
        x=(i*137+n*2)%W; y=(i*211+n*3)%H; r=2+i%3
        d.ellipse((x-r,y-r,x+r,y+r),fill=(200,225,255,160))
    d.ellipse((-100,1030,820,1380),fill=(34,78,112))
    if "ऑक्टोपस" in topic or "octopus" in topic:
        cx=360; cy=int(590+math.sin(t*2)*18)
        for i in range(8):
            a=i*math.tau/8+math.sin(t*2+i)*.15
            ex=cx+math.cos(a)*(110+10*math.sin(t*3+i)); ey=cy+math.sin(a)*(110+10*math.sin(t*3+i))
            d.line((cx+math.cos(a)*50,cy+math.sin(a)*50,ex,ey),fill=(239,116,178),width=19)
            d.ellipse((ex-10,ey-10,ex+10,ey+10),fill=(255,190,215))
        d.ellipse((cx-75,cy-75,cx+75,cy+75),fill=(246,130,190),outline=(125,55,120),width=5)
        for ex in (cx-27,cx+27):
            d.ellipse((ex-13,cy-12,ex+13,cy+18),fill="white"); d.ellipse((ex-5,cy-4,ex+5,cy+12),fill=(30,38,75))
        d.arc((cx-22,cy+15,cx+22,cy+49),10,170,fill=(100,35,80),width=4)
        centered(d,"समुद्र का अनोखा जीव",300,font(30,True),(205,245,255))
    elif "शुक्र" in topic or "venus" in topic:
        cx=360; cy=int(590+math.sin(t)*10)
        d.ellipse((cx-115,cy-115,cx+115,cy+115),fill=(242,177,86),outline=(255,230,164),width=8)
        for k in range(5):
            yy=cy-75+k*36+math.sin(t+k)*8
            d.arc((cx-100,yy-25,cx+100,yy+25),5,175,fill=(188,105,65),width=12)
        d.ellipse((cx-38,cy-28,cx-20,cy-5),fill=(65,48,70)); d.ellipse((cx+20,cy-28,cx+38,cy-5),fill=(65,48,70))
        d.arc((cx-35,cy-5,cx+35,cy+45),10,170,fill=(90,55,55),width=6)
        d.ellipse((cx-170,cy-35,cx+170,cy+35),outline=(255,220,130),width=11)
        centered(d,"जहाँ दिन, साल से लंबा!",300,font(30,True),(255,232,185))
    elif "शार्क" in topic or "shark" in topic or "पेड़" in topic:
        cx=int(360+math.sin(t*2)*22); cy=590
        d.polygon([(cx-145,cy),(cx-220,cy-70),(cx-205,cy+55)],fill=(91,166,195))
        d.ellipse((cx-170,cy-80,cx+155,cy+80),fill=(105,185,210),outline=(35,91,125),width=6)
        d.polygon([(cx-20,cy-65),(cx+30,cy-160),(cx+80,cy-55)],fill=(78,151,184))
        d.ellipse((cx+88,cy-28,cx+105,cy-10),fill=(15,40,55))
        d.rectangle((540,650,562,850),fill=(120,75,42)); d.ellipse((490,555,615,710),fill=(75,177,105))
        centered(d,"शार्क पेड़ों से भी पुरानी!",300,font(28,True),(205,245,255))
    elif "बिजली" in topic or "lightning" in topic:
        cx=360; cy=585
        d.ellipse((cx-190,cy-105,cx+190,cy+90),fill=(82,100,150)); d.ellipse((cx-110,cy-155,cx+100,cy+65),fill=(91,108,158))
        pts=[(cx+15,cy-85),(cx-45,cy+5),(cx+5,cy+5),(cx-30,cy+115),(cx+80,cy-15),(cx+25,cy-15)]
        d.polygon(pts,fill=(255,235,75),outline=(255,255,210))
        centered(d,"बिजली की गर्मी!",300,font(32,True),(255,239,150))
    elif "संसद" in topic or "परिसीमन" in topic or "लोकसभा" in topic:
        d.rectangle((145,560,575,820),fill=(231,213,168),outline=(125,91,61),width=7)
        d.polygon([(120,565),(360,420),(600,565)],fill=(208,178,123),outline=(125,91,61))
        for x in range(185,550,72): d.rectangle((x,620,x+36,805),fill=(255,246,214),outline=(145,111,75),width=4)
        d.line((360,410,360,300),fill=(230,230,230),width=6); w=int(math.sin(t*5)*12)
        d.polygon([(365,305),(455,320+w),(445,365-w),(365,350)],fill=(255,153,51))
        d.polygon([(365,350),(445,365-w),(445,410-w),(365,395)],fill="white")
        d.polygon([(365,395),(445,410-w),(435,455-w),(365,440)],fill=(19,136,8))
        centered(d,"भारत की संसद",300,font(36,True),(255,240,195))
    else:
        centered(d,"आज का रोचक तथ्य",300,font(34,True),(255,232,165))
    mascot(d,t)
    # Consistent title card on top
    d.rounded_rectangle((30,55,W-30,220),radius=28,fill=(7,15,38,225),outline=(145,205,255,190),width=3)
    title=fact.get("headline",fact.get("topic","आज का रोचक तथ्य"))
    f=font(34,True); words=title.split(); lines=[]; line=""
    for word in words:
        test=(line+" "+word).strip()
        if d.textbbox((0,0),test,font=f)[2]>W-100 and line: lines.append(line); line=word
        else: line=test
    if line: lines.append(line)
    for j,s in enumerate(lines[:2]):
        b=d.textbbox((0,0),s,font=f); d.text(((W-(b[2]-b[0]))/2,90+j*50),s,font=f,fill="white",stroke_width=2,stroke_fill=(20,30,65))
    return im

def create_cartoon_animation(fact,audio_path,output_path,work_dir):
    work=Path(work_dir); frames=work/"cartoon_frames"; frames.mkdir(parents=True,exist_ok=True)
    for stale in frames.glob("frame_*.jpg"):
        stale.unlink()
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(audio_path)],capture_output=True,text=True,check=True)
    duration=max(6.0,min(42.0,float(probe.stdout.strip())+0.4)); count=int(duration*FPS)
    for i in range(count):
        draw_scene(fact,i/FPS,i).save(frames/f"frame_{i:05d}.jpg",quality=88,optimize=True)
        if i%60==0: print(f"Cartoon frames: {i}/{count}")
    subprocess.run(["ffmpeg","-y","-framerate",str(FPS),"-i",str(frames/"frame_%05d.jpg"),"-an","-c:v","libx264","-preset","veryfast","-crf","22","-pix_fmt","yuv420p","-movflags","+faststart",str(output_path)],check=True)
    for frame_file in frames.glob("frame_*.jpg"):
        frame_file.unlink()
    frames.rmdir()
    print(f"Cartoon animation ready: {duration:.1f}s")
