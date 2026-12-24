from unittest import TestCase
from unittest.mock import patch,Mock
from pathlib import Path
import actions, agent, workflows, nexus, mac_tools
import tempfile,sys

class Folder(TestCase):
    def setUp(self):
        self.enterContext(patch.object(actions,"review_local",True))
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))/"NexusFiles"
        self.enterContext(patch.object(mac_tools,"ROOT",self.root))
        self.enterContext(patch.object(workflows,"pending",None))
        self.enterContext(patch.object(agent,"mode","auto"))
        self.client=self.enterContext(patch.object(agent,"local_client"))

    def test_turns(self):
        mic=Mock()
        mic.calibrate.return_value=(0,48000)
        mic.listen.return_value=(1,0)
        mic.transcribe.side_effect=["Jarvis, can you create a new folder for me?", "Call it College.", "Yes.", "Stop listening."]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False)
        self.assertTrue((self.root/"College").is_dir())
        self.client.assert_not_called()

    def test_cancel(self):
        agent.process_command("Create a folder")
        agent.process_command("College")
        agent.process_command("cancel")
        self.assertFalse(self.root.exists())

    def test_finder(self):
        self.assertIn("Created",agent.process_command("Could you create a folder in Finder called College?"))
        self.assertTrue((self.root/"College").is_dir())

    def test_location(self):
        self.assertIn("Desktop",agent.process_command("Make a folder called College on my Desktop"))
        self.assertIsNotNone(workflows.pending)
        self.assertIn("Cancelled",agent.process_command("cancel"))
        self.assertFalse(self.root.exists())

    def test_chat_miss(self):
        reply=self.client.return_value.chat.return_value
        reply.done_reason="stop"
        reply.message.content="""{"intent":"reply","reply":"I don't have access to your Finder."}"""
        self.assertIn("call the folder",agent.process_command("Would you mind creating a new folder for my project?"))
        self.assertFalse(self.root.exists())
