# IndicF5 Kaggle Smoke Test — तकनीकी सीख, fixes और production hand-off

**Repository:** `govindaala/got-project`  
**Working branch:** `feature/hindi-farmer-insurance-roundtable`  
**Smoke-test notebook:** `notebooks/indicf5_kaggle_smoke_test.ipynb`  
**Smoke-test workflow:** `.github/workflows/indicf5-kaggle-smoke-test.yml`  
**Production discussion workflow:** `.github/workflows/hindi-podcast-discussion-artifact.yml`  
**Production Kaggle notebook:** `notebooks/hindi_farmer_roundtable_f5_production.ipynb`

> यह दस्तावेज़ smoke-test में लागू किए गए fixes और repository में मौजूद production pipeline के hand-off को दर्ज करता है। उपयोगकर्ता ने 16 दिसंबर 2026 को smoke test PASS होने की पुष्टि की। किसी सफल run का ID यहां नहीं जोड़ा गया है, क्योंकि इस दस्तावेज़ को लिखते समय उसकी स्वतंत्र run-ID पुष्टि उपलब्ध नहीं थी।

---

## 1. Smoke test का उद्देश्य और क्या सिद्ध हुआ

अलग Kaggle notebook में IndicF5 model को load करके एक Hindi sentence से WAV बनाना था। इससे यह जाँचना था कि:
- Kaggle GPU/CUDA उपलब्ध है।
- Python environment में IndicF5 और उसके runtime dependencies import हो सकते हैं।
- Hugging Face account/token से gated model `ai4bharat/IndicF5` डाउनलोड हो सकता है।
- Reference WAV पढ़ा जा सकता है और reference transcript उपलब्ध है।
- Model inference चलता है और output WAV सही PCM/audio range में लिखा जा सकता है।

Smoke test **एक छोटा एक-वाक्य audio test** है। यह पूरे multi-turn podcast, दोनों speakers की voice consistency, long-duration audio या final video synchronization की end-to-end approval नहीं है। उन चीजों की पुष्टि production workflow के output को सुनकर/देखकर करनी होगी।

## 2. वर्तमान smoke-test architecture

1. GitHub Actions branch `feature/hindi-farmer-insurance-roundtable` से checkout करता है।
2. Kaggle API credentials से Kaggle access verify होता है।
3. GitHub Environment `YT_TOKEN_ID` का secret `HUGGING_TOKEN` workflow में `HF_TOKEN` के रूप में लिया जाता है।
4. HF token को अस्थायी रूप से private Kaggle dataset `<KAGGLE_USERNAME>/got-indicf5-hf-token-private` में publish/update किया जाता है। Token को notebook source या logs में print नहीं करना है।
5. Kaggle private kernel `<KAGGLE_USERNAME>/got-indicf5-isolated-python-3-10-gpu-smoke-test` GPU और Internet के साथ चलाया जाता है।
6. Notebook reference dataset `<KAGGLE_USERNAME>/got-hindi-farmer-roundtable-input` से `voice_samples/gemini_reference.wav` खोजती है।
7. Output `/kaggle/working/indicf5_smoke_test/hindi_test_out.wav` और logs GitHub Actions artifact में वापस आते हैं।

Kaggle credentials:
- `KAGGLE_USERNAME`
- `KAGGLE_KEY1`

Hugging Face:
- GitHub Environment secret: `HUGGING_TOKEN`
- Workflow runtime variable: `HF_TOKEN`
- Private Kaggle dataset में token file: `hf_token.txt`

**किसी भी token को notebook, documentation, commit या log में paste/print नहीं करना है।**

## 3. Kaggle isolated Python environment

Smoke-test notebook अलग Python environment बनाती है ताकि Kaggle base environment से package conflicts कम हों:

- Python: isolated CPython 3.10; पहले logs में Python 3.10.22 दिखा।
- Virtual environment: `/opt/indicf5-py310`
- GPU: Kaggle Tesla T4; notebook में CUDA tensor operation भी जाँची जाती है।
- Package manager: `uv`
- Matplotlib backend: `Agg` (headless isolated process के लिए)।
- HF cache: `/kaggle/working/indicf5_smoke_test/hf_cache`

