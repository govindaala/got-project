# GOT AI Podcast Live

An isolated podcast module. It does not change or import the existing Shorts pipeline.

## Roles
- Gemini is one of two English-speaking co-hosts; both use Indian English (en-IN).
- NVIDIA Nemotron is the other English-speaking co-host and can request fresh research.
- Exa Search supplies current web research when either speaker requests it.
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
4. Each TTS provider gets its own bounded request retries; if all eligible providers fail, the complete provider chain is retried with increasing waits. This can pause preparation if credentials or provider configuration are permanently invalid.
5. The configured Magpie voices are Hindi voices. For `en-IN` or `en-US`, NVIDIA is skipped and Gemini is the fallback after Edge.

## Required GitHub secrets
Configure these in the existing `YT_TOKEN_ID` Environment unless noted:
- `GEMINI_API_KEY` (repository or environment secret; used for text generation and Gemini TTS, not Hindi translation)
- `NVIDIA_API_KEY` (used for NVIDIA text, image generation, and Magpie TTS)
- `EXA_AI` (workflow maps this to `EXA_API_KEY`)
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
- The Live frame has two fixed columns (GEMINI and NVIDIA). Each column shows that speaker's own Hindi translation; the latest turns roll upward within that speaker's column.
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


## Profile-only English Live with Hindi speaker panels

- Spoken dialogue is fixed to Indian English (en-IN) for Gemini and NVIDIA. Hindi is never used for TTS.
- Each completed turn is translated to Hindi. The two panels refresh independently at the moment that speaker's audio turn begins, keeping captions aligned to the dialogue order.
- Profile Live comments are polled read-only from that exact personal Profile Live video ID, including pagination. New comment IDs are deduplicated and queued for the next AI turn. The poller retries errors indefinitely with backoff; it never blocks audio generation or RTMP writing.
- No YouTube or Facebook Page endpoint, upload, or fallback is used. The workflow enables only Facebook Profile Live.
- Prebuffer remains 25% by default.
- Hindi captions use Gemini as the primary English-to-Hindi translator, with a strict full-meaning, natural Indian Hindi / Devanagari prompt. The existing `GEMINI_API_KEY` is reused; no additional credential is required. If Gemini translation is unavailable or returns invalid Hindi, the local Argos Translate model is used as an offline fallback. Translation runs alongside TTS, and each turn is queued only after its caption is ready. Set `GEMINI_TRANSLATION_MODEL` to override the translation model; otherwise the configured `GEMINI_MODEL` is reused.


## Hindi translation quality and fallback

- `podcast/translation.py` uses Gemini first for fluent, context-aware Hindi captions in Devanagari.
- The existing `GEMINI_API_KEY` is reused. `GEMINI_TRANSLATION_MODEL` optionally overrides the translation model; otherwise `GEMINI_MODEL` is used.
- Gemini translation has bounded retries. If the provider is unavailable, or its response is not valid Hindi, the worker falls back to the local Argos English-to-Hindi model.
- Argos is cached by GitHub Actions and is a resilience fallback, not the preferred quality path. Its translations may be less fluent and should be reviewed for important names and terminology.
- The workflow preflights the Noto Sans Devanagari font and FFmpeg `drawtext` shaping support before starting the podcast.

## Retry and failure isolation

- Gemini/NVIDIA dialogue generation and Exa research retry errors with increasing delays; incomplete AI responses are regenerated.
- TTS tries Edge, eligible NVIDIA Magpie, and Gemini. If all eligible providers fail, it repeats the provider cycle.
- Profile Live comments retry independently forever with backoff. Comment permission errors do not stop the podcast.
- RTMP audio reconnects independently.
- Profile Live creation is a non-idempotent Meta POST: it must not be blindly repeated after an ambiguous network timeout, because Meta may already have created a public Live object. Check the Meta profile before manually retrying a run if creation status is uncertain.
- No retry strategy can repair permanently invalid API keys, revoked permissions, exhausted quotas, or unsupported models; those conditions must be corrected in GitHub Secrets/provider settings.
