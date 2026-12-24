"""Offline regression tests. No real apps, microphone, or model."""
import sys
import unittest
from unittest.mock import Mock, patch
import agent as n
import nexus
import calculator as c


class Routing(unittest.TestCase):
    def setUp(self):
        n.mode = "auto"
        n.target = None
        n.history.clear()
        n.chat_log.clear()
        self.app = dict(name="Calculator", bundle_id=c.CALCULATOR, pid=10)
        self.ui = Mock()
        self.ui.get_active_application.return_value = self.app
        self.desktop = Mock()
        self.enterContext(patch.dict(sys.modules, ui_control=self.ui, desktop=self.desktop))
        self.close = self.enterContext(patch.object(n, "close_application", return_value="Closed"))
        self.chat = self.enterContext(patch.object(n, "chat_reply", return_value="Chat"))

    def test_open(self):
        n.process_command("Can you open Calculator?")
        self.desktop.open_application.assert_called_once_with("calculator")
        self.assertEqual(n.target, self.app)

    def test_explanation(self):
        self.assertEqual(n.process_command("How do I open Calculator?"), "Chat")
        self.desktop.open_application.assert_not_called()

    def test_close(self):
        n.process_command("Open Calculator")
        n.process_command("Close it")
        self.close.assert_called_once_with("Calculator", 10)

    def test_focus(self):
        n.process_command("Open Calculator")
        self.ui.get_active_application.return_value = dict(self.app, pid=11)
        n.process_command("Close it")
        self.close.assert_not_called()

    def test_read(self):
        self.assertEqual(c.read_number(["\u200e20%×500", "\u200e100"]), "100")
        with self.assertRaises(RuntimeError):
            c.read_number(["10", "100"])

    def test_memory(self):
        self.ui.last_observation = {"result": {"application": self.app}}
        with patch.object(c, "clear_calculator"), patch.object(c, "read_display", side_effect=["18","100","50","70","200"]):
            for command, expected in [("2 into 9 calculate kro",18),("20% of 500",100),
                                      ("Now divide that by two",50),("Add 20 to that",70)]:
                self.assertEqual(n.process_command(command), f"That's {expected}.")
            n.process_command("Multiply 2 by 8")
            self.assertEqual(n.history[-1][2], "70")

    def test_zero(self):
        self.assertIn("zero", n.process_command("Divide 3 by 0"))
        self.ui.press_sequence.assert_not_called()

    def test_modes(self):
        n.process_command("chat mode")
        self.assertEqual(n.process_command("Open Calculator"), "Chat")
        n.process_command("auto mode")
        n.process_command("Open Calculator")
        self.desktop.open_application.assert_called_once()

    def test_reset(self):
        n.target = self.app
        n.history.append(("a",1,"1"))
        n.chat_log.append(("hi","hi"))
        n.process_command("Forget our conversation")
        self.assertFalse(n.target or n.history or n.chat_log)

    def test_pages(self):
        command = "Create a Pages document with Hello"
        with patch.object(n, "create_pages_document", return_value={"verified": True}) as create:
            n.process_command(command)
            create.assert_called_once_with("Hello")

    def test_practice(self):
        speech = Mock()
        speech.calibrate.return_value = (0,48000)
        speech.listen.return_value = (1,0)
        speech.transcribe.side_effect = ["Open Calculator","Okay, stop listening."]
        with patch.dict(sys.modules, speech=speech):
            nexus.voice_session(True)
            speech.speak.assert_not_called()
        self.desktop.open_application.assert_not_called()


if __name__ == "__main__":
    from pathlib import Path
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    result = unittest.TextTestRunner(buffer=True).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
