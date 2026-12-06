import json
import os
import subprocess
import hashlib
from datetime import datetime
from pathlib import Path

import requests
from seo_engine import build_youtube_metadata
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
    if preset == "bachche_ka_bhi_hissa_2026":
        return {
            "topic": "बच्चे भी माता-पिता को खुशियाँ देते हैं",
            "headline": "बच्चे एहसानमंद हैं, या हम उनके भी ऋणी हैं?",
            "script": "आज मेरे बेटे का जन्मदिन है। ऐसे दिन अक्सर सुनने को मिलता है—माता-पिता ने बच्चों को पाला, कितने कष्ट उठाए, कितने त्याग किए। लेकिन एक सवाल है: क्या बच्चे ने कभी आवेदन दिया था कि मुझे जन्म दीजिए, फिर मेरे पालन-पोषण का हिसाब मुझसे लीजिएगा? माता-पिता ने बच्चे को जीवन दिया, यह सच है। लेकिन उसी बच्चे ने भी तो उन्हें मुस्कुराने की वजह दी, उनके भीतर ममता-पितृत्व जगाया, घर को नई आवाज़ और नए अर्थ दिए। रातों की नींद माता-पिता ने खोई, तो बच्चे ने भी अपनी पूरी दुनिया उन्हीं दो चेहरों में खोजी। फिर त्याग का हिसाब सिर्फ एक तरफ क्यों? बच्चा कोई कर्ज़ नहीं, जिसे बड़ा होकर ब्याज समेत चुकाना हो। वह कोई निवेश नहीं, जिससे बुढ़ापे में लाभांश माँगा जाए। पालन-पोषण प्रेम है, सौदा नहीं। और जन्मदिन पर असली खुशी यह नहीं कि हमने एक बच्चा बड़ा किया—यह है कि उसके साथ हम भी इंसान के रूप में कुछ बड़े हुए।",
            "visual_scenes": [
                "Vertical 9:16 cinematic intimate documentary scene, tiny newborn baby's hand gently holding a parent's finger, warm natural window light, tender realistic Indian family atmosphere, shallow depth of field, no visible identifiable faces, no text",
                "Vertical 9:16 cinematic scene of a tired Indian parent sitting beside a sleeping toddler at night, soft bedside lamp, quiet loving expression, realistic home, respectful documentary photography, no recognizable faces, no text",
                "Vertical 9:16 joyful scene of a small child laughing while playing with both parents on the floor of a modest Indian home, candid natural movement, warm afternoon light, cinematic realism, faces non-identifiable, no text",
                "Vertical 9:16 symbolic cinematic close-up of a child's small shoes beside adult shoes at the doorway, morning sunlight and long shadows, visual metaphor for growing together, realistic documentary style, no text",
                "Vertical 9:16 cinematic birthday moment, a small cake with one candle, child and parents seen as soft silhouettes sharing a joyful moment, warm lights, intimate Indian home, no readable writing, no logos"
            ]
        }
    if preset == "mangalsutra_rupee_india_2026":
        return {
            "topic": "मंगलसूत्र, सोने की महँगाई और रुपये की कीमत",
            "headline": "मंगलसूत्र की चिंता, सोना इतना महँगा क्यों? | रुपया और सरकार",
            "script": "जब किसी राजनीतिक भाषण में मंगलसूत्र का नाम आता है, तो सवाल सिर्फ यह नहीं होना चाहिए कि कौन किसका गहना छीनेगा। असली सवाल यह भी है कि आम भारतीय परिवार के लिए सोना खरीदना और अपनी बचत को सुरक्षित रखना कितना आसान हुआ है। भारत में सोने का घरेलू भाव तीन मुख्य बातों से प्रभावित होता है—अंतरराष्ट्रीय बाजार में सोने की डॉलर कीमत, डॉलर के मुकाबले रुपये की विनिमय दर और सरकार के आयात शुल्क। रिज़र्व बैंक के आँकड़ों के मुताबिक मुंबई में सोने का औसत भाव 2014-15 में करीब सत्ताईस हजार चार सौ पंद्रह रुपये प्रति दस ग्राम था। 2024-25 में यह लगभग पचहत्तर हजार आठ सौ बयालीस रुपये हो गया। यह पूरी बढ़ोतरी सरकार के कारण नहीं है; वैश्विक बाजार में सोने की कीमत भी बढ़ी। लेकिन सरकार की नीतियों का हिस्सा जरूर है। 2019 में सोने पर आयात शुल्क दस प्रतिशत से बढ़ाकर साढ़े बारह प्रतिशत किया गया। जुलाई 2024 में इसे पंद्रह प्रतिशत से घटाकर छह प्रतिशत किया गया। अब रुपये की बात। संसद में दिए गए RBI आधारित आँकड़ों के अनुसार, 2014 के अंत में एक डॉलर करीब तिरसठ रुपये तैंतीस पैसे का था, जबकि 2025 के अंत में करीब नवासी रुपये बानवे पैसे का। इसका अर्थ है कि अंतरराष्ट्रीय बाजार से वही डॉलर वाला सोना खरीदने के लिए भारत को ज्यादा रुपये खर्च करने पड़ते हैं। सरकार अकेले डॉलर-रुपये की दर तय नहीं करती, लेकिन निर्यात, आयात पर निर्भरता, महँगाई, उत्पादकता और आर्थिक भरोसे को मजबूत करने की जिम्मेदारी से बच भी नहीं सकती। इसलिए मंगलसूत्र की चिंता का पूरा हिसाब केवल भाषण से नहीं होगा। देखना होगा कि आम परिवार की आमदनी, बचत और सोना खरीदने की क्षमता का क्या हुआ। सवाल किसी पार्टी का नहीं—आम भारतीय परिवार की आर्थिक सुरक्षा का है।",
            "source": "https://rbidocs.rbi.org.in/rdocs/Publications/PDFs/0HANDBOOK2017C9CF31D4B78241C9843272E441CD7010.PDF | https://www.rbi.org.in/scripts/PublicationsView.aspx?id=23860 | https://sansad.in/getFile/lsapps/loksabhaquestions/annex/187/AU3789_jfVKF5.pdf | https://www.indiabudget.gov.in/budget2024-25%28I%29/doc/bspeech/bs201920.pdf | https://static.pib.gov.in/WriteReadData/specificdocs/documents/2024/jul/doc2024723352501.pdf",
            "visual_scenes": [
                "Vertical 9:16 cinematic macro shot of a traditional Indian mangalsutra and gold bangles in a small-town Indian jewellery shop, warm realistic lighting, authentic Indian setting, no readable price labels, no logos",
                "Vertical 9:16 documentary scene of an ordinary Indian middle-class family discussing household savings at home, a small jewellery box on the table, natural expressions, respectful realistic photography, no text",
                "Vertical 9:16 cinematic close-up of Indian rupee notes, a US dollar note and a calculator on a modest Indian household desk, visual metaphor for exchange rates, shallow depth of field, no legible serial numbers or text",
                "Vertical 9:16 cinematic documentary view of an Indian commercial port with cargo containers and customs inspection, symbolic gold import supply chain, realistic Indian atmosphere, no logos, no readable text",
                "Vertical 9:16 documentary scene of an Indian woman comparing a simple gold chain at a neighbourhood jewellery counter, family budget notebook in foreground, natural light, realistic everyday Indian setting, no brand names, no readable text"
            ]
        }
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
            "script": "आखिर भारत के लोकतंत्र के साथ हो क्या रहा है? देश में महंगाई, बेरोजगारी और किसानों के सवाल अपनी जगह हैं, लेकिन अब सवाल है देश के राजनीतिक नक्शे का! मोदी सरकार परिसीमन के जरिए संसद की सीटों का गणित बदल रही है। दुनिया के बड़े अखबार भी सवाल उठा रहे हैं—क्या इस प्रक्रिया से सत्ताधारी दल को लंबे समय का राजनीतिक फायदा मिल सकता है? दक्षिण भारत की चिंता रही है कि जनसंख्या नियंत्रित करने के बाद कहीं उसे राजनीतिक प्रतिनिधित्व में नुकसान न उठाना पड़े। सरकार का कहना है कि हर राज्य की सीटें 50 प्रतिशत बढ़ेंगी और राज्यों का मौजूदा अनुपात 2051 तक बना रहेगा। लेकिन निर्वाचन क्षेत्रों की सीमाएं कौन तय करेगा, और कितनी पारदर्शिता से? सबसे बड़ा सवाल—जिस सरकार को चुनाव लड़ना है, उसी के कार्यकाल में चुनावी नक्शा बदलने की प्रक्रिया पर जनता आंख बंद करके भरोसा क्यों करे? सुनिए सरकार! देश आपका हो सकता है, सत्ता आपके पास हो सकती है, बहुमत आपका हो सकता है... लेकिन भारत का लोकतंत्र आपकी निजी संपत्ति नहीं है! परिसीमन चाहिए तो निष्पक्षता की गारंटी दीजिए। देश को नया चुनावी नक्शा नहीं, न्यायपूर्ण लोकतंत्र चाहिए!",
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
    """Generate narration using Saurabh's supplied recording as the F5-TTS voice reference."""
    reference_source = Path(os.getenv("F5_REFERENCE_AUDIO", str(ROOT / "aavaj.mp3"))).expanduser()
    required = os.getenv("F5_TTS_REQUIRED", "true").strip().lower() in {"1", "true", "yes", "on"}
    f5_enabled = os.getenv("F5_TTS_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}

    if not f5_enabled:
        if required:
            raise RuntimeError("F5-TTS is required for Saurabh's voice; F5_TTS_ENABLED cannot be false.")
    elif not reference_source.is_file():
        raise FileNotFoundError(
            f"Required Saurabh voice reference was not found: {reference_source}. "
            "Keep aavaj.mp3 in the repository root or set F5_REFERENCE_AUDIO."
        )
    else:
        try:
            reference_seconds = max(6, min(20, int(os.getenv("F5_REFERENCE_SECONDS", "15"))))
            reference_audio = OUT / "saurabh_reference_24k.wav"
            subprocess.run([
                "ffmpeg", "-y", "-i", str(reference_source), "-t", str(reference_seconds),
                "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference_audio)
            ], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)

            # F5-TTS needs the exact spoken words paired with the reference waveform.
            # Transcribe the supplied clip itself; never substitute a synthetic Piper sample.
            from faster_whisper import WhisperModel
            whisper_model = WhisperModel(
                os.getenv("F5_REFERENCE_WHISPER_MODEL", "base"),
                device="cpu", compute_type="int8"
            )
            segments, _ = whisper_model.transcribe(
                str(reference_audio), language="hi", beam_size=5, vad_filter=True
            )
            reference_text = " ".join(segment.text.strip() for segment in segments).strip()
            if len(reference_text) < 8:
                raise RuntimeError(
                    "Whisper could not recover enough Hindi speech from aavaj.mp3 "
                    "to condition F5-TTS. No synthetic voice fallback will be used."
                )

            from f5_tts_adapter import synthesize_hindi
            synthesize_hindi(
                fact["script"], AUDIO, reference_audio, reference_text, OUT / "f5_tts"
            )
            print(
                "Hindi narration generated with Saurabh's supplied reference voice "
                f"(Whisper transcript: {reference_text[:180]})."
            )
            return
        except Exception as exc:
            if required:
                raise RuntimeError(
                    "Saurabh-voice F5-TTS generation failed; stopping rather than "
                    f"publishing with a different voice. Cause: {exc}"
                ) from exc
            print(f"F5-TTS unavailable; using Piper fallback because it was explicitly allowed: {exc}")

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
    if audio_duration < 55.0:
        # Slow the narration slightly when needed so the Short never falls below 55 seconds.
        factor = max(0.5, audio_duration / 56.0)
        slowed = OUT / "voice_55s.wav"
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
    if final_duration < 55.0:
        raise RuntimeError(
            f"Audio is only {final_duration:.1f}s after timing adjustment; "
            "refusing to publish a Short below 55 seconds."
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
    print("Finished: 55-second minimum licensed-image documentary Short with Hindi narration and burned-in captions.")

def youtube_client():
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
    scopes = token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"]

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
    optimized_snippet = build_youtube_metadata(fact, asset_credits)
    body = {
        "snippet": optimized_snippet,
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

def main():
    if os.getenv("CHECK_CONNECTION_ONLY", "").lower() == "true":
        youtube_client()
        print("YouTube OAuth connection check passed. No video was generated or uploaded.")
        return

    fact = choose_fact()
    print("Today's topic:", fact["topic"])
    comfyui_ltx_enabled = os.getenv("COMFYUI_LTX_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    if os.getenv("CINEMATIC_GPU", "").lower() == "true" and not comfyui_ltx_enabled:
        generate_cinematic_scenes(fact, OUT / "ai_scenes")
    if comfyui_ltx_enabled:
        from image_character_pipeline import generate_image_first_assets
        from comfyui_ltx_adapter import generate_i2v_clips
        print("Stage 1/3: generating character reference sheet and scene images.")
        scene_images = generate_image_first_assets(fact, OUT)
        print("Stage 2/3: animating scene images through ComfyUI/LTX-2.5.")
        generate_i2v_clips(scene_images, fact.get("visual_scenes", []), OUT / "ai_scenes")
    print("Stage 3/3: generating Hindi narration with the required F5-TTS voice reference.")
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