Notebook में install declarations:
- CUDA wheel index: PyTorch cu121 index
- `torch==2.2.0`
- `torchaudio==2.2.0`
- `numpy==1.26.4`
- `scipy==1.13.0`
- `transformers==4.49.0`
- `accelerate==0.33.0`
- `safetensors==0.4.3`
- `huggingface_hub==0.29.0`
- `soundfile==0.12.1`
- `pydub==0.25.1`
- `faster-whisper==1.1.1`
- `datasets==2.14.4`
- `pyarrow==14.0.2`
- साथ में IndicF5 runtime dependencies: `cached_path`, `ema_pytorch`, `hydra-core`, `jieba`, `librosa`, `matplotlib`, `pypinyin`, `tomli`, `torchdiffeq`, `tqdm`, `transformers_str`।

**Version note:** ऊपर package install pins हैं। पुराने execution logs में Torch का runtime version `2.14.1+cu130` भी report हुआ था, इसलिए केवल install command देखकर runtime version न मानें। हर नए Kaggle run में log से वास्तविक `torch.__version__`, `torch.version.cuda`, NumPy version और GPU जाँचें। आगे package changes करते समय working runtime के actual versions को record करना आवश्यक है।

## 4. अब तक आए errors और उनके fixes

### 4.1 Shell command में line-continuation / backslash समस्या
- **लक्षण:** Kaggle shell command में गलत continuation से pip ने `file:///kaggle/working/%5C` जैसा path पढ़ा।
- **कारण:** Notebook/IPython cell में multi-line shell command के साथ backslash का गलत interpretation।
- **Fix:** `uv pip install` commands को एक physical line पर रखा गया। आगे install commands में अनावश्यक trailing backslash न जोड़ें।

### 4.2 Kaggle kernel ID और metadata mismatch
- **लक्षण:** Kernel push/status में अलग slug/title इस्तेमाल होने से सही kernel track नहीं हो रहा था।
- **Fix:** Workflow metadata ID और status/output commands में एक ही kernel slug रखा गया:
  `got-indicf5-isolated-python-3-10-gpu-smoke-test`।

### 4.3 Hugging Face 401 / gated model access
- **लक्षण:** पहले HF authentication/access failure के कारण model download रुक गया।
- **कारण:** केवल token होना पर्याप्त नहीं; token वाले Hugging Face account को `ai4bharat/IndicF5` model access भी मिला होना चाहिए।
- **Fix/operational requirement:** उपयोगकर्ता ने model access प्राप्त कर लिया। Read token GitHub Environment secret `HUGGING_TOKEN` में रखा जाता है। Notebook `HfApi().whoami(token=token)` से authentication जाँचती है और `AutoModel.from_pretrained('ai4bharat/IndicF5', trust_remote_code=True, token=token)` से model load करती है।
- **Security:** Token को stdout, notebook output या artifact में नहीं दिखाना है।

### 4.4 `datasets` और `pyarrow` incompatibility
- **लक्षण:** `datasets==2.14.4` ने `pa.PyExtensionType` access किया, लेकिन बहुत नए PyArrow में वह attribute उपलब्ध नहीं था।
- **कारण:** पुराना datasets release और नया PyArrow incompatible थे।
- **Fix:** `datasets==2.14.4` के साथ `pyarrow==14.0.2` pin किया और preflight में `hasattr(pa, 'PyExtensionType')` जाँचा।
- **नियम:** इस smoke-test environment में PyArrow को unpinned/latest न छोड़ें; version बदलें तो import preflight दोबारा चलाएँ।

