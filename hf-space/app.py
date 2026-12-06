import subprocess, tempfile, traceback
from pathlib import Path
import requests
import gradio as gr
import spaces

TITLE = "बच्चे एहसानमंद हैं, या हम उनके भी ऋणी हैं?"
DEFAULT_TEXT = """आज मेरे बेटे का जन्मदिन है। ऐसे दिन अक्सर सुनने को मिलता है—माता-पिता ने बच्चों को पाला, कितने कष्ट उठाए, कितने त्याग किए। लेकिन एक सवाल है: क्या बच्चे ने कभी आवेदन दिया था कि मुझे जन्म दीजिए, फिर मेरे पालन-पोषण का हिसाब मुझसे लीजिएगा? माता-पिता ने बच्चे को जीवन दिया, यह सच है। लेकिन उसी बच्चे ने भी तो उन्हें मुस्कुराने की वजह दी, उनके भीतर ममता-पितृत्व जगाया, घर को नई आवाज़ और नए अर्थ दिए। रातों की नींद माता-पिता ने खोई, तो बच्चे ने भी अपनी पूरी दुनिया उन्हीं दो चेहरों में खोजी। फिर त्याग का हिसाब सिर्फ एक तरफ क्यों? बच्चा कोई कर्ज़ नहीं, जिसे बड़ा होकर ब्याज समेत चुकाना हो। वह कोई निवेश नहीं, जिससे बुढ़ापे में लाभांश माँगा जाए। पालन-पोषण प्रेम है, सौदा नहीं। और जन्मदिन पर असली खुशी यह नहीं कि हमने एक बच्चा बड़ा किया—यह है कि उसके साथ हम भी इंसान के रूप में कुछ बड़े हुए।"""

@spaces.GPU(duration=300)
def synthesize_on_gpu(text, ref_wav, ref_text, work_dir):
    from f5_tts_adapter import synthesize_hindi
    work = Path(work_dir)
    wav = work / "narration.wav"
    synthesize_hindi(text, wav, ref_wav, ref_text, work / "f5")
    mp3 = work / "Govind_Hindi_Voice.mp3"
    subprocess.run(["ffmpeg","-y","-i",str(wav),"-vn","-codec:a","libmp3lame","-b:a","192k","-ar","24000","-ac","1",str(mp3)],check=True,capture_output=True,text=True)
    if not mp3.exists() or mp3.stat().st_size < 10000:
        raise RuntimeError("MP3 validation failed.")
    return str(mp3)

def make_audio(text):
    logs = []
    def log(s): logs.append(s)
    try:
        if not text.strip():
            raise ValueError("कृपया हिंदी लेख भरें।")
        work = Path(tempfile.mkdtemp(prefix="hf_hindi_tts_"))
        log("1/4 मूल आवाज़ aavaj.mp3 डाउनलोड हो रही है…")
        ref_mp3 = work / "aavaj.mp3"
        url = "https://raw.githubusercontent.com/govindaala/got-project/main/aavaj.mp3"
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        ref_mp3.write_bytes(response.content)
        if ref_mp3.stat().st_size < 10000:
            raise RuntimeError("GitHub से मिली aavaj.mp3 फ़ाइल खाली/अधूरी है।")
        log(f"मूल आवाज़ प्राप्त: {ref_mp3.stat().st_size:,} bytes")

        log("2/4 मूल आवाज़ का 15 सेकंड संदर्भ तैयार…")
        ref_wav = work / "aavaj_reference_24k.wav"
        subprocess.run(["ffmpeg","-y","-i",str(ref_mp3),"-t","15","-vn","-ac","1","-ar","24000","-c:a","pcm_s16le",str(ref_wav)],check=True,capture_output=True,text=True)

        log("3/4 मूल आवाज़ का हिंदी transcript (CPU) तैयार…")
        from faster_whisper import WhisperModel
        whisper = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = whisper.transcribe(str(ref_wav), language="hi", beam_size=5, vad_filter=True)
        ref_text = " ".join(s.text.strip() for s in segments).strip()
        del whisper
        if len(ref_text) < 8:
            raise RuntimeError("aavaj.mp3 से पर्याप्त हिंदी transcript नहीं मिला।")

        log("4/4 Hugging Face ZeroGPU पर F5-Hindi आवाज़ बनाई जा रही है…")
        mp3 = synthesize_on_gpu(text, str(ref_wav), ref_text, str(work))
        log(f"तैयार: {Path(mp3).stat().st_size:,} bytes")
        log("मॉडल: SPRINGLab/F5-Hindi-24KHz | आउटपुट: MP3 192 kbps")
        return mp3, "\n".join(logs)
    except Exception as e:
        logs.append("ERROR: " + str(e))
        logs.append(traceback.format_exc()[-4000:])
        return None, "\n".join(logs)

with gr.Blocks(title="Govind Hindi Voice Generator") as demo:
    gr.Markdown("# हिंदी ऑडियो जनरेटर — Govind की आवाज़\nHugging Face ZeroGPU | F5-Hindi | MP3 डाउनलोड")
    article = gr.Textbox(label="लेख / narration", value=DEFAULT_TEXT, lines=12)
    run = gr.Button("GPU से MP3 बनाएं", variant="primary")
    file = gr.File(label="तैयार MP3 — डाउनलोड करें")
    logs = gr.Textbox(label="जनरेशन लॉग", lines=12, interactive=False)
    run.click(make_audio, inputs=article, outputs=[file, logs], api_name="generate_audio")

demo.queue(default_concurrency_limit=1)
demo.launch()
