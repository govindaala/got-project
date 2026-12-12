import unittest
from unittest.mock import Mock, patch

from worker import edge_tts_mp3, tts_chunk_pcm, tts_pcm, _tts_http_post
from prosody import silence_pcm


class NoAudioReceived(Exception):
    pass


def raise_no_audio(coroutine):
    coroutine.close()
    raise NoAudioReceived("no audio returned")


class TTSFallbackTests(unittest.TestCase):
    @patch("worker.time.sleep")
    @patch("worker.asyncio.run", side_effect=raise_no_audio)
    def test_edge_no_audio_is_not_retried(self, _run, sleep):
        with self.assertRaises(NoAudioReceived):
            edge_tts_mp3("यह वाक्य है।", "hi-IN-SwaraNeural")
        sleep.assert_not_called()

    @patch("worker.gemini_tts_wav")
    @patch("worker.wav_to_pcm", return_value=b"nvidia-pcm")
    @patch("worker.nvidia_tts_wav", return_value=b"RIFF-nvidia-wav")
    @patch("worker.edge_tts_mp3", side_effect=RuntimeError("Edge no audio"))
    def test_edge_failure_uses_nvidia_and_does_not_call_gemini(
        self, _edge, nvidia, _decode, gemini
    ):
        pcm = tts_chunk_pcm("यह हिंदी वाक्य है।", "HOST", language="hi-IN")
        self.assertEqual(pcm, b"nvidia-pcm")
        nvidia.assert_called_once()
        gemini.assert_not_called()

    @patch("worker.wav_to_pcm", return_value=b"gemini-pcm")
    @patch("worker.gemini_tts_wav", return_value=b"RIFF-gemini-wav")
    @patch("worker.nvidia_tts_wav", side_effect=RuntimeError("NVIDIA HTTP 400"))
    @patch("worker.edge_tts_mp3", side_effect=RuntimeError("Edge no audio"))
    def test_gemini_is_used_only_after_edge_and_nvidia_fail(
        self, _edge, nvidia, gemini, _decode
    ):
        pcm = tts_chunk_pcm("यह हिंदी वाक्य है।", "GUEST", language="hi-IN")
        self.assertEqual(pcm, b"gemini-pcm")
        nvidia.assert_called_once()
        gemini.assert_called_once()

    @patch("worker.build_prosody_plan", return_value=[{"text":"पहला हिस्सा।","emotion":"neutral","tone":"conversational","pause_ms":300,"pause_reason":"sentence"},{"text":"दूसरा हिस्सा।","emotion":"neutral","tone":"conversational","pause_ms":300,"pause_reason":"sentence"}])
    @patch("worker.wav_to_pcm", side_effect=[b"nvidia-pcm", b"edge-pcm"])
    @patch("worker.nvidia_tts_wav", return_value=b"RIFF-nvidia-wav")
    @patch("worker.edge_tts_mp3", side_effect=[RuntimeError("Edge no audio"), b"edge-mp3"])
    @patch("worker.gemini_tts_wav")
    def test_next_chunk_starts_again_with_edge(
        self, gemini, edge, _nvidia, _decode, _plan
    ):
        pcm = tts_pcm("दो हिस्सों का टेक्स्ट", "HOST", language="hi-IN")
        self.assertEqual(pcm, b"nvidia-pcm" + silence_pcm(300) + b"edge-pcm")
        self.assertEqual(edge.call_count, 2)
        gemini.assert_not_called()

    @patch("worker.gemini_tts_wav", return_value=b"RIFF-gemini-wav")
    @patch("worker.wav_to_pcm", return_value=b"gemini-pcm")
    @patch("worker.nvidia_tts_wav")
    @patch("worker.edge_tts_mp3", side_effect=RuntimeError("Edge no audio"))
    def test_non_hindi_skips_hindi_only_nvidia_voice(
        self, _edge, nvidia, _decode, _gemini
    ):
        pcm = tts_chunk_pcm("This is an English sentence.", "HOST", language="en-IN")
        self.assertEqual(pcm, b"gemini-pcm")
        nvidia.assert_not_called()

    @patch("worker.time.sleep")
    @patch("worker.requests.post")
    def test_tts_http_retries_transient_503_only_once(self, post, sleep):
        failed = Mock(ok=False, status_code=503, text="busy", headers={})
        success = Mock(ok=True)
        post.side_effect = [failed, success]
        self.assertIs(
            _tts_http_post("https://example.test", headers={}, label="TEST"),
            success,
        )
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(5)

    @patch("worker.time.sleep")
    @patch("worker.requests.post")
    def test_tts_http_does_not_retry_permanent_400(self, post, sleep):
        bad = Mock(ok=False, status_code=400, text="invalid input", headers={})
        post.return_value = bad
        with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
            _tts_http_post("https://example.test", headers={}, label="TEST")
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
