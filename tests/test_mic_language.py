import unittest

from finvoice.cloud import MicLanguage, transcript_uses_language_script


class MicLanguageTest(unittest.TestCase):
    def test_switch_requires_an_answer_after_the_offer(self):
        mic = MicLanguage()
        self.assertEqual(mic.update("detect", "kn-IN")["status"], "ask_to_switch")
        self.assertEqual(mic.update("detect")["status"], "ask_to_switch")
        self.assertEqual(mic.update("accept")["status"], "continue")
        self.assertEqual(mic.active, "en-IN")
        mic.finish_turn(asked_aloud=True)
        self.assertEqual(mic.update("detect", "en-IN")["status"], "awaiting_confirmation")
        self.assertEqual(mic.update("accept")["status"], "switched")
        self.assertEqual(mic.active, "kn")
        self.assertEqual(MicLanguage().active, "en-IN")

    def test_declined_language_is_not_offered_again_in_the_session(self):
        mic = MicLanguage()
        mic.update("detect", "ta-IN")
        mic.finish_turn(asked_aloud=True)
        self.assertEqual(mic.update("keep")["status"], "kept")
        self.assertEqual(mic.update("detect", "ta-IN")["status"], "continue")
        self.assertEqual(mic.update("detect", "hi-IN")["status"], "ask_to_switch")
        self.assertEqual(mic.active, "en-IN")

    def test_interrupted_offer_cannot_be_accepted(self):
        mic = MicLanguage()
        self.assertEqual(mic.update("detect", "fr")["status"], "continue")
        mic.update("detect", "mr-IN")
        mic.finish_turn(asked_aloud=False)
        self.assertEqual(mic.update("accept")["status"], "continue")
        self.assertEqual(mic.active, "en-IN")

    def test_transcript_can_be_tagged_when_the_audio_service_omits_its_language(self):
        self.assertTrue(transcript_uses_language_script("ನನ್ನ ಹೂಡಿಕೆಗಳು", "kn"))
        self.assertTrue(transcript_uses_language_script("ನನ್ನ RELIANCE ಷೇರುಗಳು", "kn"))
        self.assertFalse(transcript_uses_language_script("Yes, please", "kn"))