### 4.5 Torchaudio / TorchCodec load backend error
- **लक्षण:** Inference में `ModuleNotFoundError: No module named 'torchcodec'`।
- **कारण:** Torchaudio के WAV loader ने TorchCodec-only backend की ओर जाना चाहा।
- **Fix:** Model import/use से पहले `torchaudio.load` को SoundFile आधारित loader से replace किया गया। SoundFile WAV को float32 में पढ़ता है और waveform को Torch tensor में बदलता है:
  ```python
  def _load_wav_with_soundfile(path, *args, **kwargs):
      samples, sample_rate = sf.read(path, dtype="float32", always_2d=True)
      waveform = torch.from_numpy(samples.T.copy())
      return waveform, sample_rate

  torchaudio.load = _load_wav_with_soundfile
  ```
- **नियम:** यह workaround तभी रखें जब reference WAV decoding के लिए यही supported path हो; यदि भविष्य में IndicF5/torchaudio का API बदले तो संबंधित stack trace देखकर जाँचें।

### 4.6 WAV में बहुत तेज़ खरखराहट / clipping
- **लक्षण:** पहले generated WAV में लगभग पूरा signal digital maximum/minimum पर था; सुनने में बीच-बीच में तेज़ “सर-सर”/distortion जैसी आवाज़ थी। उस खराब WAV की अवधि 6.19 सेकंड थी और लगभग 98% samples `+1/-1` पर अटके थे।
- **कारण:** IndicF5 output इस execution path में signed 16-bit PCM (`int16`) हो सकता है। उसे float audio समझकर सीधे `float32` में cast करने से amplitude normalize नहीं होता। SoundFile float WAV में अपेक्षित `[-1, 1]` scale के बाहर के values clipping पैदा कर सकते हैं।
- **Fix:** dtype देखकर int16 को पहले float32 में बदलकर 32768 से divide करें:
  ```python
  raw_audio = np.asarray(audio).squeeze()
  if raw_audio.dtype == np.int16:
      audio = raw_audio.astype(np.float32) / 32768.0
  else:
      audio = raw_audio.astype(np.float32)
  ```
- **Safety validation:** `NaN/Inf`, empty output, गलत dimensions, near-silence और normalized float range से बाहर amplitude पर WAV write रोकें। `peak > 1.05` हो तो fail करें; blindly clip करके खराब audio को successful न कहें।
- **WAV write:** `sf.write(..., 24000, subtype='PCM_16')`।

## 5. Smoke-test output validation

Notebook के inference log में ये जाँचें होती हैं:
- `torch.cuda.is_available()` और GPU tensor test।
- GPU का नाम।
- Reference WAV sample rate, channel count और duration।
- HF account authentication और IndicF5 model load time।
- Raw model audio dtype।
- int16 normalization लागू हुआ या नहीं।
- Peak और RMS finite/valid हों।
- WAV size 1024 bytes से अधिक हो।
- Duration 0.2 सेकंड से अधिक हो।
- Sample rate 24000 Hz हो।
- अंत में `STATUS: SMOKE_TEST_SUCCESS`।

Output:
- `/kaggle/working/indicf5_smoke_test/hindi_test_out.wav`
- `install.log`
- `inference.log`

**PASS की व्याख्या:** उपयोगकर्ता ने smoke test पास होने की पुष्टि की है। इसके बाद भी final production audio को सुनना अनिवार्य है। File metadata पास होना अकेले natural voice, सही pronunciation या speaker similarity की गारंटी नहीं है।

## 6. Production pipeline — discussion से MP4 और Reels तक

Production workflow smoke test से अलग है:
`.github/workflows/hindi-podcast-discussion-artifact.yml`

### Stage A — Gemini + NVIDIA discussion
- केवल दो AI participants: Gemini और NVIDIA।
- Source-language discussion में Hindi force नहीं की जाती; models अपनी सबसे स्पष्ट भाषा में चर्चा कर सकते हैं।
- Discussion turns छोटे रखे जाते हैं: लगभग 18–32 सेकंड।
- Configurable duration: 3, 5, 10, 15 या 30 मिनट।
- Configurable safety limit: 40, 80, 120 या 180 turns।
- Exa research उपलब्ध हो तो research; अन्यथा workflow में Gemini Google Search fallback की व्यवस्था है।
- Provider/model failure पर दूसरे configured model/provider fallback की व्यवस्था discussion code में है।
- Original turns सुरक्षित रहते हैं। Discussion पूरी होने के बाद हर turn का एक Hindi translation बनाया जाता है।
- वही exact `hindi_text` screenshots और IndicF5 audio दोनों में इस्तेमाल होना चाहिए; दोनों के लिए अलग-अलग translation नहीं करनी है।

