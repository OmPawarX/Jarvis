import sys
from unittest import TestCase
from unittest.mock import Mock, patch
from decimal import Decimal

import agent
import nexus

SPOKEN = "Nexus, open Calculator, calculate 25 percent of 800, tell me the result and close it."


class Plans(TestCase):
    def setUp(self):
        self.app = dict(name="Calculator", pid=83, bundle_id="com.apple.calculator")
        self.ui = Mock()
        self.ui.get_active_application.return_value = self.app
        self.ui.last_observation = {"result":{"application":self.app}}
        self.enterContext(patch.dict(sys.modules, ui_control=self.ui))
        self.enterContext(patch.object(agent, "mode", "auto"))
        self.enterContext(patch.object(agent, "target", None))
        self.enterContext(patch.object(agent, "history", []))
        self.clear = self.enterContext(patch.object(agent.calculator, "clear_calculator"))
        self.read = self.enterContext(patch.object(agent.calculator,"read_display",return_value="200"))
        self.close = self.enterContext(patch.object(agent,"close_application",return_value="Closed."))
        self.client = self.enterContext(patch.object(agent,"local_client"))
        self.report = Mock(return_value=True)

    def test_voice_order(self):
        voice = Mock()
        voice.calibrate.return_value = (0,48000)
        voice.listen.return_value = (1,0)
        voice.transcribe.side_effect = [SPOKEN, "stop listening"]
        events = []
        voice.speak.side_effect = lambda line: events.append(line) or True
        self.close.side_effect = lambda name,pid: events.append((name,pid)) or "Closed."
        with patch.dict(sys.modules,speech=voice):
            nexus.voice_session(False,True)
        self.assertEqual(events[1:4],["That's 200.",("Calculator",83),"Closed."])
        self.ui.press_sequence.assert_called_once_with(
            ["2","5","Per cent","Multiply","8","0","0","Equals"],self.app["bundle_id"])
        self.assertEqual(agent.history[-1][1],Decimal(200))
        self.client.assert_not_called()

    def test_voice_punctuation(self):
        result = agent.process_command("Open Calculator. Calculate 25% of 800. Tell me the result. Then close Calculator.")
        self.assertEqual(result,"That's 200. Closed.")

    def test_changed_focus(self):
        self.ui.get_active_application.return_value = dict(self.app,pid=9)
        self.assertIn("Focus changed", agent.process_command(SPOKEN,self.report))
        self.close.assert_not_called()

    def test_failed_audio(self):
        self.report.return_value = False
        self.assertIn("Playback failed",agent.process_command(SPOKEN,self.report))
        self.close.assert_not_called()

    def test_unverified_display(self):
        self.read.return_value = "199"
        self.assertIn("couldn't verify",agent.process_command(SPOKEN,self.report))
        self.close.assert_not_called()
        self.report.assert_not_called()
        self.assertFalse(agent.history)

    def test_zero(self):
        self.assertIn("zero",agent.process_command("Open Calculator, divide 4 by 0 and close it"))
        self.clear.assert_not_called()
        self.close.assert_not_called()

    def test_different_app(self):
        agent.process_command(SPOKEN.replace("close it","close Safari"))
        self.close.assert_not_called()
        self.clear.assert_not_called()

    def test_qwen_plan(self):
        self.client().chat.return_value.message.content = '{"operation":"Multiply","left":25,"right":8}'
        self.assertEqual(agent.process_command("Find the product of 25 and 8 and close it"),"That's 200. Closed.")
        self.close.assert_called_once()

    def test_bad_plans(self):
        for data in ('{}','invalid','{"operation":"Multiply","left":25,"right":9}',
                     '{"operation":"Add","left":25,"right":8}',
                     '{"operation":"Multiply","left":25,"right":8,"close":true}'):
            self.client().chat.return_value.message.content = data
            agent.process_command("Find the product of 25 and 8 and close it")
        self.clear.assert_not_called()
        self.close.assert_not_called()

    def test_no_close_requested(self):
        self.assertEqual(agent.process_command("Calculate 25% of 800 then tell me the answer"),"That's 200.")
        self.close.assert_not_called()

    def test_words(self):
        self.assertEqual(agent.process_command(SPOKEN.replace("25", "twenty-five").replace("800","eight hundred")), "That's 200. Closed.")
