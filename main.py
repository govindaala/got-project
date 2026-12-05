import json
import os
import subprocess
import hashlib
from datetime import datetime
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from documentary_video import render_documentary
from cinematic_gpu import generate_cinematic_scenes
from presenter_engine import render_talking_presenter
from hardware import ffmpeg_encoder_args, ffmpeg_video_encoder, log_hardware_plan

ROOT = Path(__file__).parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
VIDEO = OUT / "daily-facts-short.mp4"
AUDIO = OUT / "voice.wav"
POSTER = OUT / "poster.jpg"
MODEL_DIR = OUT / "voice"
MODEL_DIR.mkdir(exist_ok=True)

def require_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing GitHub Secret: {name}")
    return value


def choose_fact():
    preset = os.getenv("CONTENT_PRESET", "").strip()
    if preset == "daily_news":
        from news_engine import build_daily_news
        return build_daily_news()
    if preset == "cross_voting_2026":
        return {
            "topic": "परिसीमन वोटिंग: विरोध, क्रॉस-वोटिंग और रिकॉर्ड का सवाल",
            "headline": "सदन में विरोध, वोटिंग में समर्थन? 10 सांसदों का मामला",
            "script": "संसद में परिसीमन बिल पर भाषणों में विरोध था, कुछ सांसदों ने बिल की प्रतियां भी फाड़ीं। लेकिन वोटिंग के रिकॉर्ड ने अलग कहानी दिखाई। लोकसभा में संविधान संशोधन विधेयक 363 वोट पक्ष में और 166 विरोध में पारित हुआ। लोकसभा रिकॉर्ड और मीडिया रिपोर्टों के मुताबिक विपक्षी दलों तथा निर्दलीय सदस्यों के दस नाम पक्ष में वोट करने वालों में आए। RJD के मीसा भारती, अभय कुमार सिन्हा और सुरेंद्र प्रसाद यादव। TMC के कीर्ति आज़ाद। AAP के मलविंदर सिंह कंग। और निर्दलीय पप्पू यादव, इंजीनियर राशिद, मोहम्मद हनीफा, सरबजीत सिंह खालसा तथा उमेशभाई पटेल। इनमें कुछ नामों ने अपने वोट की रिकॉर्डिंग पर सवाल उठाए। मीसा भारती ने पहले पक्ष में वोट देने से इनकार किया था; बाद में लोकसभा रिकॉर्ड सामने आया। कीर्ति आज़ाद ने कहा कि उन्होंने अपने विवेक से महिला आरक्षण के समर्थन में वोट दिया। AAP ने मलविंदर कंग पर पार्टी व्हिप तोड़ने का आरोप लगाकर कार्रवाई की। लेकिन चंद्रशेखर आज़ाद को क्रॉस-वोटर बताना गलत है। उनका कहना है कि उन्होंने बिल के खिलाफ वोट किया, मगर तीन डिवीज़न में उनका वोट रिकॉर्ड नहीं हुआ। उन्होंने लोकसभा अध्यक्ष से जांच मांगी। पप्पू यादव ने भी अपने वोट की रिकॉर्डिंग पर आपत्ति जताई। और JD(U) सांसदों के बारे में जो दावे घूम रहे हैं, उनकी पुष्टि इन उपलब्ध वोटिंग सूचियों से नहीं होती। सवाल सीधा है—सांसद सदन में क्या कहते हैं, वोट किस तरफ दर्ज होता है, और अगर रिकॉर्ड गलत है तो उसकी जवाबदेही किसकी है? लोकतंत्र में आरोप नहीं, सार्वजनिक रिकॉर्ड और निष्पक्ष जांच जरूरी है।",
            "source": "https://www.indiatoday.in/india/story/delimitation-bill-opposition-mps-cross-vote-rjd-misa-bharti-pappu-yadav-3052141-2026-12-02 | https://www.hindustantimes.com/india-news/rjd-aap-tmc-delimitation-bill-cross-voting-parliament-india-bloc-101796239471488.html | https://m.thewire.in/article/politics/unwell-halted-plane-not-recorded-the-cross-voters-and-absentees-from-the-delimitation-bill/amp | https://indianexpress.com/article/cities/lucknow/my-vote-on-delimitation-not-recorded-chandra-shekhar-aazad-writes-to-lok-sabha-speaker-seeks-probe-10988884/",
            "visual_scenes": [
                "Vertical 9:16 Indian Parliament Lok Sabha chamber during a heated constitutional debate, wide-angle documentary photograph, authentic Indian legislative interior",
                "Vertical 9:16 close-up of printed parliamentary voting division list and a hand highlighting names with a red pencil, official paper document, editorial documentary still",
                "Vertical 9:16 Indian political leaders speaking at Parliament microphones, generic press scrum and camera flashes, realistic news documentary photography, avoid fabricated identifiable faces",
                "Vertical 9:16 close-up of a formal letter addressed to Lok Sabha Speaker on a wooden desk beside Indian Constitution, pen and official parliamentary papers, documentary photograph"
            ]
        }
    if preset == "delimitation_critical_2026":
        return {
            "topic": "परिसीमन: लोकतंत्र किसकी निजी संपत्ति?",
            "headline": "भारत का लोकतंत्र किसकी निजी संपत्ति?",
            "script": "आखिर भारत के लोकतंत्र के साथ हो क्या रहा है? महंगाई, बेरोजगारी और किसानों के सवालों के बीच अब देश के राजनीतिक नक्शे पर बहस तेज है। मुद्दा है परिसीमन—यानी लोकसभा और विधानसभा क्षेत्रों की सीमाओं तथा प्रतिनिधित्व का पुनर्निर्धारण। सरकार इसे संसद का विस्तार और महिला आरक्षण लागू करने की दिशा में जरूरी कदम बताती है। प्रस्ताव में राज्यों की सीटें पचास प्रतिशत बढ़ाने और राज्यों के बीच मौजूदा अनुपात को 2051 तक बनाए रखने की बात कही गई है। लेकिन सवाल सिर्फ सीटें बढ़ने का नहीं है। सवाल है कि नई सीमाएं कैसे तय होंगी, किस आधार पर तय होंगी और पूरी प्रक्रिया कितनी पारदर्शी होगी? दक्षिण भारत के कई राज्यों की चिंता है कि उन्होंने जनसंख्या नियंत्रण में बेहतर काम किया, तो कहीं उन्हें भविष्य में राजनीतिक प्रतिनिधित्व के मामले में नुकसान न उठाना पड़े। दूसरी ओर, अधिक आबादी वाले राज्यों की हिस्सेदारी और प्रतिनिधित्व का सवाल भी वास्तविक है। इसीलिए परिसीमन को केवल उत्तर बनाम दक्षिण की लड़ाई बनाकर नहीं देखा जा सकता। यह संघवाद, समान प्रतिनिधित्व और हर नागरिक के वोट के मूल्य से जुड़ा प्रश्न है। सरकार कहती है कि राज्यों का अनुपात सुरक्षित रहेगा। तो फिर जनता के सामने पूरा फार्मूला, आंकड़े और स्वतंत्र जांच की व्यवस्था साफ-साफ क्यों न रखी जाए? निर्वाचन क्षेत्रों की सीमाएं तय करने वाली प्रक्रिया पर सभी दलों, राज्यों और नागरिकों का भरोसा जरूरी है। क्या आपत्तियां दर्ज होंगी? क्या सुनवाई होगी? क्या आंकड़े सार्वजनिक होंगे? और क्या अंतिम फैसले पर निष्पक्ष निगरानी होगी? लोकतंत्र में बहुमत सरकार चलाने का अधिकार देता है, लेकिन चुनावी नियमों को मनमाने ढंग से बदलने का अधिकार नहीं। सुनिए सरकार—देश आपका हो सकता है, सत्ता आपके पास हो सकती है, बहुमत आपका हो सकता है; लेकिन भारत का लोकतंत्र आपकी निजी संपत्ति नहीं है। परिसीमन चाहिए तो निष्पक्षता की गारंटी दीजिए। देश को सिर्फ बड़ा संसद भवन नहीं, भरोसेमंद और न्यायपूर्ण प्रतिनिधित्व चाहिए!",
            "source": "https://www.reuters.com/world/india/indias-parliament-approves-landmark-bill-expand-legislatures-2026-12-03/ | https://apnews.com/article/8cc0a99f68b8a9b778668dc35bf1d019 | https://www.channelnewsasia.com/asia/india-delimitation-bill-lok-sabha-expanded-parliament-analysts-6599116 | https://www.theguardian.com/commentisfree/2025/mar/09/the-guardian-view-on-modi-redrawing-indias-electoral-map-deepening-a-dangerous-north-south-divide",
            "visual_scenes": [
                "Vertical 9:16 animated editorial documentary scene of India's Parliament building under a dramatic cloudy sky, Indian flag moving in the wind, slow camera push-in, serious news documentary lighting, no party symbols, no readable text",
                "Vertical 9:16 animated editorial infographic showing a map of India and parliamentary seat blocks being rearranged, a neutral balance scale in foreground, slow cinematic movement, no state labels, no party colors, no readable text",
                "Vertical 9:16 animated editorial scene contrasting generic northern and southern Indian state assembly buildings with citizens watching a large constitutional map, visual theme of federal balance and equal representation, no recognizable politicians, no party symbols",
                "Vertical 9:16 animated editorial scene of the Constitution of India on a judicial desk, scales of justice and a transparent electoral boundary map in background, slow camera movement, dramatic but credible documentary style, no readable text"
            ]
        }
    if preset == "delimitation_sc_review_2026":
        return {
            "topic": "परिसीमन: विपक्ष के संवैधानिक और न्यायिक रास्ते",
            "script": "परिसीमन से जुड़े संविधान संशोधन को चुनौती देने के दो बड़े रास्ते हैं। पहला, अनुच्छेद 368 की प्रक्रिया—क्या जरूरी विशेष बहुमत और कम-से-कम चौदह राज्यों की मंजूरी पूरी हुई? दूसरा, मूल ढांचे की कसौटी—क्या बदलाव संघवाद या लोकतांत्रिक प्रतिनिधित्व को नुकसान पहुंचाता है? लागू होने के बाद प्रभावित पक्ष अनुच्छेद 32 के तहत सुप्रीम कोर्ट या 226 के तहत हाईकोर्ट जा सकते हैं। सरकार का पक्ष होगा कि समान पचास प्रतिशत सीट वृद्धि राज्यों का अनुपात बनाए रखती है। अदालत में याचिका दाखिल होने से कानून अपने-आप नहीं रुकता; रोक या रद्द करने के लिए न्यायिक आदेश चाहिए।",
            "headline": "परिसीमन: सुप्रीम कोर्ट में चुनौती कैसे?",
            "source": "https://prsindia.org/billtrack/the-constitution-132nd-amendment-bill-2026 | https://api.sci.gov.in/supremecourt/2017/18297/18297_2017_Judgement_17-Aug-2017.pdf | https://api.sci.gov.in/supremecourt/2019/4763/4763_2019_3_1501_49504_Judgement_11-Jan-2024.pdf",
            "visual_scenes": [
                "Vertical 9:16 cinematic documentary shot of India's Supreme Court building in New Delhi, slow smooth camera push-in, realistic stone architecture, dignified legal documentary lighting, no readable text, no logos",
                "Vertical 9:16 cinematic 3D visualization of the Indian Constitution book on a dark wooden judicial desk, balanced scales of justice in background, camera glides slowly, realistic paper and brass details, no readable text, no logos",
                "Vertical 9:16 cinematic documentary scene of a constitutional courtroom with judges seen only from behind as non-identifiable silhouettes, lawyers presenting arguments, slow lateral camera movement, respectful neutral tone, no recognizable people, no readable text"
            ]
        }
    if preset == "delimitation_2026":
        return {
            "topic": "परिसीमन 2026: संसद से मंजूरी, अब राज्यों की बारी",
            "script": "भारत में परिसीमन पर बड़ा फैसला हुआ है। लोकसभा के बाद 3 दिसंबर 2026 को राज्यसभा ने भी तीनों संबंधित विधेयक पारित कर दिए। लेकिन ध्यान रहे, संसद से पारित होना और कानून लागू होना अलग बातें हैं। संविधान संशोधन को लागू होने से पहले कम-से-कम चौदह राज्यों की विधानसभाओं की मंजूरी और राष्ट्रपति की स्वीकृति चाहिए। प्रस्ताव क्या है? पहली परिसीमन प्रक्रिया में हर राज्य और केंद्रशासित प्रदेश की लोकसभा तथा विधानसभा सीटें मौजूदा संख्या से पचास प्रतिशत बढ़ेंगी। लोकसभा की अधिकतम क्षमता आठ सौ पचास तक की जाएगी। सबसे अहम विवाद यह है कि राज्यों के बीच लोकसभा सीटों का मौजूदा अनुपात 2051 तक बनाए रखने का प्रस्ताव है। यानी आबादी तेजी से बढ़ाने वाले राज्यों को जनसंख्या के अनुपात में उतनी अतिरिक्त हिस्सेदारी नहीं मिलेगी। PRS के अनुमान में मध्य प्रदेश की सीटें 29 से 44 होंगी, जबकि 2027 की अनुमानित आबादी के अनुपात में 51 हो सकती थीं। बिहार के लिए तुलना 60 बनाम 75 और तमिलनाडु के लिए 59 बनाम 43 है। ये अनुमान हैं, अंतिम सीट आवंटन नहीं। सरकार इसे राज्यों के बीच संतुलन और महिला आरक्षण लागू करने का रास्ता बताती है। विरोधियों की चिंता है—एक वोट का मूल्य, संघवाद और राज्यों का प्रतिनिधित्व। महिलाओं के लिए एक-तिहाई आरक्षण पहली नई परिसीमन प्रक्रिया के बाद लागू करने का प्रस्ताव है। अब असली परीक्षा राज्यों की मंजूरी और आगे की परिसीमन प्रक्रिया है।",
            "headline": "परिसीमन: किस राज्य को कितना फायदा?",
            "source": "https://prsindia.org/billtrack/the-constitution-132nd-amendment-bill-2026 | https://indianexpress.com/article/india/delimitation-women-quota-bill-clears-parliament-goes-to-states-10990353/",
            "visual_scenes": [
                "Vertical 9:16 cinematic documentary shot of the Indian Parliament building at golden hour, national flag moving gently, smooth camera push-in, dramatic but factual news-documentary lighting, no readable text, no party symbols",
                "Vertical 9:16 polished 3D infographic animation of an India map with state boundaries, parliamentary seat icons expanding by fifty percent uniformly, clean broadcast graphics, subtle camera movement, no text or numerical labels",
                "Vertical 9:16 cinematic split-screen visual comparing northern and southern Indian state assemblies as generic non-identifiable silhouettes, balanced scale motif, neutral documentary style, no political party symbols",
                "Vertical 9:16 cinematic modern legislative chamber with diverse women representatives entering, then state assembly buildings and the Supreme Court of India as symbolic next steps, realistic documentary lighting, no recognizable people, no text"
            ]
        }
    facts = json.loads((ROOT / "facts.json").read_text(encoding="utf-8"))
    day = datetime.now().strftime("%Y-%m-%d")
    index = int(hashlib.sha256(day.encode()).hexdigest(), 16) % len(facts)
    return facts[index]


