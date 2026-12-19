from __future__ import annotations
import base64,io,json,os,re,time
from pathlib import Path
import requests
from PIL import Image

MODEL='nvidia/nemotron-3.5-super-vl-120b-a12b'
URL='https://integrate.api.nvidia.com/v1/chat/completions'

def thumb(path):
    with Image.open(path) as im:
        im=im.convert('RGB'); im.thumbnail((448,448)); b=io.BytesIO(); im.save(b,format='JPEG',quality=78)
    return b.getvalue()

def parse(raw,n):
    s=re.sub(r'^```(?:json)?|```$','',(raw or '').strip(),flags=re.I|re.M).strip()
    m=re.search(r'\{.*\}',s,re.S)
    if not m: raise ValueError('Vision model did not return JSON')
    x=json.loads(m.group(0)); i=int(x.get('index',-1)); c=float(x.get('confidence',0))
    if i < -1 or i >= n or not 0 <= c <= 1: raise ValueError('Invalid vision selection')
    return {'index':i,'confidence':c,'reason':str(x.get('reason',''))[:180]}

def prompt_for(scene,candidates):
    rows='\n'.join(f"{i}: {x.get('title','')} | {x.get('description','')}" for i,x in enumerate(candidates))
    return ('Strictly match the attached candidate images to this Hindi science narration. Reject merely related but incorrect subjects. Prefer clear, high quality images. If none matches, return index -1. Return only JSON {"index": integer, "confidence": 0..1, "reason": "short"}.\nNarration: '+str(scene.get('narration_excerpt',''))[:800]+'\nVisual description: '+str(scene.get('visual_description',''))[:600]+'\nQuery: '+str(scene.get('search_query',''))+'\nCandidates:\n'+rows)

def gemini_judge(prompt,raws,key):
    from google import genai
    from google.genai import types
    parts=[prompt]+[types.Part.from_bytes(data=x,mime_type='image/jpeg') for x in raws]
    client=genai.Client(api_key=key); last=None
    for attempt in range(2):
        try:
            r=client.models.generate_content(model='gemini-3.5-flash',contents=parts,config=types.GenerateContentConfig(response_mime_type='application/json',temperature=0))
            return parse(r.text or '',len(raws))
        except Exception as e:
            last=e; print('GEMINI_VISION_RETRY',attempt+1,type(e).__name__,str(e)[:140],flush=True)
            if attempt==0: time.sleep(5)
    raise RuntimeError('Gemini Vision failed twice') from last

def nvidia_judge(prompt,raws,key):
    content=[{'type':'text','text':prompt}]
    for raw in raws:
        enc=base64.b64encode(raw).decode('ascii')
        content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+enc}})
    last=None
    for attempt in range(2):
        try:
            r=requests.post(URL,headers={'Authorization':'Bearer '+key,'Accept':'application/json'},json={'model':MODEL,'temperature':0,'max_tokens':180,'messages':[{'role':'user','content':content}]},timeout=(25,120))
            r.raise_for_status(); return parse(r.json()['choices'][0]['message']['content'],len(raws))
        except Exception as e:
            last=e; print('NVIDIA_VISION_RETRY',attempt+1,'status',getattr(getattr(e,'response',None),'status_code',None),type(e).__name__,str(e)[:140],flush=True)
            if attempt==0: time.sleep(5)
    raise RuntimeError('NVIDIA Vision failed twice') from last

