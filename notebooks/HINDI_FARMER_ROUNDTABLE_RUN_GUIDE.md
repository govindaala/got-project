# किसान–फसल बीमा AI Roundtable: run guide

## 1) चर्चा और स्क्रीनशॉट बनाएं
1. GitHub repository `govindaala/got-project` खोलें।
2. Actions में **Hindi Farmer Insurance AI Roundtable** workflow चुनें।
3. पहले परीक्षण के लिए 5 या 10 मिनट चुनें; max turns 120 रखें।
4. Run workflow करें। सफल होने पर `got-hindi-discussion-stage1-...` artifact डाउनलोड करें।
5. Artifact में `discussion.json`, `discussion.md`, `reel_candidates.json` और `browser_screenshots/` होंगे।

## 2) Kaggle voice Dataset तैयार करें
1. 45 अलग, अनुमति-प्राप्त reference clips रखें: `voice_01.mp3` से `voice_45.mp3`।
2. हर clip के लिए रिकॉर्डिंग में बोले गए शब्दों का बिल्कुल सही transcript लिखें।
3. `voice_manifest.template.json` की कॉपी बनाकर `voice_manifest.json` नाम दें और हर `text` भरें।
4. 45 audio clips और `voice_manifest.json` को एक Kaggle Dataset में अपलोड करें।
5. Stage 1 artifact को भी अलग Kaggle Dataset के रूप में जोड़ें।

## 3) IndicF5 वीडियो तैयार करें
1. Kaggle में `notebooks/hindi_farmer_roundtable_f5_production.ipynb` Import करें।
2. Stage 1 artifact Dataset और 45-voice Dataset को Notebook inputs में जोड़ें।
3. GPU accelerator चालू करें।
4. Notebook के cells क्रम से चलाएं। हर AI वक्ता को अलग random reference voice मिलेगी और उसकी आवाज़ पूरे शो में स्थिर रहेगी।
5. हर turn के multiple screenshot pages उसी turn के audio के दौरान क्रम से दिखेंगे। Notebook मुख्य 16:9 MP4 और अधिकतम 3 vertical Reels बनाकर ZIP देगा।

## महत्वपूर्ण
- 45 clips के exact transcripts अनिवार्य हैं; गलत transcript से voice cloning/उच्चारण खराब हो सकता है।
- पहले 5–10 मिनट का परीक्षण करें और audio/video सुनकर जांचें।
- यह चरण Facebook पर Live या पोस्ट नहीं करता। सार्वजनिक प्रकाशन के लिए अलग final review और Meta publishing integration आवश्यक है।
- मौजूदा Environment secret नाम नहीं बदले गए हैं।