def make_voice(fact):
    model = MODEL_DIR / "hi_IN-pratham-medium.onnx"
    config = MODEL_DIR / "hi_IN-pratham-medium.onnx.json"
    base = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/hi/hi_IN/pratham/medium/"
    for path, name in [(model, "hi_IN-pratham-medium.onnx"), (config, "hi_IN-pratham-medium.onnx.json")]:
        if not path.exists():
            response = requests.get(base + name, timeout=180)
            response.raise_for_status()
            path.write_bytes(response.content)
    subprocess.run(
        ["python", "-m", "piper", "--model", str(model), "--config", str(config), "--output_file", str(AUDIO)],
        input=fact["script"], text=True, check=True
    )

def render_video(fact):
    log_hardware_plan()
    silent = OUT / "cartoon_silent.mp4"
    narration = AUDIO
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(AUDIO)
    ], capture_output=True, text=True, check=True)
    audio_duration = float(probe.stdout.strip())
    if audio_duration < 112.0:
        # Target an approximately two-minute explainer while preserving natural narration.
        factor = max(0.5, audio_duration / 116.0)
        slowed = OUT / "voice_116s.wav"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(AUDIO), "-filter:a", f"atempo={factor:.4f}",
            str(slowed)
        ], check=True)
        narration = slowed
    presenter_video = None
    if os.getenv("PRESENTER_ENABLED", "false").lower() == "true":
        presenter_video = render_talking_presenter(
            narration, OUT / "presenter", os.getenv("PRESENTER_IMAGE")
        )
    documentary = render_documentary(fact, narration, silent, OUT)
    if presenter_video:
        composite = OUT / "presenter_composite.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(silent), "-i", str(presenter_video),
            "-filter_complex",
            "[1:v]scale=400:-2,setsar=1[anchor];"
            "[0:v][anchor]overlay=x=W-w-36:y=H-h-230:shortest=1[v]",
            "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", str(composite)
        ], check=True)
        silent = composite
    print(
        f"Documentary render ready: {documentary['duration']:.1f}s, "
        f"{documentary.get('video_scenes', 0)} AI motion scenes, "
        f"{documentary['assets']} still assets, captions: {documentary['captions']}"
    )
    final_probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(narration)
    ], capture_output=True, text=True, check=True)
    final_duration = float(final_probe.stdout.strip())
    if final_duration < 105.0:
        raise RuntimeError(
            f"Audio is only {final_duration:.1f}s after timing adjustment; "
            "refusing to accept an under-length two-minute explainer."
        )
    encode_command = [
        "ffmpeg", "-y", "-i", str(silent), "-i", str(narration),
        "-vf", f"subtitles={OUT / 'captions.srt'}:fontsdir=/usr/share/fonts/truetype/noto:force_style='FontName=Noto Sans Devanagari,FontSize=18,Outline=3,Shadow=1,Alignment=2,MarginV=170',drawtext=fontfile=/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf:textfile={OUT / 'headline.txt'}:fontcolor=white:fontsize=52:box=1:boxcolor=black@0.55:boxborderw=18:x=(w-text_w)/2:y=70,scale=1080:1920:flags=lanczos,format=yuv420p",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        *ffmpeg_encoder_args(),
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        "-movflags", "+faststart", str(VIDEO)
    ]
    try:
        subprocess.run(encode_command, check=True)
    except subprocess.CalledProcessError:
        if ffmpeg_video_encoder() == "libx264":
            raise
        print("GPU video encoding failed; retrying the same render with CPU/libx264.")
        encode_command = [
            "ffmpeg", "-y", "-i", str(silent), "-i", str(narration),
            "-vf", f"subtitles={OUT / 'captions.srt'}:fontsdir=/usr/share/fonts/truetype/noto:force_style='FontName=Noto Sans Devanagari,FontSize=18,Outline=3,Shadow=1,Alignment=2,MarginV=170',drawtext=fontfile=/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf:textfile={OUT / 'headline.txt'}:fontcolor=white:fontsize=52:box=1:boxcolor=black@0.55:boxborderw=18:x=(w-text_w)/2:y=70,scale=1080:1920:flags=lanczos,format=yuv420p",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            *ffmpeg_encoder_args(force_cpu=True),
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            "-movflags", "+faststart", str(VIDEO)
        ]
        subprocess.run(encode_command, check=True)
    print(f"Finished: {final_duration:.1f}-second Hindi documentary with narration and burned-in captions.")