### Stage B — Browser screenshots और voice references
- `podcast/capture_discussion_screens.py` Chromium/Playwright में Hindi discussion screens बनाता है।
- Workflow repository के `aavaj.mp3` से 24 kHz mono, 12-second WAV reference clips बनाता है:
  - `gemini_reference.wav`
  - `nvidia_reference.wav`
- मौजूदा workflow दोनों clips एक ही `aavaj.mp3` recording के अलग हिस्सों से बनाता है। इसलिए दो अलग filenames अपने-आप दो अलग व्यक्तियों की voice identity सिद्ध नहीं करते। यदि दो अलग वास्तविक voices चाहिएँ तो अलग-अलग, अनुमति-प्राप्त reference recordings देना और transcript जाँचना होगा।
- Production notebook Faster-Whisper `small` से Hindi transcript बनाती है; GPU `float16`, असफल होने पर CPU `int8` fallback है। Transcript गलत हो तो reference text को सही करना जरूरी है।

### Stage C — Kaggle IndicF5 audio-only production
Production notebook:
`notebooks/hindi_farmer_roundtable_f5_production.ipynb`

- Input: `discussion.json`, `browser_screenshots/`, `voice_samples/`।
- Provider validation: discussion में केवल `GEMINI` और `NVIDIA`।
- GPU अनिवार्य; IndicF5 `ai4bharat/IndicF5` CUDA पर load होता है।
- हर turn के लिए speaker-specific reference audio और उसका transcript दिया जाता है।
- IndicF5 सिर्फ Hindi audio बनाता है; Kaggle पर video encoding नहीं होती।
- हर turn की WAV file, `audio_manifest.json`, `voice_manifest.json` और `artifact_manifest.json` बनते हैं।
- Audio ZIP: `GOT_Farmer_Roundtable_F5_Audio.zip`।
- Production notebook में भी int16 normalization का नियम लागू है:
  `if audio.dtype == np.int16: audio = audio.astype(np.float32) / 32768.0`।

**पहले production में एक महत्वपूर्ण अंतर था:** notebook Kaggle के base Python 3.13 / NumPy 2.1.3 / Torch 2.11 runtime में चल रही थी। Smoke-test का isolated Python 3.10 stack production में लागू नहीं हुआ था; यही कारण था कि दोनों environments वास्तव में समान नहीं थे।

### Smoke-test fixes को production में आगे ले जाने के लिए किए गए बदलाव

Smoke test पास होने के बाद उसी feature branch में production path पर ये आवश्यक integration बदलाव किए गए:

- Production notebook के model load से पहले `torchaudio.load` को SoundFile loader से replace किया गया, ताकि smoke test में मिला TorchCodec backend error दोबारा न आए।
- Production notebook अब private Kaggle input dataset से `hf_token.txt` पढ़ती है, `HfApi().whoami(token=HF_TOKEN)` से authentication जाँचती है और `AutoModel.from_pretrained(..., token=HF_TOKEN)` को token देती है।
- Production workflow अब GitHub Environment secret `HUGGING_TOKEN` को private Kaggle dataset `<KAGGLE_USERNAME>/got-indicf5-hf-token-private` में publish/update करती है और इस dataset को production Kaggle kernel के `dataset_sources` में attach करती है।
- Production audio cell int16 normalization, finite-value check, peak/RMS check, silence rejection और PCM_16 WAV writing लागू करती है।

**इन बदलावों के commits:**
- Smoke-test सीखों का दस्तावेज़: `7afa1d28121681784957ff8c191388650e23de3d`
- Production notebook integration: `5dc66c2b3ca36ce14f92f1803ea9e6216c559e62`
- Production workflow में private HF token dataset: `6d9e128302604110249abad06974e0effdf9938d`

