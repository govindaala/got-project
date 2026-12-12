# GOT AI Podcast Live

An isolated podcast module. It does not change or import the existing Shorts pipeline.

## Roles
- Gemini is the Hindi host and drives the conversation.
- NVIDIA Nemotron is the independent guest and can request fresh research.
- Exa Search supplies current web research when either speaker requests it.
- Microsoft Edge TTS is the primary speech provider for every new audio chunk.\n- If Edge fails on a chunk, NVIDIA Magpie Hindi TTS is tried for that same chunk; if NVIDIA also fails, Gemini TTS is tried. The next chunk always starts again with Edge.
- FFmpeg sends one composed live feed to YouTube and every Facebook Page returned by the configured Facebook user token. Profile destinations are deliberately excluded.

## Workflow
Open **Actions → GOT AI Podcast Live → Run workflow**.
- First run with `go_live=false`: API/text dry-run plus two TTS voice tests; no broadcast is created. On success, GitHub uploads `got-ai-podcast-voice-test` with one WAV sample per speaker.
- Set `go_live=true` only after the dry-run succeeds. The default live duration is 10 minutes (configurable from 1–180 minutes).
- A live run requires both the configured Facebook Page and YouTube OAuth setup. It does not start a Facebook-only stream.
- The full episode audio is generated and saved before either platform's Live session is created. The personal Facebook Profile option is disabled.
- Gemini, NVIDIA text, Exa, and TTS calls retry transient 408/429/5xx and network errors with provider reset headers/backoff. Permanent 4xx/configuration errors stop and are logged.
- NVIDIA Magpie Hindi TTS is tried first; on a permanent voice/provider failure, the worker tries an alternate NVIDIA voice and then Google Cloud Hindi TTS using the existing `JSON1` + `YT_TOKEN` OAuth credentials. Google Cloud Text-to-Speech must be enabled in the OAuth client's Cloud project.
- The default topic is: **आर्टिफिशियल इंटेलिजेंस भविष्य के लिए क्यों खतरनाक है?**

## Required GitHub secrets
Configure these in the existing `YT_TOKEN_ID` Environment unless noted:
- `GEMINI_API_KEY` (repository or environment secret)
- `NVIDIA_API_KEY`
- `EXA_AI` (workflow maps this to `EXA_API_KEY`)
- `FB_TOKEN` (user token with Page discovery and Page Live Video permissions)
- `JSON1` (Google OAuth client JSON)
- `YT_TOKEN` or `YT_TOKEN_JSON` (refresh token)

The worker discovers all Pages exposed by `GET /me/accounts` and uses each Page's own access token. It never creates a profile live video. A Page that rejects Live Video creation is reported and skipped; at least one Page and YouTube must be ready for a useful multi-destination stream.

## Important limits
- A successful Facebook video upload does not prove that Page Live Video permission is granted. The Meta Page Live Video endpoint and account/Page eligibility are checked when a live run starts.
- The Gemini TTS model and selected prebuilt voices must be available to the configured `GEMINI_API_KEY`; text-generation access alone does not guarantee TTS access. TTS fallback is exercised in the normal dry-run before you enable a public broadcast.
- The YouTube OAuth refresh token must include the `https://www.googleapis.com/auth/youtube` scope. Google OAuth is still required for YouTube Live, but not for Gemini TTS. See `YOUTUBE_OAUTH_SETUP.md`.
- Meta's published Live eligibility rules require the account to be at least 60 days old and each Page to have at least 100 followers. The token must also expose the Pages and permit Page Live Video creation.
- The existing `NVIDIA_API_KEY` is reused for the hosted Magpie Speech NIM endpoint; no separate NVIDIA TTS key is configured. The function ID defaults to NVIDIA's published Magpie Multilingual endpoint and can be overridden with `NVIDIA_TTS_FUNCTION_ID`.
- GitHub Actions is a temporary runner. A single run is capped at 180 minutes here; it is not an always-on streaming host.
- The live frame is a branded title card with live conversation audio. Animated talking avatars and speaker captions are a later visual enhancement.
- Do not add API keys to source files or print them in logs.