def youtube_client(required_scope=None):
    # OAuth Playground returns access_token; google-auth expects token.
    client_info = json.loads(require_env("YT_CLIENT_SECRETS_JSON"))
    token_raw = require_env("YT_TOKEN_JSON").strip()

    if "web" in client_info:
        client_info = client_info["web"]
    elif "installed" in client_info:
        client_info = client_info["installed"]

    # Accept either the full OAuth Playground token JSON or just the refresh token.
    try:
        token_info = json.loads(token_raw)
    except json.JSONDecodeError:
        token_info = {}

    if isinstance(token_info, dict):
        access_token = token_info.get("token") or token_info.get("access_token")
        refresh_token = token_info.get("refresh_token")
    else:
        access_token = None
        refresh_token = None

    if not refresh_token and token_raw and not token_raw.startswith("{"):
        refresh_token = token_raw

    if not refresh_token:
        raise RuntimeError("YT_TOKEN_JSON must contain a refresh_token or be the raw refresh token.")

    token_uri = token_info.get("token_uri") or client_info.get("token_uri") or "https://oauth2.googleapis.com/token"
    client_id = token_info.get("client_id") or client_info.get("client_id")
    client_secret = token_info.get("client_secret") or client_info.get("client_secret")
    scopes = [required_scope] if required_scope else (token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"])

    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri=token_uri,
        client_id=client_id,
        client_secret=client_secret,
        scopes=scopes,
    )
    # Refresh on each scheduled run so the short-lived Playground access token
    # never blocks a daily upload.
    creds.refresh(Request())
    if not creds.valid:
        raise RuntimeError("YouTube OAuth token invalid; regenerate YT_TOKEN_JSON.")
    return build("youtube", "v3", credentials=creds)

