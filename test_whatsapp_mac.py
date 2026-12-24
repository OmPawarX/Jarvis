"""Synthetic Mac accessibility trees. No actual messaging or clipboard access."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock
import sys

import whatsapp_mac as mac


def node(role,title="",children=(),**attrs):
    return {"AXRole":role,"AXTitle":title,"AXChildren":children,**attrs}


class MacShare(TestCase):
    def setUp(self):
        self.app = (42,"net.whatsapp.WhatsApp")
        self.paths = [Path("/Testing/Plan.txt")]
        self.button = node("AXButton","Send",AXEnabled=True)
        self.name = node("AXStaticText","Plan.txt")
        self.count = node("AXStaticText","1 document")
        self.sheet = node("AXSheet","Send to Rahul",[self.name,self.count,self.button])
        self.window = node("AXWindow","Rahul",AXSheets=[self.sheet])
        self.root = node("AXApplication",AXFocusedWindow=self.window)
        self.ui = Mock()
        self.ui.get_attribute.side_effect=lambda x,k: x.get(k)
        self.ui.get_actions.return_value=["AXPress"]
        self.ui.AXUIElementCreateApplication.return_value=self.root
        self.ax = Mock()
        self.ax.AXUIElementPerformAction.return_value=0
        cf = Mock()
        cf.CFEqual.side_effect=lambda a,b:a is b
        self.enterContext(patch.dict(sys.modules,ui_control=self.ui,ApplicationServices=self.ax,CoreFoundation=cf))
        self.front = self.enterContext(patch.object(mac,"front",return_value=self.app))
        self.copy = self.enterContext(patch.object(mac,"copy_urls",return_value=12))
        self.unchanged = self.enterContext(patch.object(mac,"clipboard_ok",return_value=True))
        self.enterContext(patch.object(mac.time,"sleep"))
        self.preview = mac.inspect_preview(self.window,"Rahul",self.paths,12)
        self.assertIsNotNone(self.preview)

    def send(self):
        return mac.send(self.app,"Rahul",self.paths,self.preview)

    def test_verified(self):
        self.assertIn("pressed Send",self.send())
        self.ax.AXUIElementPerformAction.assert_called_once_with(self.button,"AXPress")

    def test_different_contact(self):
        self.window["AXTitle"]="Amit"
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_changed_name(self):
        self.name["AXTitle"]="Plan2.txt"
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_changed_count(self):
        self.count["AXTitle"]="2 documents"
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_button_replaced(self):
        self.sheet["AXChildren"][-1]=dict(self.button)
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_extra_attachment(self):
        self.sheet["AXChildren"].append(node("AXStaticText","Secret.pdf"))
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_extra_caption(self):
        self.sheet["AXChildren"].append(node("AXTextArea",AXValue="Unrelated text"))
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_changed_clipboard(self):
        self.unchanged.return_value=False
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_switched_application(self):
        self.front.return_value=(53,"net.whatsapp.WhatsApp")
        with self.assertRaises(ValueError):
            self.send()
        with self.assertRaises(ValueError):
            mac.attach(self.app,"Rahul",self.paths)
        self.copy.assert_not_called()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_no_accessibility(self):
        self.ui.AXIsProcessTrusted.return_value=False
        self.assertIsNone(mac.attach(self.app,"Rahul",self.paths))
        self.copy.assert_called_once()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_paste_control_only(self):
        self.window["AXSheets"]=[]
        editor = node("AXTextArea",AXValue="",AXWindow=self.window,AXPlaceholderValue="Message")
        self.root["AXFocusedUIElement"]=editor
        paste = node("AXMenuItem","Paste",AXEnabled=True)
        self.root["AXMenuBar"]=node("AXMenuBar",children=[node("AXMenuBarItem","Edit",[paste])])
        def attach(control,action):
            self.assertIs(control,paste)
            self.window["AXSheets"]=[self.sheet]
            return 0
        self.ax.AXUIElementPerformAction.side_effect=attach
        result=mac.attach(self.app,"Rahul",self.paths)
        self.assertIs(result.button,self.button)
        self.ax.AXUIElementPerformAction.assert_called_once()

    def test_chat_history_cannot_qualify(self):
        self.window["AXTitle"]="WhatsApp"
        self.window["AXChildren"]=[node("AXScrollArea",children=[node("AXHeading","Rahul")])]
        self.send()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_no_repeat_after_error(self):
        self.ax.AXUIElementPerformAction.return_value=-1
        self.assertIn("couldn't verify", self.send())
        self.ax.AXUIElementPerformAction.assert_called_once()

    def test_picker(self):
        with patch.object(mac.subprocess,"run",return_value=Mock(stdout="/Testing/Plan.txt\n/Testing/B.pdf\n\n")):
            self.assertEqual(mac.pick_files(),self.paths+[Path("/Testing/B.pdf")])
