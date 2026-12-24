import sys
import unittest
from unittest.mock import Mock, patch
import agent


class Windows(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(sys.modules, CoreFoundation=Mock(), ApplicationServices=Mock()))
        sys.modules.pop("ui_control", None)
        import ui_control as ui
        self.ui = ui
        self.app = dict(name="Calculator", pid=45, bundle_id="com.apple.calculator")
        self.active = self.enterContext(patch.object(ui, "get_active_application", return_value=self.app))
        self.search = self.enterContext(patch.object(ui, "running_apps", return_value=[self.app]))
        self.enterContext(patch.object(ui.time, "sleep"))
        self.values = {"AXWindows":[1], "AXRole":"AXWindow", "AXMinimized":False}
        self.enterContext(patch.object(ui, "get_attribute", side_effect=lambda _,k:self.values.get(k)))
        self.set_ax = sys.modules["ApplicationServices"].AXUIElementSetAttributeValue
        def change(w, k, v):
            self.values[k] = v
            return 0
        self.set_ax.side_effect = change
        self.enterContext(patch.object(agent, "mode", "auto"))
        self.enterContext(patch.object(agent, "target", self.app))

    def test_round_trip(self):
        self.assertEqual(agent.process_command("Nexus, minimize Calculator."), "Calculator is minimized.")
        self.assertEqual(agent.process_command("Restore Calculator"), "Calculator is restored.")
        self.assertEqual(self.set_ax.call_count, 2)

    def test_hinglish(self):
        self.assertIn("is minimized", agent.process_command("Calculator minimise karo"))
        self.search.assert_called_once_with("calculator")

    def test_focus_switch(self):
        self.active.side_effect = [self.app, dict(self.app, pid=37)]
        self.assertIn("changed", agent.process_command("Minimise it"))
        self.set_ax.assert_not_called()

    def test_unchanged_focus(self):
        self.assertIn("is minimized", agent.process_command("Minimize it"))
        self.set_ax.assert_called_once_with(1,"AXMinimized", True)

    def test_ambiguous(self):
        self.values["AXWindows"] = [1,2]
        self.assertIn("several", agent.process_command("Minimize Calculator"))
        self.set_ax.assert_not_called()

    def test_unverified(self):
        self.set_ax.side_effect = None
        self.set_ax.return_value = 0
        self.assertIn("couldn't verify", agent.process_command("Minimize Calculator"))

    def test_missing(self):
        self.search.return_value = []
        self.assertIn("couldn't find", agent.process_command("Restore Calculator"))
        self.set_ax.assert_not_called()

    def test_chat(self):
        with patch.object(agent,"chat_reply",return_value="Chat"):
            agent.process_command("Chat mode")
            self.assertEqual(agent.process_command("Minimize Calculator"),"Chat")
            self.search.assert_not_called()
