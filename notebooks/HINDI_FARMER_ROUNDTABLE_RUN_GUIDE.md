# किसान–फसल बीमा AI Roundtable: स्वचालित रन गाइड

## एक क्लिक में पूरी चर्चा और वीडियो निर्माण
1. GitHub repository `govindaala/got-project` खोलें।
2. Actions में **Hindi Farmer Insurance — Gemini + NVIDIA Roundtable** workflow चुनें।
3. पहले परीक्षण के लिए 3 मिनट चुनें और Run workflow करें।
4. पहला job Gemini + NVIDIA की मूल चर्चा अंग्रेज़ी में तैयार करता है। कोई Hindi-only benchmark नहीं है और अनावश्यक model cross-benchmark API calls हटाए गए हैं। Exa से रिसर्च करता है और जरूरत पड़ने पर Gemini Google Search grounding fallback लेता है।
5. हर मूल turn सुरक्षित रखने के बाद उसका एक हिंदी अनुवाद किया जाता है। वही एकसमान हिंदी टेक्स्ट Playwright/Chromium screenshots और IndicF5 audio—दोनों को दिया जाता है।
6. दूसरा job पहले job का artifact अपने-आप डाउनलोड करता है, उसे Kaggle Dataset के रूप में अपलोड/अपडेट करता है और Kaggle GPU notebook चलाता है।
7. Kaggle में IndicF5 केवल हर संवाद का हिंदी audio बनाता है। उसके बाद FFmpeg उन्हीं audio tracks और matching browser screenshots से 16:9 मुख्य MP4 तथा चुने हुए महत्वपूर्ण अंशों की vertical Reels बनाता है।
8. Kaggle output अपने-आप GitHub Actions artifact `got-hindi-roundtable-final-...` में वापस आता है। इसमें final MP4, Reels, audio और ZIP शामिल होंगे।

## पहली बार जरूरी Kaggle setup
GitHub Environment `YT_TOKEN_ID` में ये दोनों मौजूदा secrets उपलब्ध होने चाहिए:
- `KAGGLE_USERNAME`
- `KAGGLE_KEY1`

Workflow Kaggle पर ये resources अपने-आप बनाएगा/अपडेट करेगा:
- Dataset: `<KAGGLE_USERNAME>/got-hindi-farmer-roundtable-input`
- Private GPU notebook: `<KAGGLE_USERNAME>/got-hindi-farmer-roundtable`

Kaggle account में GPU और Internet-enabled notebook execution की अनुमति होनी चाहिए। Notebook execution की वास्तविक सफलता GitHub Actions के Kaggle job और final artifact से ही प्रमाणित होगी।

## Research और भाषा / आवाज़
- Research के लिए मौजूदा secret `EXA_AI` ही `EXA_API_KEY` में map होता है। Exa से ताज़ा समाचार, सरकारी/कानूनी दस्तावेज़, स्वतंत्र रिपोर्ट और सार्वजनिक दावों की खोज होगी।
- Exa से पर्याप्त नतीजे न मिलने या Exa असफल होने पर Gemini की Google Search grounding fallback के रूप में आजमाई जाएगी। दोनों उपलब्ध न हों तो मॉडल बिना प्रमाण दावे नहीं जोड़ेगा।
- Gemini और NVIDIA मूल चर्चा अंग्रेज़ी में करते हैं; हिंदी लिखना उनके लिए अनिवार्य नहीं है। मूल चर्चा सुरक्षित रहती है। हर turn का एक हिंदी अनुवाद होता है, जिसे screenshots और IndicF5 दोनों साझा करते हैं। कोई AI अपनी आवाज़/ऑडियो नहीं बनाता।
- पहली आवाज़ repository की `aavaj.mp3` reference है; दूसरी अलग Hindi reference voice है। इनका उपयोग केवल उन्हीं आवाज़ों के लिए करें जिनकी अनुमति आपके पास है।

## वीडियो और Reels
- हर discussion turn के screenshot pages उसी turn के F5 audio की अवधि के दौरान क्रमशः दिखाई देंगे।
- मुख्य वीडियो landscape 16:9 होगा।
- Reels के लिए discussion के प्रमुख तकनीकी/किसान मुद्दों वाले turns को score करके चुना जाता है और 9:16 वीडियो बनता है।
- स्क्रीनशॉट Playwright/Chromium में तैयार किए गए चर्चा-दृश्य हैं; वे Gemini या NVIDIA के निजी provider chat interface की screen recording नहीं हैं।
- यह pipeline वीडियो और Reels GitHub पर लौटाती है। Facebook पर सार्वजनिक पोस्ट/रील अपलोड अलग Meta publishing चरण है; उसे target destination और token permissions सत्यापित किए बिना सफल नहीं माना जाएगा। Personal Professional Mode profile और Facebook Page अलग destinations हैं। Profile Live API भी सामान्य profile video upload के समान नहीं है।

## मॉडल चयन
- Gemini प्राथमिक: `gemini-3.5-flash-lite`; फिर Gemini fallback models।
- NVIDIA प्राथमिक: `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`; फिर NVIDIA fallback models।
- अब चर्चा शुरू होने से पहले हर candidate model पर अलग Hindi benchmark या cross-judge call नहीं होता। इससे अनावश्यक API load घटता है। चुना हुआ प्राथमिक मॉडल विफल हो तो worker अगले configured fallback model को आजमाता है; transient HTTP 503/429/5xx पर bounded retry भी होता है।

## जरूरी बातें
- इस चर्चा के लिए `GEMINI_API_KEY` और `NVIDIA_API_KEY` जरूरी हैं; `EXA_AI` research के लिए वैकल्पिक है।
- मौजूदा secret names `FB_TOKEN`, `KAGGLE_KEY1`, `KAGGLE_USERNAME`, `GEMINI_API_KEY`, `NVIDIA_API_KEY` और `EXA_AI` नहीं बदले गए हैं। Hindi translation के लिए Argos Translate workflow में install होता है; Azure Translator secrets optional हैं।
- पहले 3 मिनट का test run करें और final artifact का audio/video सुनकर देखें। Kaggle notebook का पहला वास्तविक run अभी runtime validation है; केवल source-code checks को सफल video generation न समझें।