इन source changes की JSON/required-block जाँच सफल हुई है। लेकिन production Kaggle run और final MP4/Reels अभी runtime पर चलाकर सत्यापित नहीं हुए हैं।

### Stage D — FFmpeg video / Reels
- Kaggle से audio ZIP लौटने के बाद GitHub Actions में `podcast/render_hindi_video.py` चलता है।
- हर turn का Hindi audio उसी turn के Hindi browser screenshots के साथ sync किया जाता है।
- Main video: landscape 16:9।
- चुने हुए महत्वपूर्ण discussion turns: vertical 9:16 Reels।
- Final artifact नाम: `got-hindi-roundtable-final-<run_number>`।
- इसमें final video, Reels, audio और supporting ZIP/output files होने चाहिए।
- Facebook पर public posting इस workflow में स्वतः सिद्ध नहीं है; final MP4/Reels बनने और Facebook publishing अलग-अलग acceptance checks हैं।

## 7. Production audio quality gate — हर turn पर

Final audio/video को successful कहने से पहले:
1. हर WAV file मौजूद हो, size शून्य/बहुत छोटा न हो।
2. Sample rate अपेक्षित 24 kHz हो; channel count और duration log हों।
3. Decoded samples finite हों; peak normalized range में हो; all-zero/near-silent output न हो।
4. WAV को वास्तव में सुनें—खासकर शुरुआती, बीच और आखिरी turns; “सर-सर”, crackle, clipping, dropped words या unnatural gaps न हों।
5. Hindi pronunciation, names, dates, crop-insurance terms और speaker consistency जाँचें।
6. Audio manifest के turn number/speaker/text का discussion JSON से मिलान करें।
7. Screenshot timing उसी turn के actual audio duration से sync हो; अनुमानित discussion duration को final audio duration न मानें।
8. FFmpeg output MP4 चलाकर देखें; audio-video sync, 16:9 main video और 9:16 Reels जाँचें।

अगर खराब audio मिले तो पूरे episode को फिर से बनाने से पहले खराब turn की raw model output, dtype, peak/RMS और WAV playback अलग से जाँचें। केवल denoise filter लगाकर clipping को छिपाना समाधान नहीं है।

## 8. अगले run के लिए operational checklist

- [ ] सही branch: `feature/hindi-farmer-insurance-roundtable`।
- [ ] GitHub Environment `YT_TOKEN_ID` में `GEMINI_API_KEY`, `NVIDIA_API_KEY`, `KAGGLE_USERNAME`, `KAGGLE_KEY1`, `HUGGING_TOKEN` secrets उपलब्ध हों; research के लिए `EXA_AI` वैकल्पिक है।
- [ ] Hugging Face token उसी account का हो जिसे IndicF5 access मिला है।
- [ ] Kaggle GPU और Internet उपलब्ध हों।
- [ ] पहले discussion artifact और उसके बाद Kaggle audio stage पूरा हो।
- [ ] Kaggle job से `GOT_Farmer_Roundtable_F5_Audio.zip` वापस मिले।
- [ ] FFmpeg render पूरा हो और final artifact upload हो।
- [ ] Final audio और video सुनकर/देखकर quality gate पास करें।

## 9. Relevant repository files

- `notebooks/indicf5_kaggle_smoke_test.ipynb` — isolated one-WAV smoke test।
- `.github/workflows/indicf5-kaggle-smoke-test.yml` — smoke-test automation।
- `notebooks/hindi_farmer_roundtable_f5_production.ipynb` — multi-turn IndicF5 audio generation।
- `.github/workflows/hindi-podcast-discussion-artifact.yml` — Gemini/NVIDIA discussion, Kaggle hand-off, FFmpeg rendering।
- `podcast/discussion_artifact.py` — discussion generation, model failover, Hindi translation।
- `podcast/capture_discussion_screens.py` — Hindi discussion browser screenshots।
- `podcast/render_hindi_video.py` — audio/screenshots से MP4 और Reels।
- `notebooks/HINDI_FARMER_ROUNDTABLE_RUN_GUIDE.md` — user-facing run guide।