def judge_scene_assets(script,media,output_dir):
    from PIL import Image,ImageDraw,ImageFont
    g=os.getenv('GEMINI_API_KEY','').strip(); n=os.getenv('NVIDIA_API_KEY','').strip()
    if not g or not n: raise RuntimeError('Both GEMINI_API_KEY and NVIDIA_API_KEY are required for dual vision judging')
    scenes=(script.get('visual_plan') or {}).get('scenes',[]); all_images=[x for x in media if x.get('media_type')=='image' and x.get('file')]
    output_dir.mkdir(parents=True,exist_ok=True)
    for scene in scenes:
        if scene.get('asset_type')!='image': continue
        images=[x for x in all_images if x.get('scene_no')==scene.get('scene_no')]
        if not images:
            scene['visual_selection_status']='stat_card_no_scene_media'
            scene['selected_media_file']=''
            print('SCENE_MEDIA_SHORTAGE_STAT_CARD:',scene.get('scene_no'),flush=True)
            continue
        terms=set(re.findall(r'[a-z0-9]{3,}',str(scene.get('search_query','')).lower()))
        ranked=sorted(images,key=lambda x:len(terms & set(re.findall(r'[a-z0-9]{3,}',(str(x.get('title',''))+' '+str(x.get('description',''))).lower()))),reverse=True)[:5]
        candidates=[]; raws=[]
        for item in ranked:
            try: candidates.append(item); raws.append(thumb(item['file']))
            except Exception as e: print('VISION_THUMB_SKIP',type(e).__name__,flush=True)
        gr=nr={'index':-1,'confidence':0.0,'reason':'no candidates'}
        if raws:
            p=prompt_for(scene,candidates)
            try: gr=gemini_judge(p,raws,g)
            except Exception as e: print('GEMINI_VISION_FAILED',type(e).__name__,str(e)[:160],flush=True)
            try: nr=nvidia_judge(p,raws,n)
            except Exception as e: print('NVIDIA_VISION_FAILED',type(e).__name__,str(e)[:160],flush=True)
        if gr['index']>=0 and gr['index']==nr['index'] and min(gr['confidence'],nr['confidence'])>=0.60:
            scene['selected_media_file']=candidates[gr['index']]['file']; scene['visual_selection_status']='dual_model_consensus'
            print('DUAL_VISION_CONSENSUS',scene.get('scene_no'),scene['selected_media_file'],gr['confidence'],nr['confidence'],flush=True)
        else:
            # Explicitly mark this scene for a graphic fallback; never force an unrelated stock image.
            scene['visual_selection_status']='stat_card_no_dual_consensus'
            scene['selected_media_file']=''
            print('DUAL_VISION_NO_CONSENSUS',scene.get('scene_no'),'gemini=',gr,'nvidia=',nr,flush=True)
    return media


def create_stat_card(scene, destination):
    """Create a clean illustrative fallback when the two vision models do not agree."""
    from PIL import Image, ImageDraw, ImageFont
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1080, 1920), (9, 18, 34))
    draw = ImageDraw.Draw(image)
    for x in range(0, 1080, 120):
        draw.line((x, 0, x, 1920), fill=(20, 39, 58), width=2)
    for y in range(0, 1920, 120):
        draw.line((0, y, 1080, y), fill=(20, 39, 58), width=2)
    draw.rounded_rectangle((70, 520, 1010, 1390), radius=38, fill=(18, 35, 54), outline=(55, 112, 145), width=4)
    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
    bold_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    def font(size, bold=False):
        path = bold_path if bold else font_path
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size=size)
    draw.rounded_rectangle((112, 585, 968, 705), radius=20, fill=(255, 214, 0))
    draw.text((540, 645), "SCIENCE EXPLAINED", font=font(48, True), fill=(10, 18, 30), anchor="mm")
    title = str(scene.get("overlay_title") or scene.get("search_query") or "वैज्ञानिक जानकारी")
    body = str(scene.get("narration_excerpt") or scene.get("visual_description") or "")
    def wrap(value, face, width, limit):
        lines, current = [], ""
        for word in value.split():
            trial = (current + " " + word).strip()
            if draw.textbbox((0, 0), trial, font=face)[2] <= width:
                current = trial
            else:
                if current: lines.append(current)
                current = word
            if len(lines) >= limit: break
        if current and len(lines) < limit: lines.append(current)
        return lines
    tf, bf = font(54, True), font(40)
    for i, line in enumerate(wrap(title, tf, 820, 3)):
        draw.text((540, 820 + i * 75), line, font=tf, fill=(255, 255, 255), anchor="mm")
    for i, line in enumerate(wrap(body, bf, 820, 6)):
        draw.text((540, 1060 + i * 58), line, font=bf, fill=(215, 226, 238), anchor="mm")
    draw.text((540, 1460), "दृश्यात्मक व्याख्या • सत्यापित फुटेज उपलब्ध नहीं", font=font(28), fill=(145, 174, 195), anchor="mm")
    image.save(destination, format="PNG", optimize=True)
    return destination
