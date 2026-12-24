import sys
from unittest import TestCase
from unittest.mock import Mock, patch
import tempfile
from pathlib import Path
import agent, workflows as w, mac_tools as m, nexus, speech


class Jarvis(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))/"NexusFiles"
        self.enterContext(patch.object(m,"ROOT",self.root))
        self.enterContext(patch.object(w,"pending",None))
        self.enterContext(patch.object(agent,"mode","auto"))
        self.client=self.enterContext(patch.object(agent,"local_client"))
        self.model=self.client.return_value.chat.return_value
        self.model.done_reason="stop"
        self.say=agent.process_command

    def setup_move(self):
        self.say("Jarvis, create folder College")
        self.say("Save note Plan saying Study")
        self.src=self.root/"Plan.txt"
        self.dst=self.root/"College"/"Plan.txt"
        self.assertIn("confirm",self.say("Move note Plan to College"))
        self.assertTrue(self.src.is_file())
        self.assertFalse(self.dst.exists())

    def test_confirm(self):
        self.setup_move()
        self.say("yes")
        self.assertTrue(self.src.exists())
        self.say("Jarvis, confirm.")
        self.assertFalse(self.src.exists())
        self.assertEqual(self.dst.read_text(),"Study")
        self.assertIsNone(w.pending)

    def test_cancel(self):
        self.setup_move()
        self.say("no")
        self.say("confirm")
        self.assertTrue(self.src.is_file())

    def test_changed(self):
        self.setup_move()
        self.src.write_text("Changed")
        self.say("confirm")
        self.assertTrue(self.src.is_file())
        self.assertFalse(self.dst.exists())

    def test_collision(self):
        self.setup_move()
        self.dst.write_text("existing")
        self.say("confirm")
        self.assertEqual(self.dst.read_text(),"existing")
        self.assertTrue(self.src.exists())

    def test_link(self):
        self.say("Create folder College")
        (self.root/"Plan.txt").symlink_to(self.root.parent/"demo")
        self.say("Move note Plan to College")
        self.assertIsNone(w.pending)

    def test_external(self):
        self.assertIn("Nothing was sent",self.say("Send my resume to Rahul on WhatsApp"))
        self.assertIn("can't delete",self.say("Delete file plan.txt"))
        self.client.assert_not_called()

    def test_structured(self):
        self.model.message.content='{"intent":"create_folder","reply":"College"}'
        self.assertIn("confirm",self.say("I could use a folder called College"))
        self.assertFalse(self.root.exists())
        self.say("confirm")
        self.assertTrue((self.root/"College").is_dir())

    def test_invented(self):
        self.model.message.content='{"intent":"finder","reply":"Tax returns"}'
        self.say("Where is my resume?")
        self.assertIsNone(w.pending)

    def test_false_success(self):
        self.model.message.content='{"intent":"reply","reply":"I sent your file."}'
        self.assertIn("haven't taken",self.say("Did it work?"))

    def test_garbled(self):
        mic=Mock()
        mic.calibrate.return_value=(0,48000)
        mic.listen.return_value=(1,0)
        mic.transcribe.side_effect=[speech.Unclear(),speech.Unclear(),"stop listening"]
        with patch.dict(sys.modules,speech=mic),patch.object(nexus,"process_command") as do:
            nexus.voice_session(False)
            do.assert_not_called()
        self.assertEqual(mic.speak.call_count,3)

    def test_wake(self):
        mic=Mock()
        mic.calibrate.return_value=(0,48000)
        mic.listen.return_value=(1,0)
        mic.transcribe.side_effect=["Create folder Skipped","Jarvis, create folder Demo","stop listening"]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False,True)
        self.assertFalse((self.root/"Skipped").exists())
        self.assertTrue((self.root/"Demo").exists())
