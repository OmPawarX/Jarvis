"""Offline tests only. The app, microphone, Mac dialogs and all external actions are simulated."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import agent
import creation
import nexus
import whatsapp as wa
import whatsapp_mac as bridge
import workflows as w


class VoiceShare(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.docs = self.home / "Documents"
        self.docs.mkdir()
        self.plan = self.docs / "Plan.txt"
        self.plan.write_text("For testing only")
        self.enterContext(patch.object(w,"pending",None))
        self.enterContext(patch.object(agent,"mode","auto"))
        self.enterContext(patch.object(creation,"standard_directory",side_effect=self.home.joinpath))
        self.enterContext(patch("conversation.load",return_value={}))
        self.enterContext(patch("mac_tools.finder"))
        self.model = self.enterContext(patch.object(agent,"local_client"))
        self.mac = self.enterContext(patch.object(wa,"desktop"))
        self.mac.pick_files.return_value = [self.plan]
        self.mac.open_chat.return_value = (11,"net.whatsapp.WhatsApp")
        self.mac.attach.return_value = "verified preview"
        self.mac.send.return_value = "Requested."
        self.say = agent.process_command
        self.cmd = "Jarvis, send Plan dot txt from my Documents to Rahul on WhatsApp."

    def voice(self,*commands,wake=False,practice=False):
        mic = Mock()
        mic.calibrate.return_value = 0,48000
        mic.listen.return_value = 1,0
        mic.transcribe.side_effect = [*commands,"Stop listening."]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(practice,wake)
        return [call.args[0] for call in mic.speak.call_args_list]

    def test_voice_approved_once(self):
        replies = self.voice(self.cmd,"Attach files","Confirm send to Rahul.","Confirm send to Rahul.")
        self.mac.open_chat.assert_called_once_with("Rahul")
        self.mac.attach.assert_called_once_with(self.mac.open_chat.return_value,"Rahul",[self.plan])
        self.mac.send.assert_called_once_with(self.mac.open_chat.return_value,"Rahul",[self.plan],"verified preview")
        self.assertIn("Requested.",replies)
        self.assertIsNone(w.pending)
        self.model.assert_not_called()

    def test_missing_person(self):
        self.assertIn("Who",self.say("Send the files to someone on WhatsApp"))
        self.say("Him")
        self.mac.pick_files.assert_not_called()
        self.say("Rahul Shah")
        self.mac.pick_files.assert_called_once()
        self.mac.open_chat.assert_called_once_with("Rahul Shah")
        self.mac.attach.assert_not_called()

    def test_check_location(self):
        self.assertIn("Which folder",self.say("Send the file Plan to Maya on Whats App"))
        self.say("Documents")
        self.mac.open_chat.assert_called_once_with("Maya")
        self.mac.pick_files.assert_not_called()

    def test_compound(self):
        self.say("Open WhatsApp and send the file called Plan from Documents to Maya")
        self.mac.open_chat.assert_called_once_with("Maya")

    def test_picker_multiple(self):
        second = self.home/"Image.jpg"
        second.write_bytes(b"test")
        self.mac.pick_files.return_value=[self.plan,second]
        self.say("Send files on WhatsApp to Rahul")
        self.say("Attach files")
        self.assertEqual(self.mac.attach.call_args.args[2],[self.plan,second])
        self.mac.send.assert_not_called()

    def test_named_multiple(self):
        second = self.docs/"Slides.pdf"
        second.write_bytes(b"test")
        self.say("Send Plan and Slides dot PDF from Documents to Jo via WhatsApp")
        self.say("Attach files")
        self.assertEqual(self.mac.attach.call_args.args[2],[self.plan,second])

    def test_subfolder(self):
        folder=self.docs/"College"
        folder.mkdir()
        f=folder/"Lab.pdf"
        f.write_bytes(b"demo")
        self.say("Send Lab PDF from the College folder in Documents to Jo on WhatsApp")
        self.say("Attach files")
        self.assertEqual(self.mac.attach.call_args.args[2],[f])

    def test_picker_cancel(self):
        self.mac.pick_files.return_value=[]
        self.assertIn("Cancelled", self.say("Send a file to Amit on WhatsApp"))
        self.mac.open_chat.assert_not_called()
        self.assertIsNone(w.pending)

    def test_missing_or_ambiguous(self):
        (self.docs/"Plan.pdf").write_bytes(b"new")
        self.assertIn("More than one",self.say("Send Plan from Documents to Jo via WhatsApp"))
        self.assertIn("couldn't find",self.say("Send Notes from Documents to Jo via WhatsApp"))
        self.mac.open_chat.assert_not_called()
        self.assertIsNone(w.pending)

    def test_wrong_extension(self):
        (self.docs/"Budget.pdf.exe").write_bytes(b"dummy")
        self.say("Send Budget.pdf from Documents to Jo on WhatsApp")
        self.mac.open_chat.assert_not_called()

    def test_link_and_traversal(self):
        (self.docs/"Linked.txt").symlink_to(self.plan)
        self.say("Send Linked.txt from Documents to Jo on WhatsApp")
        self.say("Send ../Plan from Documents to Jo on WhatsApp")
        self.say("Send Plan from ../ on Desktop to Jo on WhatsApp")
        self.mac.open_chat.assert_not_called()

    def test_short_yes_or_confirm_never_sends(self):
        self.say(self.cmd)
        for word in ["Yes","Confirm","Go ahead","Confirm send to Rahul"]:
            self.say(word)
        self.mac.attach.assert_not_called()
        self.say("Attach files")
        for word in ["Yeah","Confirm","Send it","Sure","Go ahead","Confirm send"]:
            self.say(word)
        self.mac.send.assert_not_called()
        self.assertEqual(w.pending[1][0].tool,"wa_send")

    def test_wrong_person(self):
        self.voice(self.cmd,"Attach files","Confirm send to Raj","Confirm send to Rahul")
        self.mac.send.assert_not_called()

    def test_changed_before_paste(self):
        self.say(self.cmd)
        self.plan.write_text("Different")
        self.say("Attach files")
        self.mac.attach.assert_not_called()
        self.assertIsNone(w.pending)

    def test_changed_after_paste(self):
        self.say(self.cmd)
        self.say("Attach files")
        self.plan.unlink()
        self.say("Confirm send to Rahul")
        self.mac.send.assert_not_called()
        self.assertIsNone(w.pending)

    def test_manual_fallback(self):
        for outcome in (None,False):
            self.mac.attach.return_value=outcome
            self.say(self.cmd)
            reply=self.say("Attach files")
            self.assertTrue("Command V" in reply or "manually" in reply)
            self.assertIsNone(w.pending)
            self.say("Confirm send to Rahul")
        self.mac.send.assert_not_called()

    def test_cancel_and_expiry(self):
        self.voice(self.cmd,"Attach files","Cancel","Confirm send to Rahul")
        self.say(self.cmd)
        self.say("Attach files")
        w.pending=(0,w.pending[1])
        self.assertIn("expired",self.say("Confirm send to Rahul"))
        self.mac.send.assert_not_called()

    def test_other_command_disarms(self):
        self.voice(self.cmd,"Attach files","Create a file called Work in Documents","Confirm send to Rahul")
        self.mac.send.assert_not_called()

    def test_chat_practice_wake(self):
        self.voice(self.cmd,practice=True)
        self.voice("Send files on WhatsApp to Jo",wake=True)
        with patch.object(agent,"chat_reply",return_value="Chat"):
            self.voice("chat mode",self.cmd)
        self.mac.open_chat.assert_not_called()
        self.mac.pick_files.assert_not_called()

    def test_guarded_wake(self):
        self.voice(self.cmd,"Jarvis, attach files.","Confirm send to Rahul.","Jarvis, confirm send to Rahul.",wake=True)
        self.mac.send.assert_called_once()

    def test_failure_is_single_use(self):
        self.mac.send.side_effect=RuntimeError("unknown")
        self.voice(self.cmd,"Attach files","Confirm send to Rahul","Confirm send to Rahul")
        self.mac.send.assert_called_once()

    def test_message_stays_unsupported(self):
        self.say("Send a message to Rahul on WhatsApp")
        self.mac.open_chat.assert_not_called()
        self.assertIsNone(w.pending)
