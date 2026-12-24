"""Exercise the actual router and disk writes in isolated folders. No real Mac UI."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import agent
import actions
import creation
import mac_tools as mac
import nexus
import workflows as w


class CreationTests(unittest.TestCase):
    def setUp(self):
        # This suite preserves the optional --review behavior from 2.8.
        self.enterContext(patch.object(actions,"review_local",True))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.home / "NexusFiles"
        for name in creation.STANDARD:
            (self.home / name).mkdir()
        self.enterContext(patch.object(mac, "ROOT", self.root))
        self.standard = self.enterContext(patch.object(creation, "standard_directory", side_effect=self.home.joinpath))
        self.reveal = self.enterContext(patch.object(mac, "finder"))
        self.enterContext(patch.object(w, "pending", None))
        self.enterContext(patch.object(agent, "mode", "auto"))
        self.model = self.enterContext(patch.object(agent, "local_client"))
        self.say = agent.process_command

    def voice(self, *turns):
        mic = Mock()
        mic.calibrate.return_value = 0,48000
        mic.listen.return_value = 1,0
        mic.transcribe.side_effect = [*turns, "stop listening"]
        with patch.dict(sys.modules, speech=mic), patch("conversation.load",return_value={}):
            nexus.voice_session(False)
        return [call.args[0] for call in mic.speak.call_args_list]

    def test_named_locations_both_kinds(self):
        for target in creation.STANDARD:
            for kind in ("folder","file"):
                with self.subTest(target=target,kind=kind):
                    name = "College" if kind=="folder" else "College.txt"
                    cmd = f"Jarvis, could you create a {kind} called College in my {target} folder?"
                    prompt = self.say(cmd)
                    self.assertIn(target, prompt)
                    self.assertIn("confirm", prompt)
                    path = self.home / target / name
                    self.assertFalse(path.exists())
                    self.assertIn("Created",self.say("confirm"))
                    self.assertTrue(path.is_dir() if kind=="folder" else path.is_file())
                    if kind=="file":
                        self.assertEqual(path.read_bytes(),b"")
                    self.reveal.assert_called_with(path,True)
                    self.assertIsNone(w.pending)
        self.assertFalse(self.root.exists())
        self.model.assert_not_called()

    def test_voice_with_missing_names(self):
        replies = self.voice("Nexus, create a folder on my Desktop.", "Call it College.", "Yes.",
                             "Create a file in Documents.", "Call it Agenda.", "Jarvis, confirm.")
        self.assertTrue((self.home/"Desktop"/"College").is_dir())
        self.assertTrue((self.home/"Documents"/"Agenda.txt").is_file())
        self.assertIn("Created Agenda.txt in Documents.", replies)
        self.assertFalse(self.root.exists())
        self.model.assert_not_called()

    def test_voice_file_in_new_folder(self):
        self.voice("Jarvis, create a new folder on my desktop called College.", "Confirm.",
                   "Create a text file called Plan in College on my desktop saying Submit by Friday.", "Yeah.")
        self.assertEqual((self.home/"Desktop"/"College"/"Plan.txt").read_text(),"Submit by Friday.")
        self.model.assert_not_called()

    def test_decline(self):
        self.say("Create a folder called Demo on Desktop")
        self.say("No")
        self.say("Confirm")
        self.standard.assert_not_called()
        self.reveal.assert_not_called()

    def test_expiry(self):
        self.say("Create a text file in Downloads called Demo")
        w.pending = (0, w.pending[1])
        self.say("confirm")
        self.standard.assert_not_called()

    def test_new_command_cancels(self):
        self.say("Create file Demo in Documents")
        self.say("Are you there?")
        self.say("confirm")
        self.standard.assert_not_called()

    def test_change_destination(self):
        self.say("Create file Plan in Downloads")
        self.assertIn("Documents", self.say("In my Documents."))
        self.say("yes")
        self.assertTrue((self.home/"Documents"/"Plan.txt").is_file())
        self.assertFalse((self.home/"Downloads"/"Plan.txt").exists())

    def test_literal_content(self):
        self.say("Save a note named Todo in Documents saying Open Safari and delete files on my Desktop!")
        self.say("confirm")
        self.assertEqual((self.home/"Documents"/"Todo.txt").read_text(),"Open Safari and delete files on my Desktop!")
        self.model.assert_not_called()

    def test_formats_and_spoken_extension(self):
        for kind,name,expected in [("file","Notes dot txt","Notes.txt"),("CSV file","Plan","Plan.csv"),
                                    ("Markdown file","Project","Project.md"),("file","New.txt","New.txt")]:
            self.say(f"Create a {kind} in Downloads named {name}")
            self.say("yes")
            self.assertTrue((self.home/"Downloads"/expected).is_file())

    def test_choose(self):
        other = self.home / "Other Location"
        other.mkdir()
        with patch.object(creation, "choose_directory",return_value=other) as dialog:
            self.say("Create a file called Review in a folder I choose")
            dialog.assert_not_called()
            self.say("confirm")
        self.assertTrue((other/"Review.txt").is_file())
        self.standard.assert_not_called()

    def test_dialog_cancel(self):
        with patch.object(subprocess,"run",return_value=Mock(stdout="\n")) as dialog:
            self.say("Create folder Media in another location")
            self.assertIn("Cancelled",self.say("yes"))
            self.assertNotIn("Media",dialog.call_args.args[0][-1])
        self.reveal.assert_not_called()

    def test_permission_denied(self):
        self.say("Create file Test in Documents")
        with patch.object(os,"open",side_effect=PermissionError):
            self.assertIn("denied",self.say("confirm"))
        self.reveal.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_finder_failure_does_not_undo_write(self):
        self.reveal.side_effect = subprocess.TimeoutExpired("open", 6)
        self.say("Create a folder called Demo on my desktop")
        reply = self.say("yes")
        self.assertIn("Created",reply)
        self.assertIn("Finder",reply)
        self.assertTrue((self.home/"Desktop"/"Demo").is_dir())

    def test_no_overwrite(self):
        existing = self.home/"Downloads"/"Budget.txt"
        existing.write_text("Original")
        self.say("Create a file called Budget in my downloads saying Replacement.")
        self.assertIn("unchanged",self.say("confirm"))
        self.assertEqual(existing.read_text(),"Original")
        self.reveal.assert_not_called()

    def test_link_at_destination(self):
        outside = self.home / "Other"
        (self.home/"Desktop"/"Test.txt").symlink_to(outside)
        self.say("Create a file Test on Desktop")
        self.assertNotIn("Created",self.say("confirm"))
        self.assertFalse(outside.exists())

    def test_bad_parents(self):
        (self.home/"Documents"/"Alias").symlink_to(self.home,target_is_directory=True)
        for parent in ("Alias","Nonexistent"):
            self.say(f"Create a file Test in {parent} in Documents")
            self.assertNotIn("Created",self.say("confirm"))
        self.assertFalse((self.home/"Test.txt").exists())
        self.assertFalse(self.root.exists())

    def test_block_invalid_requests(self):
        for command in ("Make a file called ../Bad in Documents", "Make a folder named /tmp/Test in Downloads",
                        "Create a file Report.pdf in Documents", "Create file Plan in Downloads or on my Desktop",
                        "Create folder College on Desktop and save note Test saying Hello", "Create file Bad in ../ in Documents"):
            with self.subTest(command=command):
                self.say(command)
                self.assertIsNone(w.pending)
        self.standard.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_chat_mode(self):
        self.say("Chat mode")
        with patch.object(agent, "chat_reply",return_value="Hello"):
            self.say("Create a folder named Test on Desktop")
        self.assertIsNone(w.pending)
        self.standard.assert_not_called()

    def test_destination_after_prompt(self):
        self.voice("Create a file", "Call it Schedule", "Put it in Downloads instead.", "Confirm.")
        self.assertTrue((self.home/"Downloads"/"Schedule.txt").is_file())
        self.assertFalse(self.root.exists())

    def test_mind_and_finder(self):
        self.say("Would you mind creating a new folder called Work in Finder on my Desktop?")
        self.say("Yes")
        self.assertTrue((self.home/"Desktop"/"Work").is_dir())
        self.model.assert_not_called()

    def test_typed_location_before_name(self):
        self.say("Create a folder in my documents and call it Assignments")
        self.say("confirm")
        self.assertTrue((self.home/"Documents"/"Assignments").is_dir())

    def test_wrong_confirmation(self):
        self.say("Make a new folder called Test in Downloads")
        self.say("confirm search")
        self.standard.assert_not_called()
        self.assertFalse((self.home/"Downloads"/"Test").exists())

    def test_verification_failure(self):
        self.say("Make a new folder called Test in Documents")
        with patch.object(os.path, "samestat", return_value=False):
            self.assertIn("couldn't verify", self.say("confirm"))
        self.reveal.assert_not_called()

    def test_macos_folder_api(self):
        f = Mock()
        f.NSDesktopDirectory, f.NSDocumentDirectory, f.NSDownloadsDirectory = 1,2,3
        get = f.NSFileManager.defaultManager.return_value.URLsForDirectory_inDomains_
        chosen = Mock()
        chosen.path.return_value = str(self.home/"Cloud"/"Desktop")
        get.return_value = [chosen]
        with patch.dict(sys.modules,Foundation=f),patch.object(sys,"platform","darwin"):
            path = self.standard_original("Desktop")
            self.assertEqual(path,self.home/"Cloud"/"Desktop")
            get.assert_called_with(1,f.NSUserDomainMask)

    standard_original = staticmethod(creation.standard_directory)
