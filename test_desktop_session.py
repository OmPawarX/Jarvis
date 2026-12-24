"""Regression checks for spoken app state, document follow-ups and immediate local actions."""
from collections import deque
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch,Mock

import actions, agent, app_state, calculator, creation, desktop, mac_tools, nexus, workflows as w


LOOP = "I can't perform calculations. Please ask me to do math problems in English."
REQUEST = "Now take a blank document and write an application in it that I can't come to college tomorrow."


class DesktopSession(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in creation.STANDARD:
            (self.home/folder).mkdir()
        self.enterContext(patch.object(creation,"standard_directory",side_effect=self.home.joinpath))
        self.enterContext(patch.object(mac_tools,"ROOT",self.home/"NexusFiles"))
        self.enterContext(patch.object(mac_tools,"finder"))
        self.enterContext(patch.object(mac_tools,"_listing",None))
        self.enterContext(patch.object(actions,"review_local",False))
        self.enterContext(patch.object(agent,"mode","auto"))
        self.enterContext(patch.object(agent,"target",None))
        self.enterContext(patch.object(agent,"chat_log",deque(maxlen=6)))
        self.enterContext(patch.object(w,"pending",None))
        self.enterContext(patch.object(w,"_recent",None))
        self.enterContext(patch.object(app_state,"_recent",None))
        self.enterContext(patch("conversation.load",return_value={}))
        self.calc = dict(name="Calculator",pid=19,bundle_id="com.apple.calculator",
                         path="/System/Applications/Calculator.app",active=False,hidden=False)
        self.pages = dict(name="Pages",pid=53,bundle_id="com.apple.iWork.Pages",
                          path="/Applications/Pages.app",active=True,hidden=False)
        self.apps = self.enterContext(patch.object(app_state,"snapshot",return_value=[self.calc,self.pages]))
        self.shell = self.enterContext(patch.object(desktop.subprocess,"run"))
        self.ui = Mock()
        self.enterContext(patch.dict(sys.modules,ui_control=self.ui))
        self.ui.AXIsProcessTrusted.return_value=False
        self.ui.get_active_application.return_value=self.pages
        self.client = self.enterContext(patch.object(agent,"local_client"))
        self.chat = self.client.return_value.chat
        self.chat.return_value.done_reason="stop"
        self.write = self.enterContext(patch.object(w,"create_pages_document",return_value={"verified":True}))
        self.say = agent.process_command

    def voice(self,*turns):
        mic=Mock()
        mic.calibrate.return_value=0,48000
        mic.listen.return_value=1,0
        mic.transcribe.side_effect=[*turns,"Stop listening."]
        mic.speak.return_value=True
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False)
        return [c.args[0] for c in mic.speak.call_args_list]

    def test_exact_status_transcripts(self):
        replies=self.voice("Calculator.","Can you tell me if the calculator is open or closed?",
                           "I mean the calculator application is open or closed.","Yeah, I'm asking that only.")
        self.assertEqual(replies.count("Calculator is open in the background."),4)
        self.chat.assert_not_called()
        self.shell.assert_not_called()

    def test_status_fresh(self):
        self.assertIn("in front",self.say("Is Pages open?"))
        self.apps.return_value=[]
        self.assertIn("closed",self.say("Is it still running?"))
        self.assertIn("closed",self.say("Is the calculator closed?"))
        self.assertEqual(self.apps.call_count,3)
        self.chat.assert_not_called()

    def test_any_app(self):
        self.apps.return_value=[dict(self.pages,name="My College Studio",path="/Applications/My College Studio.app")]
        self.assertIn("open",self.say("Is My College Studio currently open?"))
        self.assertIn("My College Studio",self.say("What apps are open?"))
        self.chat.assert_not_called()

    def test_hidden_and_minimized(self):
        self.pages["hidden"]=True
        self.assertIn("hidden",self.say("Is Pages running?"))
        with patch.object(app_state,"window_state",return_value="minimized"):
            self.assertIn("minimized",self.say("Is Calculator open or not?"))

    def test_unknown_state_never_guesses(self):
        self.apps.side_effect=OSError()
        self.assertIn("couldn't read",self.say("Check if Calculator is open"))
        self.chat.assert_not_called()

    def test_already_active(self):
        with patch.object(app_state,"window_state",return_value="normal"):
            self.assertIn("in front",self.say("Open Pages"))
        self.shell.assert_not_called()
        self.assertEqual(agent.target["pid"],53)

    def test_restore_single_window(self):
        self.ui.AXIsProcessTrusted.return_value=True
        self.ui.get_attribute.side_effect=lambda _,k: {"AXWindows":[7],"AXRole":"AXWindow","AXMinimized":True}.get(k)
        ax=Mock()
        ax.AXUIElementSetAttributeValue.return_value=0
        with patch.dict(sys.modules,ApplicationServices=ax):
            self.assertEqual(desktop.open_application("Calculator")["pid"],19)
        ax.AXUIElementSetAttributeValue.assert_called_once_with(7,"AXMinimized",False)
        self.assertEqual(self.shell.call_args.args[0],["/usr/bin/open",self.calc["path"]])

    def test_switch_keeps_pid(self):
        self.ui.get_active_application.return_value=self.calc
        self.assertIn("in front",self.say("Switch to Calculator"))
        self.assertEqual(agent.target["pid"],19)
        self.assertEqual(self.shell.call_args.args[0],["/usr/bin/open",self.calc["path"]])

    def test_new_instance_only_if_closed(self):
        self.apps.return_value=[]
        self.assertIn("Opened",self.say("Open Pages"))
        self.assertEqual(self.shell.call_args.args[0],["/usr/bin/open","-a","Pages"])

    def test_calculator_ready(self):
        self.calc["active"]=True
        self.ui.get_active_application.return_value=self.calc
        snap={"application":self.calc,"elements":[{"role":"AXButton","label":"0"}]}
        self.ui.inspect_active_application.side_effect=[RuntimeError("Window still loading"),snap]
        with patch.object(app_state,"window_state",return_value="normal"):
            self.assertIs(calculator.focus_calculator(),snap)
        self.shell.assert_not_called()
        self.ui.press_sequence.assert_not_called()

    def test_follow_up_on_already_open_pages_and_export(self):
        self.chat.return_value.message.content='{"document":"Dear Professor, I request leave from college tomorrow."}'
        with patch.object(app_state,"window_state",return_value="normal"):
            replies=self.voice("Open Pages.",REQUEST,"Read it back.","Save the draft as Leave in Documents.")
        self.shell.assert_not_called()
        self.chat.assert_called_once()
        self.assertIn("cannot attend college",self.chat.call_args.kwargs["messages"][-1]["content"])
        self.write.assert_called_once()
        self.assertEqual((self.home/"Documents"/"Leave.txt").read_text(),self.write.call_args.args[0])
        self.assertTrue(any("drafting your application" in line for line in replies))
        self.assertTrue(any("application is ready" in line for line in replies))
        self.assertTrue(any("Dear Professor" in line for line in replies))
        self.assertNotIn("confirm"," ".join(replies).lower())

    def test_refusal_not_written(self):
        self.chat.return_value.message.content=json.dumps(dict(document=LOOP))
        reply=self.say(REQUEST)
        self.assertIn("local template",reply)
        self.assertIn("attend college tomorrow", self.write.call_args.args[0])
        self.assertNotIn(LOOP,self.write.call_args.args[0])

    def test_bad_model_retry_has_no_history(self):
        agent.chat_log.append(("previous question","previous answer"))
        self.chat.side_effect=[
            Mock(done_reason="stop",message=Mock(content=json.dumps(dict(intent="reply",reply=LOOP)))),
            Mock(done_reason="stop",message=Mock(content=json.dumps(dict(intent="reply",reply="Plants need light."))))]
        self.assertEqual(self.say("What do plants need?"),"Plants need light.")
        self.assertEqual(len(self.chat.call_args_list[1].kwargs["messages"]),2)
        self.assertNotIn(LOOP,str(agent.chat_log))

    def test_persistent_bad_model_reply(self):
        self.chat.return_value.message.content=json.dumps(dict(intent="reply",reply=LOOP))
        result=self.say("Explain photosynthesis")
        self.assertNotIn(LOOP,result)
        self.assertEqual(self.chat.call_count,2)
        self.assertFalse(agent.chat_log)

    def test_negative_open(self):
        self.assertIn("open Pages",self.say("Can you not open the pages?"))
        self.say("No")
        self.say("Don't open Pages")
        self.shell.assert_not_called()
        self.chat.assert_not_called()

    def test_direct_without_approval(self):
        replies=self.voice("Create a folder called College on Desktop",
                           "Create a file in College on my Desktop", "Call it Test")
        self.assertTrue((self.home/"Desktop"/"College"/"Test.txt").is_file())
        self.assertNotIn("confirm"," ".join(replies).lower())
        self.assertIsNone(w.pending)

    def test_list(self):
        location=self.home/"Desktop"
        (location/"College").mkdir()
        (location/".hidden").touch()
        (location/"Linked").symlink_to(self.home/"Documents")
        for i in range(8):
            (location/f"Test{i}.txt").touch()
        out=StringIO()
        with patch("sys.stdout",out):
            spoken=self.say("Can you list files on my Desktop?")
        self.assertIn("Test7.txt",out.getvalue())
        self.assertNotIn("Test7.txt",spoken)
        self.assertNotIn("Linked",out.getvalue())
        self.assertNotIn(".hidden",out.getvalue())
        self.assertIn("College",spoken)
        self.assertIn("Test7.txt",self.say("Next files"))
        self.assertIn("Test2.txt",self.say("What files are there on my desktop?"))
        self.chat.assert_not_called()

    def test_file_listing_locations(self):
        for label in creation.STANDARD:
            (self.home/label/(label+"Example.pdf")).touch()
            self.assertIn(label+"Example.pdf",self.say("List files in "+label))
        self.assertFalse((self.home/"NexusFiles").exists())

    def test_insufficient_permission(self):
        with patch.object(Path,"iterdir",side_effect=PermissionError):
            self.assertIn("denied",self.say("Show all files on desktop"))

    def test_no_access_in_chat(self):
        self.say("chat mode")
        with patch.object(agent,"chat_reply",return_value="conversation"):
            self.say("List files on Desktop")
            self.say("Is Pages open")
        self.apps.assert_not_called()
        self.assertIsNone(mac_tools._listing)
