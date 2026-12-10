#!/usr/bin/env python3
"""Generate SEO metadata with NVIDIA + Exa and optionally publish Facebook Reels."""
import json, os, pathlib, sys, time, urllib.parse, urllib.request

BASE="https://graph.facebook.com/v27.0"
PAGE_ID=os.getenv("FB_PAGE_ID","300322056968342")
USER_TOKEN=os.getenv("FB_TOKEN","").strip()
NVIDIA_KEY=os.getenv("NVIDIA_API_KEY","").strip()
EXA_KEY=os.getenv("EXA_API_KEY","").strip()
PUBLISH=os.getenv("PUBLISH","false").lower()=="true"
MAX_VIDEOS=max(1,min(10,int(os.getenv("MAX_VIDEOS","10"))))

def graph(path, params=None, token=None):
    params=dict(params or {})
    if token: params['access_token']=token
    data=urllib.parse.urlencode(params).encode()
    req=urllib.request.Request(BASE+path,data=data,method='POST')
    try:
        with urllib.request.urlopen(req,timeout=90) as r: return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError('Meta API HTTP %s: %s'%(e.code,e.read().decode('utf-8','replace')[:1000]))

def page_token():
    if not USER_TOKEN: raise RuntimeError('FB_TOKEN secret missing')
    url=BASE+'/me/accounts?'+urllib.parse.urlencode({'fields':'id,name,access_token','limit':100,'access_token':USER_TOKEN})
    try:
        with urllib.request.urlopen(url,timeout=60) as r:
            data=json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail=e.read().decode('utf-8','replace')[:2000]
        raise RuntimeError('Meta Page-token lookup HTTP %s: %s'%(e.code,detail))
    for p in data.get('data',[]):
        if str(p.get('id'))==PAGE_ID and p.get('access_token'):
            print('TARGET_PAGE_CONFIRMED:',p.get('name'),PAGE_ID)
            return p['access_token']
    raise RuntimeError('Target Page token not returned by Meta')

def exa_context(topic):
    if not EXA_KEY: return ''
    payload={'query':topic+' latest verified space science NASA ESA research','type':'auto','numResults':5,'contents':{'text':{'maxCharacters':1200}}}
    req=urllib.request.Request('https://api.exa.ai/search',data=json.dumps(payload).encode(),headers={'x-api-key':EXA_KEY,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=45) as r: results=json.loads(r.read().decode()).get('results',[])
        return '\n'.join('%s %s %s'%(x.get('title',''),x.get('url',''),(x.get('text') or '')[:800]) for x in results[:5])
    except Exception as e:
        print('EXA_UNAVAILABLE:',type(e).__name__); return ''

def seo(topic, filename):
    if not NVIDIA_KEY: raise RuntimeError('NVIDIA_API_KEY secret missing')
    prompt=('Create accurate Facebook Reels SEO metadata for a short space-science video. Topic: '+topic+'; filename: '+filename+'; research: '+exa_context(topic)+' . Return JSON keys title, caption, hashtags. Caption 2-4 engaging sentences in natural Hindi with relevant English science terms. Hashtags 5-8. No invented facts, dates, numbers, or unsupported latest claims.')
    payload={'model':os.getenv('NVIDIA_MODEL') or 'nvidia/nemotron-3.5-bolt-e4b','messages':[{'role':'system','content':'Return valid JSON only.'},{'role':'user','content':prompt}],'temperature':0.25,'max_tokens':700}
    req=urllib.request.Request('https://integrate.api.nvidia.com/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+NVIDIA_KEY,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=120) as r: result=json.loads(r.read().decode())
    raw=result['choices'][0]['message']['content'].strip()
    if raw.startswith('```'): raw=raw.strip('`').replace('json','',1).strip()
    obj=json.loads(raw)
    title=str(obj.get('title','')).strip(); caption=str(obj.get('caption','')).strip(); tags=obj.get('hashtags',[])
    if isinstance(tags,str): tags=tags.split()
    tags=' '.join('#'+str(t).strip().lstrip('#').replace(' ','') for t in tags if str(t).strip())
    if not title or not caption: raise RuntimeError('NVIDIA returned incomplete metadata')
    return title,(caption+'\n\n'+tags).strip()

def publish_reel(path, caption, token):
    started=graph('/'+PAGE_ID+'/video_reels',{'upload_phase':'start'},token)
    vid=started.get('video_id')
    if not vid: raise RuntimeError('Meta did not return video_id')
    url=started.get('upload_url') or ('https://rupload.facebook.com/video-upload/v27.0/'+str(vid))
    size=path.stat().st_size
    req=urllib.request.Request(url,data=path.read_bytes(),method='POST',headers={'Authorization':'OAuth '+token,'offset':'0','file_size':str(size),'Content-Type':'application/octet-stream'})
    try:
        with urllib.request.urlopen(req,timeout=600) as r:
            upload_body=r.read().decode('utf-8','replace')
            print('UPLOAD_HTTP_STATUS:',r.status)
            print('UPLOAD_RESPONSE:',upload_body[:1000])
    except urllib.error.HTTPError as e:
        detail=e.read().decode('utf-8','replace')[:2000]
        raise RuntimeError('Meta Reels upload HTTP %s: %s'%(e.code,detail))
    finished=graph('/'+PAGE_ID+'/video_reels',{'upload_phase':'finish','video_id':vid,'video_state':'PUBLISHED','description':caption},token)
    return vid,finished

def main():
    # The source artifact also contains intermediate/rendered clips. The original
    # workflow validates the 10 final deliverables in space_shorts_output/*.mp4.
    final_dir=pathlib.Path('source_artifact')/'space_shorts_output'
    if not final_dir.is_dir():
        raise RuntimeError('Expected final-video folder missing: %s. Nothing published.'%final_dir)
    files=sorted(p for p in final_dir.glob('*.mp4') if p.is_file())
    print('FINAL_VIDEO_FOLDER:',str(final_dir))
    print('FINAL_VIDEO_FILES_FOUND:',len(files))
    if len(files)!=10: raise RuntimeError('Expected exactly 10 final MP4 videos in %s; found %d. Nothing published.'%(final_dir,len(files)))
    if not NVIDIA_KEY: raise RuntimeError('NVIDIA_API_KEY missing')
    token=page_token() if PUBLISH else None
    report=[]
    for i,path in enumerate(files[:MAX_VIDEOS],1):
        topic=path.stem.replace('_',' ').replace('-',' ')
        print('VIDEO %d: %s'%(i,path.name))
        title,caption=seo(topic,path.name)
        print('SEO_TITLE:',title); print('SEO_CAPTION:',caption)
        item={'file':str(path),'topic':topic,'title':title,'caption':caption,'status':'DRY_RUN'}
        if PUBLISH:
            vid,result=publish_reel(path,caption,token)
            item.update({'status':'PUBLISHED','facebook_video_id':vid,'meta_result':result})
            print('PUBLISHED_VIDEO_ID:',vid); time.sleep(8)
        report.append(item)
    pathlib.Path('facebook_reels_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('REPORT_WRITTEN: facebook_reels_report.json')
    print('PUBLISH_MODE:',PUBLISH)

if __name__=='__main__':
    try: main()
    except Exception as e: print('FATAL:',str(e)); sys.exit(1)