import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch, Mock
from pathlib import Path
import agent
import workflows as w
import nexus


class Workflows(TestCase):
    def setUp(self):
        w.reset()
        self.addCleanup(w.reset)
        self.enterContext(patch.object(agent,"mode","auto"))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))/"NexusFiles"
        self.enterContext(patch.object(w.mac,"ROOT",self.root))
        self.client = self.enterContext(patch.object(agent,"local_client"))
        self.response = self.client().chat.return_value
        self.response.message.content = "Dear Professor,\nPlease grant me leave tomorrow."
        self.pages = self.enterContext(patch.object(w,"create_pages_document",return_value={"verified":True}))
        self.shell = self.enterContext(patch.object(w.subprocess,"run"))
        self.say = agent.process_command

    def test_draft(self):
        answer = self.say("Nexus, open Pages and write a leave application for tomorrow and read it back to me.")
        self.pages.assert_called_once_with(self.response.message.content)
        self.assertIn("Dear Professor",answer)

    def test_no_false_success(self):
        self.pages.return_value = {"verified":False}
        answer = self.say("Draft a letter in Pages and read it aloud.")
        self.assertIn("couldn't verify",answer)
        self.assertNotIn("Dear Professor",answer)

    def test_truncation(self):
        self.response.done_reason="length"
        self.say("Draft an invitation in Pages")
        self.pages.assert_not_called()

    def test_literal(self):
        with patch.object(agent,"create_pages_document",return_value={"verified":True}) as write:
            self.say("Write in Pages: My application is ready.")
            write.assert_called_once_with("My application is ready.")
        self.client().chat.assert_not_called()

    def test_voice_search(self):
        mic = Mock()
        mic.calibrate.return_value=(0,48000)
        mic.listen.return_value=(1,0)
        mic.transcribe.side_effect=["Nexus, open Safari and search for AI internships.", "Nexus, confirm.", "stop listening"]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False,True)
        self.shell.assert_called_once()
        self.assertEqual(self.shell.call_args.args[0],["/usr/bin/open","-b","com.apple.Safari","https://www.google.com/search?q=AI+internships"])

    def test_cancel(self):
        self.say("Search for C++ & Python in Safari")
        self.shell.assert_not_called()
        self.say("Cancel")
        self.say("Confirm")
        self.shell.assert_not_called()

    def test_expired(self):
        with patch.object(w.time,"monotonic",return_value=0):
            self.say("Open Safari and search for AI")
        with patch.object(w.time,"monotonic",return_value=100):
            self.say("confirm")
        self.shell.assert_not_called()

    def test_interrupted(self):
        self.say("Search Safari for AI")
        self.say("Are you there?")
        self.say("Confirm")
        self.shell.assert_not_called()

    def test_create(self):
        self.say("Nexus, create a folder called College and save a note called Plan inside it saying Study at five.")
        self.assertEqual((self.root/"College/Plan.txt").read_text(),"Study at five.")
        self.say("Create folder College and save note Plan saying Replacement")
        self.assertEqual((self.root/"College/Plan.txt").read_text(),"Study at five.")

    def test_escape(self):
        self.say("Create folder ../Away and save note Plan saying Hello")
        self.assertFalse((self.root.parent/"Away").exists())

    def test_find(self):
        self.root.mkdir()
        path = self.root/"Om Resume.pdf"
        path.touch()
        self.say("Find my resume and show it in Finder.")
        self.shell.assert_called_once()
        self.assertEqual(self.shell.call_args.args[0],["/usr/bin/open","-R",str(path)])

    def test_ambiguous(self):
        self.root.mkdir()
        for name in ("Resume1.pdf","Resume2.pdf"):
            (self.root/name).touch()
        self.assertIn("2 matches",self.say("Find my resume"))
        self.shell.assert_not_called()

    def test_model(self):
        self.response.message.content='{"steps":["volume","battery"]}'
        with patch.object(w.mac,"system",side_effect=["30%","72%"]) as system:
            self.assertEqual(self.say("Plan a check of volume and battery"),"30% 72%")
            self.assertEqual([a.args[0] for a in system.call_args_list],["check volume","check battery"])

    def test_unsupported(self):
        for plan in ('{"steps":["shell"]}','{"steps":["search"]}','{"steps":["pages"]}','{"steps":["volume","delete"]}',"hi"):
            self.response.message.content=plan
            self.say("Plan a battery check")
            self.assertIsNone(w.pending)
        self.pages.assert_not_called()
        self.shell.assert_not_called()

    def test_chat(self):
        with patch.object(agent,"chat_reply",return_value="Chat"):
            self.say("Chat mode")
            self.say("Open Safari and search for AI")
            self.assertIsNone(w.pending)
        self.shell.assert_not_called()

    def test_copy_note(self):
        self.say("Create folder College and save note Plan saying Open Safari and search for Python.")
        answer = self.say("Copy note Plan from College into Pages and read it back to me.")
        self.pages.assert_called_once_with("Open Safari and search for Python.")
        self.assertIn("Open Safari",answer)
        self.assertTrue((self.root/"College/Plan.txt").exists())
        self.client().chat.assert_not_called()
        self.shell.assert_not_called()
        self.assertIsNone(w.pending)

    def test_missing_note(self):
        self.say("Copy note Plan into Pages")
        self.pages.assert_not_called()

    def test_explicit_model_draft(self):
        self.client().chat.side_effect=[Mock(message=Mock(content='{"steps":["draft","pages"]}')), self.response]
        self.assertIn("confirm",self.say("Plan a task to draft a short letter in Pages"))
        self.pages.assert_not_called()
        self.say("confirm")
        self.pages.assert_called_once()
