"""Transcripts from V2.5, tested without real audio or a Mac."""
from unittest import TestCase
from unittest.mock import Mock, patch
from collections import deque
import json
import agent, conversation, workflows as w, nexus, sys


class Followups(TestCase):
    def setUp(self):
        for obj,name,value in ((agent,'mode','auto'),(agent,'target',None),
            (agent,'chat_log',deque(maxlen=6)),(w,'pending',None),(w,'_recent',None)):
            self.enterContext(patch.object(obj,name,value))
        self.enterContext(patch.object(conversation,"load",return_value={}))
        self.d=conversation.Dialogue()
        self.client=self.enterContext(patch.object(agent,"local_client"))
        self.close=self.enterContext(patch.object(agent,"close_application",return_value="Closed"))
        self.pages=self.enterContext(patch.object(w,"create_pages_document",return_value={"verified":True}))
        self.answer=self.client.return_value.chat.return_value
        self.answer.done_reason="stop"
        self.answer.message.content='{"document":"Dear Professor, I request leave."}'

    def say(self,text):
        return self.d.respond(text,agent.process_command)

    def test_actual_followup(self):
        self.say("I need leave tomorrow")
        self.say("Yeah?")
        self.assertIn("Dear Professor", self.say("Can you read it for me?"))
        self.assertEqual(self.client.return_value.chat.call_count,1)
        self.assertIn("Did you", self.say("Get back to me."))
        self.assertIn("Dear Professor", self.say("yes"))

    def test_actual_close(self):
        self.say("Can you close the pages for me?")
        self.close.assert_called_once_with("pages")

    def test_ambiguous_quit(self):
        self.assertIn("Which app",self.say("I think it's currently running in the background on desktop. Please close it."))
        self.close.assert_not_called()

    def test_missed_then_yes(self):
        mic = Mock()
        mic.calibrate.return_value=(0,48000)
        mic.listen.return_value=(1,0)
        mic.transcribe.side_effect=["I need leave tomorrow.","","","","","You","Yeah?","Can you read it for me?","Stop listening."]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False)
        self.pages.assert_called_once()
        output=[c.args[0] for c in mic.speak.call_args_list]
        self.assertEqual(sum("confirm or cancel" in line for line in output),1)
        self.assertTrue(any("Dear Professor" in line for line in output))

    def test_expiry_new_command(self):
        self.d.waiting=(0,"execute","Open Calculator")
        self.say("Can you close Pages for me?")
        self.close.assert_called_once_with("pages")

    def test_expiry_yes(self):
        self.d.waiting=(0,"execute","Close Calculator")
        self.assertIn("expired",self.say("yeah"))
        self.close.assert_not_called()

    def test_indirect(self):
        for text in ("I won't be attending college tomorrow.","I can't go to college tomorrow, I'll make an application."):
            self.answer.message.content=json.dumps(dict(intent="offer_leave",reply=""))
            self.assertIn("tomorrow", self.say(text))
            self.pages.assert_not_called()
            self.say("cancel")
        self.say("I'm going to miss my lectures tomorrow")
        self.answer.message.content='{"document":"My letter"}'
        self.say("Yeah?")
        self.pages.assert_called_once_with("My letter")

    def test_chat_only(self):
        self.say("Chat mode")
        self.answer.message.content='{"intent":"offer_leave","reply":""}'
        self.say("I will miss school.")
        self.assertIsNone(w.pending)

    def test_no_arbitrary_action(self):
        self.answer.message.content='{"intent":"close","reply":"Pages"}'
        self.say("Something else")
        self.close.assert_not_called()
        self.assertIsNone(w.pending)

    def test_json_reply(self):
        self.answer.message.content='{"intent":"reply","reply":"A short answer."}'
        self.assertEqual(self.say("Explain the concept"),"A short answer.")
