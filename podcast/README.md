# GOT AI Podcast Live

An isolated podcast module. It does not change or import the existing Shorts pipeline.

## Roundtable roles and provider availability
- The moderator is selected automatically as the first configured provider; Gemini is preferred when its key is present.
- Up to five AI participants are supported: Gemini, NVIDIA Nemotron, xAI Grok, Meta Model API (Muse Spark), Z.ai GLM and Groq. Only the first five configured providers join the roundtable. Meta uses the official OpenAI-compatible Model API endpoint.
- Participants speak sequentially; if one provider fails three times, the worker skips it and tries the next configured provider. AI request retries use a fixed 10-second interval, never exponential waits.
- Groq, xAI and Z.ai use OpenAI-compatible chat endpoints. Model IDs can be overridden with GROK_MODEL, META_MODEL, ZAI_MODEL and GROQ_MODEL.
- Exa Search is a shared, best-effort research source covering current developments, official documents, court/parliamentary records, mainstream reporting, independent journalism and publicly accessible social-media discussion. A failed search does not stop the show.
- Microsoft Edge TTS is primary for every new audio chunk, using Indian English voices for both speakers.
- If Edge fails, Hindi-only NVIDIA Magpie is skipped for English; Gemini TTS is the fallback. If every eligible provider fails, the provider chain cycles and retries instead of abandoning the chunk.
- FFmpeg converts every provider's audio to the same 48 kHz stereo PCM format before it enters the live pipeline.

## Workflow
Open **Actions → GOT AI Podcast Live → Run workflow**.
- First run with `go_live=false`: API/text dry-run plus two TTS voice samples; no broadcast is created. The samples use the same Edge → NVIDIA → Gemini fallback path as a live run. GitHub uploads `got-ai-podcast-voice-test` with one MP3 sample per speaker.
- Set `go_live=true` only after the dry-run succeeds. The default live duration is 10 minutes (configurable from 1–180 minutes).
- The worker is locked to the connected personal Facebook Profile Live only. YouTube and Facebook Page publishing are disabled.
- Before creating Live sessions, the worker prepares the configured audio buffer. It then generates the remaining dialogue/audio while the live stream consumes prepared turns. PCM turns and dialogue checkpoints are retained for recovery.
- Each audio chunk is handled independently. The provider order resets to Edge for the next chunk; a successful fallback does not switch the rest of the episode to NVIDIA or Gemini.

## TTS fallback and retry policy
1. **Edge TTS:** primary provider. Connection and no-audio failures get three attempts, five seconds apart, before fallback.
2. **NVIDIA Magpie:** tried only after Edge fails. The existing `NVIDIA_API_KEY` is reused; no separate NVIDIA TTS key is required. The default hosted function ID is NVIDIA's published Magpie Multilingual endpoint. The Hindi host/guest voices are `Magpie-Multilingual.HI-IN.Sofia` and `Magpie-Multilingual.HI-IN.Jason`. Devanagari is transliterated only for this provider request; dialogue history and subtitles remain unchanged.
3. **Gemini TTS:** tried only after NVIDIA fails. It uses the existing `GEMINI_API_KEY` with the Gemini Developer API Interactions endpoint and model `gemini-3.8-flash-lite-tts`; no Google OAuth refresh token is used for TTS.
4. Each TTS provider gets its own bounded request retries; if all eligible providers fail after three bounded cycles, the current turn is marked failed rather than retrying forever. This can pause preparation if credentials or provider configuration are permanently invalid.
5. The configured Magpie voices are Hindi voices. For `en-IN` or `en-US`, NVIDIA is skipped and Gemini is the fallback after Edge.

## Required GitHub secrets
Configure these in the existing `YT_TOKEN_ID` Environment unless noted:
- `GEMINI_API_KEY` (repository or environment secret; used for text generation and Gemini TTS, not Hindi translation)
- `NVIDIA_API_KEY` (used for NVIDIA text, image generation, and Magpie TTS)
- `EXA_AI` (workflow maps this to `EXA_API_KEY`)
- `MICROSOFT_TRANSLATOR_KEY` and `MICROSOFT_TRANSLATOR_REGION` (optional; Microsoft Translator is preferred when both are set)
- `GROK_AI`, `META_API_KEY` (or `META_AI`), `Z_AI_API`, and `GROQ_AI` (optional provider keys for xAI Grok, Meta Model API, Z.ai and Groq; add only if credentials and quotas are active)
- `FB_TOKEN` (user token with personal Profile Live Video permissions and any available Profile Live comments access)

Optional workflow environment overrides:
- `GEMINI_TTS_MODEL`, `GEMINI_TTS_HOST_VOICE`, `GEMINI_TTS_GUEST_VOICE`
- `NVIDIA_TTS_FUNCTION_ID`, `NVIDIA_TTS_LANGUAGE`, `NVIDIA_TTS_HOST_VOICE`, `NVIDIA_TTS_GUEST_VOICE`