---

**Change policy:** Smoke-test fixes को पहले इसी branch में रखकर test करें। `main` या production branch को बिना स्पष्ट अनुरोध के न बदलें। HF/Kaggle/API secrets को कभी repository में commit न करें।


## Production run failure: gated vocab.txt returned 401 (2026-12-16)

The production Kaggle kernel authenticated successfully with `HfApi().whoami(token=HF_TOKEN)`, but model loading then failed while IndicF5's downloaded custom `model.py` called:

```python
hf_hub_download(config.name_or_path, filename="checkpoints/vocab.txt")
```

That internal call did not receive the explicit `token` argument passed to `AutoModel.from_pretrained`. A successful `whoami` check proves that the token is valid, but does not by itself prove that a subsequent gated-file request is authenticated or authorized.

Production notebook fix committed on the feature branch:
- Commit: `ca982b5770f3e04ad118db7962cc5bd5fba1efad`
- Before model loading, it now calls `login(token=HF_TOKEN, add_to_git_credential=False)`, sets the Hub token environment variables, and explicitly preflights `checkpoints/vocab.txt` using `hf_hub_download(..., token=HF_TOKEN)`.
- Only after the exact gated vocabulary download succeeds does it load IndicF5.
- The token itself is never printed.

The same failed run also reported Python 3.13 / NumPy 2.1.3 while the isolated smoke-test notebook uses Python 3.10 / NumPy 1.26.4. This is a separate environment difference, not the traceback's immediate cause. Reassess it if a later failure occurs after the gated-file preflight passes.

**Not yet verified:** the new production authentication fix has been committed but has not yet been run on Kaggle. Do not mark the production audio/video pipeline as successful until the next Kaggle kernel completes and the generated WAVs are listened to and validated.


## 10. Production notebook में smoke-test parity — 2026-12-16

Production notebook को अब smoke-test की सफल architecture के अनुरूप बदला गया है:

- Kaggle के base Python 3.13 / NumPy 2.x / Torch 2.11 runtime में IndicF5 inference नहीं चलता।
- Install cell `uv` से CPython 3.10 का isolated environment `/opt/indicf5-py310` बनाता है।
- वही मुख्य tested pins: Torch 2.2.0 + torchaudio 2.2.0 (CUDA 12.1 wheels), NumPy 1.26.4, SciPy 1.13.0, Transformers 4.49.0, Accelerate 0.33.0, Hugging Face Hub 0.29.0, SoundFile 0.12.1, Faster-Whisper 1.1.1, datasets 2.14.4 और PyArrow 14.0.2।
- Datasets/PyArrow compatibility और isolated Python/Torch/CUDA GPU tensor operation install के बाद जाँचे जाते हैं।
- Reference transcription, HF identity check, IndicF5 model load और सभी dialogue turns की generation एक ही isolated Python 3.10 subprocess में होती है।
- Smoke-test वाला SoundFile आधारित `torchaudio.load` patch लागू है।
- HF token environment variables के माध्यम से subprocess को दिया जाता है; token print या script/file में नहीं लिखा जाता।
- दोनों reference clips को Faster-Whisper small से Hindi में transcribe किया जाता है। Transcript बहुत छोटा हो तो run fail होता है।
- Model एक बार load होता है; हर turn के लिए दोबारा load नहीं किया जाता।
- हर generated WAV पर int16 normalization (/32768), finite samples, peak/RMS, silence, 24 kHz mono PCM16 metadata और file-size checks लागू हैं।
- सभी turns और manifests के बाद ही audio ZIP बनता है; subprocess या ZIP validation fail होने पर Kaggle notebook fail होगी और downstream FFmpeg stage नहीं चलेगी।

