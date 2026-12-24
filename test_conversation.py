import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import agent
import conversation as c
import workflows as w
import speech
import numpy as np


class Natural(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(c,"STORE",root/"phrases.json"))
        self.enterContext(patch.object(agent,"mode","auto"))
        self.enterContext(patch.object(w,"_recent",None))
        self.enterContext(patch.object(w,"pending",None))
        self.execute = Mock(return_value="ok")
        self.d = c.Dialogue()
        self.client = self.enterContext(patch.object(agent,"local_client"))
        self.client().chat.return_value.message.content = '{"document":"Dear Professor, please grant me leave."}'
        self.pages = self.enterContext(patch.object(w,"create_pages_document",return_value={"verified":True}))

    def say(self,t):
        return self.d.respond(t,self.execute)

    def test_leave(self):
        self.assertIn("Shall I",self.say("Hey Nexus, I need leave tomorrow."))
        self.execute.assert_not_called()
        self.say("Yes please.")
        self.execute.assert_called_once_with(c.CHOICES["leave request"])

    def test_hinglish(self):
        self.say("Kal chhutti chahiye")
        self.say("yes")
        self.execute.assert_called_once_with(c.CHOICES["leave request"])

    def test_spoken(self):
        self.d.respond("Can you write me a live application for tomorrow?",agent.process_command)
        self.pages.assert_called_once_with("Dear Professor, please grant me leave.")
        self.assertIn("Dear Professor",self.say("Read it back."))
        agent.process_command("Clear session memory")
        self.assertNotIn("Dear Professor",self.say("Read it back."))

    def test_expiry(self):
        with patch.object(w.time,"monotonic",return_value=100):
            self.d.respond("Draft a leave letter for tomorrow",agent.process_command)
        with patch.object(w.time,"monotonic",return_value=281):
            self.assertNotIn("Dear Professor",self.say("Read it back."))

    def test_cancel(self):
        self.say("I need the day off tomorrow")
        self.say("no")
        self.execute.assert_not_called()

    def test_teach(self):
        self.say("Learn leave request")
        self.say("College holiday")
        self.say("yes")
        self.d = c.Dialogue()
        self.assertIn("Pages", self.say("College holiday"))
        self.execute.assert_not_called()
        self.say("yes")
        self.execute.assert_called_once_with(c.CHOICES["leave request"])
        self.say("Forget shortcuts")
        self.say("yes")
        self.assertFalse(c.load())

    def test_no_save(self):
        self.say("Learn open Safari")
        self.say("Browser time")
        self.say("no")
        self.assertFalse(c.STORE.exists())

    def test_literal(self):
        value = "Write in Pages: I need leave tomorrow."
        self.say(value)
        self.execute.assert_called_once_with(value)

    def test_chat(self):
        agent.mode="chat"
        self.say("Safari kholo")
        self.execute.assert_called_once_with("Safari kholo")

    def test_common(self):
        self.say("Could you just pull up Safari for me?")
        self.execute.assert_called_once_with("Open safari")

    def test_pause(self):
        d = speech.Detector(0.0004)
        voice = np.full(800,0.01)
        for _ in range(8):
            d.feed(voice)
        for _ in range(19):
            self.assertEqual(d.feed(voice*0),"recording")
        self.assertEqual(d.feed(voice),"recording")
        self.assertEqual(d.quiet,0)