def upload(fact):
    youtube = youtube_client()
    today = datetime.now().strftime("%Y-%m-%d")
    credits_file = OUT / "ASSET_ATTRIBUTION.txt"
    asset_credits = (
        "\n\nVisual asset credits:\n" + credits_file.read_text(encoding="utf-8")
        if credits_file.exists() else ""
    )
    body = {
        "snippet": {
            "title": fact["headline"][:95] + " #Shorts",
            "description": (f'{fact["script"]}\n\nस्रोत: {fact["source"]}\n\n' + (("संपादकीय सत्यापन हेतु: " + " | ".join(fact.get("claims_to_verify", [])) + "\n\n") if fact.get("claims_to_verify") else "") + "#Shorts #IndiaNews #HindiNews" + asset_credits)[:5000],
            "categoryId": "27",
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload(str(VIDEO), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")
    print("Published:", "https://www.youtube.com/watch?v=" + response["id"])


def update_video_metadata():
    """Update metadata on an already-published video; never uploads or renders."""
    request = json.loads((ROOT / "metadata_request.json").read_text(encoding="utf-8"))
    video_id = request["video_id"]
    metadata = request["snippet"]
    if not video_id or not metadata.get("title") or not metadata.get("description"):
        raise RuntimeError("Metadata request must include video_id, title and description.")
    if len(metadata["title"]) > 100:
        raise RuntimeError(f"YouTube title is too long: {len(metadata['title'])} characters.")
    if len(metadata["description"]) > 5000:
        raise RuntimeError("YouTube description exceeds 5000 characters.")
    tags = metadata.get("tags", [])
    if sum(len(tag) for tag in tags) + max(0, len(tags) - 1) > 500:
        raise RuntimeError("Combined YouTube tags exceed the 500-character limit.")
    youtube = youtube_client(required_scope="https://www.googleapis.com/auth/youtube.force-ssl")
    current = youtube.videos().list(part="snippet", id=video_id).execute()
    if not current.get("items"):
        raise RuntimeError(f"YouTube video not found or not accessible: {video_id}")
    old = current["items"][0]["snippet"]
    body_snippet = {
        "title": metadata["title"],
        "description": metadata["description"],
        "categoryId": old.get("categoryId", "25"),
        "tags": tags,
        "defaultLanguage": "hi",
        "defaultAudioLanguage": "hi",
    }
    result = youtube.videos().update(
        part="snippet",
        body={"id": video_id, "snippet": body_snippet}
    ).execute()
    print("VIDEO_METADATA_UPDATED")
    print("Video URL: https://www.youtube.com/watch?v=" + video_id)
    print("Title:", result["snippet"]["title"])
    print("Description characters:", len(result["snippet"].get("description", "")))
    print("Tags:", ", ".join(result["snippet"].get("tags", [])))


def main():
    if os.getenv("UPDATE_VIDEO_METADATA", "").lower() == "true":
        update_video_metadata()
        return
    if os.getenv("CHECK_CONNECTION_ONLY", "").lower() == "true":
        youtube_client()
        print("YouTube OAuth connection check passed. No video was generated or uploaded.")
        return

    fact = choose_fact()
    if os.getenv("PUBLISH_EXISTING_VIDEO", "").lower() == "true":
        if not VIDEO.is_file() or VIDEO.stat().st_size < 1_000_000:
            raise RuntimeError(f"Existing video artifact is missing or too small: {VIDEO}")
        print(f"Publishing previously rendered video: {VIDEO} ({VIDEO.stat().st_size} bytes)")
        upload(fact)
        return
    print("Today's topic:", fact["topic"])
    if os.getenv("CINEMATIC_GPU", "").lower() == "true":
        generate_cinematic_scenes(fact, OUT / "ai_scenes")
    make_voice(fact)
    render_video(fact)
    if os.getenv("PREVIEW_ONLY", "").lower() == "true":
        print(f"PREVIEW READY: {VIDEO}")
        print("Upload skipped. Inspect the output artifact before choosing publish.")
        return
    upload(fact)

if __name__ == "__main__":
    main()

# One-time publication trigger for the constitutional-review explainer Short.

# One-time publication trigger for corrected constitutional-review Short.