**Source change:** production notebook में isolated Python 3.10 parity commit `dca93768affa53eda3b3db0c968fa0693dbc4401`, उसके बाद notebook cell line-boundary और runner corrections commits `c50d25b316ee5f7588870db7506a8c514dfd2043`, `703d98e48dc3da3b6b7ce40f4d2d0abbb0eca70d` और `4d830c623c2f0881ad6339243496621f08166c5f`।

**सीमा:** यह source-level integration है; अभी तक नया production Kaggle run execute नहीं हुआ है। Smoke test का pass होना multi-turn production run का pass होना नहीं है। अगली workflow run से Python 3.13 वाला पुराना IndicF5 path हट जाना चाहिए; log में `/opt/indicf5-py310/bin/python`, Python 3.10 और pinned versions दिखने चाहिए। इसके बाद भी final WAV सुनकर जाँचना होगा।

### 10.1 Production ZIP size safety

- Production audio ZIP अब पूरे `/kaggle/working/GOT_Farmer_Roundtable` folder को archive नहीं करता।
- पहले ऐसा करने से `HF_HOME/hf_cache` के अंदर डाउनलोड हुए IndicF5 weights/cache भी ZIP में आ सकते थे, जिससे multi-GB output और Kaggle output transfer failure का जोखिम था।
- अब अलग staging folder `GOT_Farmer_Roundtable_F5_Audio_Package` बनाया जाता है और उसमें केवल `audio/`, तीन manifests तथा उपलब्ध `install.log` copy होते हैं।
- ZIP बनाने से पहले generated WAV count को discussion turns से मिलाया जाता है; mismatch होने पर notebook fail होती है।
- इस बदलाव का commit: `b588834fbd618287ec6aa70c789f6df1f6f4cb18`।
- यह source-level fix है; अगली Kaggle production run से वास्तविक ZIP size और successful downstream render की पुष्टि करनी होगी।

## 11. Workflow run #25 failure analysis and fixes — 2026-12-16

GitHub Actions run #25:
- Run ID: `49704027094`
- Branch: `feature/hindi-farmer-insurance-roundtable`
- Discussion job: successful.
- Kaggle render job: failed at the Kaggle notebook execution step; FFmpeg was skipped.

### Exact failure

Kaggle install cell completed and printed `INSTALL_STATUS: SUCCESS`. The next notebook cell failed immediately with `SyntaxError: invalid syntax`. The traceback showed the first cell's source lines concatenated together (for example, `import os, ... subprocessROOT = ...`) because the production notebook's Python cell `source` array had been written as separate strings without newline terminators.

Fix committed:
- The first attempted serialization correction was insufficient because it split the code without retaining newline terminators. The runner cell has now been restored from the last known-good formatted notebook source, with the safe audio-only ZIP packaging reapplied. Its source array again contains newline-terminated lines.
- Final runner repair commit: `b708cf9e5cf5bbb054f9b586c38daef32102d568`.

### Additional install defect found in the same log

Although the smoke-test versions were requested, the final environment log showed:
- Torch `2.14.1+cu130`, not tested `2.2.0+cu121`.
- Torchaudio `2.11.1`, not tested `2.2.0`.

The second dependency installation had upgraded the earlier pinned Torch/Torchaudio. This did not cause the immediate SyntaxError in run #25, but it meant the runtime was not actually equivalent to the passing smoke test.

Fix committed:
- Reinstall exact Torch `2.2.0` and Torchaudio `2.2.0` from the CUDA 12.1 PyTorch wheel index after installing the remaining dependencies.
- Add hard assertions for NumPy `1.26.4`, Torch `2.2.0`, Torchaudio `2.2.0`, CUDA build `12.1`, and GPU availability. A mismatch now stops the install cell before inference.
- Commit: `ae547408032cb0ea9b3f9e057aacc69ba156fc2a`.

**Not yet verified:** these two corrections are committed but have not yet been executed in a new Kaggle production run. Do not rerun the old failed attempt as proof; launch a fresh workflow run from this branch and confirm both the notebook cell executes and the exact version assertions pass.


