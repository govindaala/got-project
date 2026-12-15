# किसान–फसल बीमा AI Roundtable: दो AI वाला रन गाइड

## 1. Gemini + NVIDIA चर्चा और स्क्रीनशॉट
1. GitHub repository `govindaala/got-project` खोलें।
2. Actions में **Hindi Farmer Insurance — Gemini + NVIDIA Roundtable** workflow चुनें।
3. पहले परीक्षण के लिए 3 या 5 मिनट चुनें और Run workflow करें।
4. सफल होने पर `got-hindi-gemini-nvidia-...` artifact डाउनलोड करें।
5. Artifact में `discussion.json`, `discussion.md`, `model_usage.json`, `reel_candidates.json` और `browser_screenshots/` होंगे।
6. Transcript में हर turn के साथ इस्तेमाल हुआ exact model भी दर्ज होगा। मॉडल fail या अधूरा जवाब दे तो उसी provider का अगला model आजमाया जाएगा; जरूरत पड़ने पर दूसरे AI से turn पूरा होगा।

## 2. Kaggle में F5 audio और video
1. Kaggle Notebook में `notebooks/hindi_farmer_roundtable_f5_production.ipynb` Import करें।
2. GitHub Actions से डाउनलोड किया Stage 1 artifact एक Kaggle Dataset बनाकर Notebook input में जोड़ें।
3. Notebook settings में Internet और GPU accelerator चालू करें।
4. Notebook repository की पहले से मौजूद `aavaj.mp3` को पहली voice बनाएगा। Whisper पहले 12 सेकंड का transcript निकालेगा।
5. दूसरी voice अलग Hindi neural voice से Notebook के भीतर बनेगी; 45 voice samples या manual voice manifest की जरूरत नहीं।
6. Cells क्रम से चलाएं। IndicF5 हर Gemini/NVIDIA turn का audio बनाएगा।
7. हर turn के सभी screenshot pages उसी turn के audio के दौरान क्रमशः बदलेंगे। मुख्य video 16:9 Facebook Live-ready MP4 होगा; साथ में अधिकतम 3 vertical Reels भी बनेंगी।
8. अंतिम ZIP Kaggle Output में `GOT_Farmer_Roundtable_Final.zip` नाम से मिलेगा।

## मॉडल चयन
- Gemini प्राथमिक: `gemini-3.5-flash-lite`; फिर Gemini के fallback models।
- NVIDIA प्राथमिक: `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`; फिर NVIDIA fallback models।
- हर turn के बाद model usage report बनेगी। कई सफल turns में जो मॉडल लगातार बेहतर और स्थिर उत्तर देगा, उसे प्राथमिक रखा जा सकेगा।

## जरूरी बातें
- GitHub Environment `YT_TOKEN_ID` में केवल `GEMINI_API_KEY` और `NVIDIA_API_KEY` इस चर्चा के लिए जरूरी हैं। `EXA_AI` केवल स्रोत-खोज के लिए वैकल्पिक है।
- किसी भी secret का नाम नहीं बदला गया है; `FB_TOKEN`, `KAGGLE_KEY1` और अन्य मौजूदा secrets जस के तस हैं।
- Notebook video बनाता है, लेकिन अपने-आप Facebook पर Live शुरू या सार्वजनिक पोस्ट नहीं करता। पहले video सुनें/देखें और फिर अपने Facebook Professional profile पर Live चलाएं।
- IndicF5 voice cloning के लिए वही आवाज़ें इस्तेमाल करें जिनके उपयोग की अनुमति आपके पास है।