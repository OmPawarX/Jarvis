from unittest import TestCase
from unittest.mock import Mock, patch
import sys
import agent
import workflows
import nexus


class PagesVoice(TestCase):
    def setUp(self):
        self.enterContext(patch.object(agent,"mode","auto"))
        self.chat = self.enterContext(patch.object(agent,"chat_reply"))
        self.client = self.enterContext(patch.object(agent,"local_client"))
        self.pages = self.enterContext(patch.object(workflows,"create_pages_document",return_value={"verified":True}))
        self.reply = self.client().chat.return_value
        self.reply.done_reason = "stop"
        self.reply.message.content = "Dear Professor,\nMay I take leave tomorrow?"
        self.request = "Open pages and write a live application for tomorrow and read it back to me."

    def test_actual_transcripts(self):
        for prefix in ("Next, ", "", "Next is, "):
            with self.subTest(prefix=prefix):
                voice = Mock()
                voice.calibrate.return_value=(0,48000)
                voice.listen.return_value=(1,0)
                voice.transcribe.side_effect=[prefix+self.request,"Stop listening."]
                with patch.dict(sys.modules,speech=voice):
                    nexus.voice_session(False)
                self.assertIn("a leave application for tomorrow", self.client().chat.call_args.kwargs["messages"][1]["content"])
                self.pages.assert_called_once_with(self.reply.message.content)
                self.pages.reset_mock()
                self.assertTrue(any("Dear Professor" in c.args[0] for c in voice.speak.call_args_list))
                self.chat.assert_not_called()

    def test_truncated_leave(self):
        self.reply.done_reason="length"
        result = agent.process_command(self.request)
        self.assertIn("local template",result)
        self.assertIn("[Your name]",result)
        self.assertNotIn("Dear Professor",result)

    def test_no_model(self):
        self.client().chat.side_effect=ConnectionError()
        self.assertIn("local template",agent.process_command(self.request))

    def test_finished_block(self):
        self.reply.message.content="<think>ignored</think>\nDear Team"
        agent.process_command(self.request)
        self.pages.assert_called_once_with("Dear Team")

    def test_unfinished(self):
        self.reply.message.content="<think>unfinished"
        agent.process_command("Draft a birthday invitation in Pages.")
        self.pages.assert_not_called()

    def test_literal(self):
        with patch.object(agent,"create_pages_document",return_value={"verified":True}) as create:
            agent.process_command("Write in Pages: a live application for tomorrow")
            create.assert_called_once_with("a live application for tomorrow")

    def test_custom_reason(self):
        self.reply.message.content=""
        agent.process_command("Draft a leave application for tomorrow for a wedding in Pages")
        self.pages.assert_not_called()

    def test_no_general_wake_bypass(self):
        self.assertEqual(workflows.pages_transcript("Next, close Calculator"),"Next, close Calculator")