**Correction to the run #25 remediation record:** the effective fix for the malformed runner cell is commit `b708cf9e5cf5bbb054f9b586c38daef32102d568`, not the initial attempted formatting commit. The latest notebook was fetched and checked: the runner cell contains 206 newline-preserving source entries, isolated Python 3.10 launch, audio-only ZIP packaging, and the post-dependency Torch/Torchaudio pin assertions.

## Production run #26 failure and dependency correction — 2026-12-16

Run #26 passed discussion generation, Hindi translation, screenshots, reference WAV preparation, Kaggle credentials, HF token publication, Kaggle Python 3.10 setup, Torch 2.2.0 + CUDA 12.1 verification, Tesla T4 tensor test, HF authentication, and both Faster-Whisper reference transcriptions.

It failed when importing the IndicF5 custom model because the resolved x-transformers 2.35.1 imported torch.nn.attention.flex_attention.BlockMask. The production environment deliberately re-pinned PyTorch to 2.2.0, which does not provide torch.nn.attention. Thus the resolved latest x-transformers was incompatible with the pinned Torch runtime. This was a dependency compatibility failure, not an HF token, GPU, transcript, or model-access failure.

Correction committed to the feature branch:
- Pin x_transformers==1.31.14 rather than the unbounded >=1.31.14.
- The tagged release source does not import torch.nn.attention or BlockMask, avoiding the exact failing import on Torch 2.2.0.
- Add a production install preflight that imports x_transformers and f5_tts.model.CFM, verifies the exact x-transformers version, and prints F5_TTS_IMPORT_PREFLIGHT: PASS before inference.
- Keep the Torch 2.2.0 / Torchaudio 2.2.0 / CUDA 12.1 assertions.

Commit: 0400d07a9bd77b276f1b539e6b3081517d1c3a28 — Pin x-transformers to Torch 2.2 compatible release.

Source JSON and the final notebook install cell were re-read and verified after commit. The next production Kaggle run is still required to prove that the pinned package combination imports and completes actual speech generation; do not mark it successful based only on source inspection.

## Production run #27 — IndicF5 audio succeeded; video render screenshot lookup failed (2026-12-16)

Run #27 (GitHub run ID 49711872967) completed the Gemini/NVIDIA discussion job and the Kaggle render job's model/audio stage. The Kaggle output ZIP was returned to GitHub Actions and the logs show WAV outputs for the discussion. The overall run failed only in the following video-render step, at `podcast/render_hindi_video.py`, with `FileNotFoundError: Missing browser screenshot for turn 1: turn_01_gemini`.

The run's discussion artifact was downloaded and inspected. It contains `browser_screenshots/turn_01_gemini.png` and matching landscape and vertical screenshot files for all 14 turns in that discussion artifact. The renderer's original lookup assumed screenshots were directly inside one exact directory level. The renderer has now been changed to search recursively from the supplied artifact root and to print the screenshot search root, PNG count, and available names if a match is still missing.

Additional input hygiene was added to the production notebook:
- Before inference, verify that every turn in `discussion.json` has a corresponding landscape screenshot or paginated screenshots. Fail early with a clear discussion/screenshots mismatch instead of generating audio that cannot be rendered.
- Delete the previous `audio/` output directory before generating the current run, preventing old WAVs from leaking into the new ZIP.
- Print `INPUT_SCREENSHOT_PREFLIGHT: PASS` when the current discussion and screenshot inputs match.

Commits on `feature/hindi-farmer-insurance-roundtable`:
- `07bbfb7cdb623f69bdec4b1c2f5d2a3e7fe8146e` — recursive screenshot lookup and better diagnostics in `podcast/render_hindi_video.py`.
- `3110257c727cccf91f1ed955da2e83a777cc2c53` — screenshot/input preflight and stale audio cleanup in the production notebook.

The 27th run's overall video/reel pipeline is not complete. The next run must show the screenshot preflight passing, then `GITHUB_ACTIONS_FFMPEG_COMPLETE`, and final MP4/Reel files. Do not treat successful IndicF5 WAV generation alone as completion of the video artifact.