The worker uses only `FB_TOKEN` to create a Live Video on the connected personal Facebook profile. It does not discover Pages or publish to any Page.

## Important limits
- A successful Facebook video upload does not prove that Page Live Video permission is granted. The Meta Page Live Video endpoint and account/Page eligibility are checked when a live run starts.
- Gemini TTS availability, voice support, quotas and billing are controlled by Google for the configured API key. Text-generation access alone does not guarantee TTS access.
- Google OAuth is not used by this Profile-only Facebook Live workflow or by Gemini TTS.
- NVIDIA's hosted Magpie Speech NIM is a separate endpoint from NVIDIA Nemotron text generation, but the existing `NVIDIA_API_KEY` is used for both.
- GitHub Actions is a temporary runner. A single run is capped at 360 minutes here; it is not an always-on streaming host.
- The Live frame shows one active speaker name and only that speaker's latest Hindi translation. Both are replaced together when the next speaker begins.
- Do not add API keys to source files or print them in logs.


## Prosody and natural delivery

The shared prosody layer is intentionally conservative and provider-aware:

- Speech text keeps natural punctuation; punctuation remains the primary cue for all providers.
- The worker classifies the final utterance as neutral, curious (question), emphatic (exclamation), or reflective (ellipsis).
- Edge receives bounded rate/pitch adjustments layered over the selected tone. Custom SSML is not supported by the edge-tts service, so the worker does not send unsupported SSML tags.
- Gemini receives a concise turn-level style instruction for language, tone, and inferred delivery. Its documented speech metadata supports style, pace, pitch/inflection, and inline pause/vocal tags.
- NVIDIA Magpie currently receives plain text with punctuation and its configured voice. The current endpoint integration does not send unsupported emotion/SSML fields.
- The worker inserts real PCM silence after each generated chunk/turn: about 300 ms for ordinary sentence boundaries, 380 ms after questions, 360 ms after emphatic lines, 520 ms after trailing ellipses, and 420 ms at the end of a turn. These are tunable starting values, not universal linguistic standards.
- Logs include `TTS_PROSODY_PLAN` and `TTS_PAUSE_INSERTED`.

This is not a claim that every provider can render identical emotion. Provider-specific controls differ, and the final voice quality must still be judged by listening to sample audio. Run the dry-run voice sample workflow and listen to both speakers before a long public broadcast.


## Profile-only English Live with one active Hindi caption

- Spoken dialogue is fixed to Indian English (en-IN) for Gemini and NVIDIA. Hindi is never used for TTS.
- Each completed turn is translated to Hindi. A single active caption area displays only the current speaker and current Hindi translation; it is replaced when the next speaker begins.
- Profile Live comments are polled read-only from that exact personal Profile Live video ID, including pagination. New comment IDs are deduplicated and queued for the next AI turn. The poller retries errors indefinitely with backoff; it never blocks audio generation or RTMP writing.
- No YouTube or Facebook Page endpoint, upload, or fallback is used. The workflow enables only Facebook Profile Live.
- Prebuffer remains 25% by default.
- Microsoft Azure AI Translator is preferred when MICROSOFT_TRANSLATOR_KEY and MICROSOFT_TRANSLATOR_REGION are configured. It retries at a fixed 10-second interval for up to three attempts. If unavailable or exhausted, local Argos Translate is used as fallback with bounded fixed 10-second retries. If both fail, the show continues with an explicit unavailable-translation caption.


## Offline Hindi translation

- `podcast/translation.py` uses the open-source Argos Translate package and its English-to-Hindi language model.
- The first run downloads the model package from the Argos package index; GitHub Actions caches the model directory for later runs.
- Translation inference runs locally on the GitHub Actions CPU. It does not use a translation API or the Gemini key.
- This model is smaller and less fluent than large hosted language models; review important captions for meaning and names.
- If the model index/download/inference is temporarily unavailable, the translator retries at fixed 10-second intervals, with a bounded attempt count. A permanently invalid environment or unavailable model can therefore hold turn preparation instead of silently displaying a false translation.

## Retry and failure isolation

- Configured AI dialogue providers retry at fixed 10-second intervals for up to three attempts, then fail over to the next available AI. Exa research is best-effort and bounded; a search outage does not stall the show.
- TTS tries Edge, eligible NVIDIA Magpie, and Gemini. If all eligible providers fail, it repeats the provider cycle.
- Profile Live comments retry independently forever with backoff. Comment permission errors do not stop the podcast.
- RTMP audio reconnects independently.
- Profile Live creation is a non-idempotent Meta POST: it must not be blindly repeated after an ambiguous network timeout, because Meta may already have created a public Live object. Check the Meta profile before manually retrying a run if creation status is uncertain.
- No retry strategy can repair permanently invalid API keys, revoked permissions, exhausted quotas, or unsupported models; those conditions must be corrected in GitHub Secrets/provider settings.
