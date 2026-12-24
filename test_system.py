"""Offline integration checks with synthetic frames and a fake macOS accessibility tree."""
import sys
import unittest
from unittest.mock import Mock, patch, call
import numpy as np
import agent
import calculator
import nexus
import speech


class Voice(unittest.TestCase):
    def test_noise_and_speech(self):
        frame = np.zeros(800, dtype=np.float32)
        detector = speech.Detector(0.0001)
        for i in range(80):
            self.assertEqual(detector.feed(frame + (0.1 if i == 10 else 0)), "waiting")
        for _ in range(10):
            detector.feed(frame + 0.05)
        for _ in range(speech.END_FRAMES):
            state = detector.feed(frame)
        self.assertEqual(state, "done")

    def test_uncertain(self):
        model = Mock()
        with patch.dict(sys.modules, mlx_whisper=model):
            for segment in ({"avg_logprob": -1.4}, {"avg_logprob": -0.4, "no_speech_prob": 0.95}):
                model.transcribe.return_value = {"text":"Open Calculator", "segments":[segment]}
                self.assertEqual(speech.transcribe([]), "")
            self.assertNotIn("initial_prompt", model.transcribe.call_args.kwargs)

    def test_wake_and_spoken_reply(self):
        mic = Mock()
        mic.calibrate.return_value = (0, 48000)
        mic.listen.return_value = (1, 0)
        mic.transcribe.side_effect = ["Open Calculator", "Nexus, 2 into 9", "Okay, stop listening."]
        with patch.dict(sys.modules, speech=mic), patch.object(nexus, "process_command", return_value="That's 18.") as route:
            nexus.voice_session(False, True)
            route.assert_called_once_with("Nexus, 2 into 9", report=mic.speak)
            self.assertIn(call("That's 18."), mic.speak.call_args_list)


class Keypad(unittest.TestCase):
    def setUp(self):
        self.ax = Mock()
        cf = Mock()
        cf.CFEqual.side_effect = lambda a,b: a == b
        self.enterContext(patch.dict(sys.modules, CoreFoundation=cf, ApplicationServices=self.ax))
        sys.modules.pop("ui_control", None)
        import ui_control as ui
        self.ui = ui
        self.app = dict(bundle_id=calculator.CALCULATOR, name="Calculator", pid=42)
        self.active = self.enterContext(patch.object(ui,"get_active_application", return_value=self.app))
        self.enterContext(patch.object(ui.time,"sleep"))
        self.ax.AXUIElementCreateApplication.return_value = "root"
        self.ax.AXUIElementPerformAction.return_value = 0
        self.ax.AXUIElementCopyActionNames.return_value = (0, ["AXPress"])
        self.ax.AXUIElementCopyAttributeValue.side_effect = self.attr
        self.labels = ["2", "Multiply", "9", "Equals"]

    def attr(self, element, name, out):
        values = {"AXFocusedWindow":"window", "AXTitle":element, "AXRole":"AXButton",
                  "AXEnabled":True, "AXChildren":self.labels if element == "window" else []}
        return 0, values.get(name)

    def test_keypad(self):
        self.ui.press_sequence(self.labels, calculator.CALCULATOR)
        self.assertEqual(self.active.call_count, 6)
        self.assertEqual(self.ax.AXUIElementPerformAction.call_args_list,
                         [call(k, "AXPress") for k in self.labels])

    def test_switch(self):
        self.active.side_effect = [self.app, self.app, dict(self.app, pid=99)]
        with self.assertRaises(RuntimeError):
            self.ui.press_sequence(self.labels, calculator.CALCULATOR)
        self.ax.AXUIElementPerformAction.assert_called_once_with("2", "AXPress")
        self.assertIsNone(self.ui.last_observation)

    def test_ambiguous(self):
        self.labels.append("2")
        with self.assertRaises(ValueError):
            self.ui.press_sequence(["2"], calculator.CALCULATOR)
        self.ax.AXUIElementPerformAction.assert_not_called()


class Commands(unittest.TestCase):
    def test_compound(self):
        with patch.object(agent,"solve") as solve:
            agent.process_command("Open Calculator, clear it, calculate 7 multiplied by 8 and tell me the displayed result.")
            solve.assert_called_once_with("7","Multiply","8")

    def test_greeting(self):
        self.assertNotEqual(agent.process_command("Hey Nexus, are you there?"), agent.process_command("Are you there?"))
        self.assertEqual(agent.clean_response("Sir, that's 18, Sir."), "that's 18.")

    def test_conflict(self):
        with patch.object(agent,"launch") as launch:
            agent.process_command("Open, close, minimize, calculate, percentage, multiply")
            launch.assert_not_called()

    def test_clear(self):
        def snap(label):
            return {"elements":[dict(label=label, actions=["AXPress"])]}
        ui = Mock()
        ui.last_observation = {"result":snap("All Clear")}
        with patch.dict(sys.modules, ui_control=ui), patch.object(calculator,"focus_calculator",return_value=snap("Clear")), patch.object(calculator,"read_display",return_value="0"):
            calculator.clear_calculator()
            self.assertEqual(ui.press_sequence.call_args_list, [call([k], calculator.CALCULATOR) for k in ["Clear","All Clear"]])


class Playback(unittest.TestCase):
    def test_buffer(self):
        import playback
        import wave
        def fake_run(args, **kwargs):
            if args[0].endswith("afconvert"):
                with wave.open(args[-1],"wb") as f:
                    f.setparams((1,2,16000,0,"NONE","not compressed"))
                    f.writeframes(b"\x01\x02"*400)
            if args[0].endswith("afplay"):
                with wave.open(args[-1],"rb") as f:
                    self.assertEqual(f.readframes(20000), bytes(16000)+b"\x01\x02"*400+bytes(22400))
                    played.append(True)
        played = []
        with patch("subprocess.run", side_effect=fake_run):
            playback.speak("That's eighteen.")
        self.assertEqual(played,[True])

    def test_text_is_light(self):
        import subprocess
        out = subprocess.run([sys.executable, "-c", "import sys, nexus; print(set(sys.modules).intersection(('mlx_whisper','sounddevice','numpy','ollama','scipy')))"],
                             check=True, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(),"set()")
