import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import agent
import mac_tools as m
import nexus


class Tools(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(m,'ROOT',self.home/'NexusFiles'))
        self.enterContext(patch.object(agent,'mode','auto'))
        self.enterContext(patch.object(agent,'chat_reply',return_value='chat only'))
        self.run_command = agent.process_command

    def test_folder_and_note(self):
        self.run_command("Create a folder called College")
        self.run_command("Create a note Demo in College: Hello, Om!")
        self.assertEqual(self.run_command("Read note demo in college"), "Hello, Om!")
        self.assertIn("Demo.txt", self.run_command("List files in College"))
        self.assertEqual((m.ROOT/'College'/'Demo.txt').read_text(),"Hello, Om!")

    def test_spoken(self):
        mic = Mock()
        mic.calibrate.return_value = (0,48000)
        mic.listen.return_value = (1,0)
        mic.transcribe.side_effect = ["Nexus, create a note called Demo saying Meet at five.",
                                     "Nexus, read note Demo.", "stop listening"]
        with patch.dict(sys.modules,speech=mic):
            nexus.voice_session(False,True)
        mic.speak.assert_any_call("Meet at five.")

    def test_duplicate(self):
        self.run_command("Save note Plan: One")
        self.assertIn("unchanged",self.run_command("Save note plan: Two"))
        self.assertEqual(self.run_command("Read note Plan"),"One")

    def test_directory_escape(self):
        self.run_command("Create folder ../outside")
        self.assertFalse((self.home/"outside").exists())

    def test_link_escape(self):
        (m.workspace()/"Outside").symlink_to(self.home,target_is_directory=True)
        self.assertIn("symbolic",self.run_command("Write note Plan in Outside: Hello"))
        self.assertFalse((self.home/"Plan.txt").exists())

    def test_no_action_in_chat(self):
        self.run_command("chat mode")
        self.run_command("Create folder College")
        self.assertFalse(m.ROOT.exists())

    def test_note_contents_are_data(self):
        with patch.object(agent,"close_application") as close:
            self.run_command("Save note Demo: Close Calculator")
            self.assertEqual(self.run_command("Read note Demo"),"Close Calculator")
            close.assert_not_called()

    def test_finder(self):
        self.run_command("Save note Demo: Hello")
        with patch.object(m.subprocess,'run') as run:
            self.run_command("Find file Demo.txt")
            self.assertEqual(run.call_args.args[0],["/usr/bin/open","-R",str(m.ROOT/"Demo.txt")])

    def test_volume(self):
        with patch.object(m,'osa',side_effect=['','29','false']) as osa:
            self.assertEqual(self.run_command("Set volume to 30%"),"Volume is 29%, unmuted.")
            self.assertEqual(osa.call_args_list[0].args[0],"set volume output volume 30")

    def test_limit(self):
        with patch.object(m,'osa') as osa:
            self.run_command("Set volume to 110 percent")
            osa.assert_not_called()

    def test_battery(self):
        with patch.object(m.subprocess,'run',return_value=Mock(stdout="InternalBattery 84%; charging")):
            self.assertEqual(self.run_command("Check battery"),"Battery is at 84%.")

    def test_mute(self):
        with patch.object(m,'osa',side_effect=['','25','true']) as osa:
            self.assertEqual(self.run_command("Mute sound"),"Volume is 25%, muted.")
            self.assertEqual(osa.call_args_list[0].args[0],"set volume with output muted")
