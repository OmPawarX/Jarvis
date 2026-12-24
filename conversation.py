"""Small local dialogue state. Only whole, approved phrases become shortcuts."""
import json
from pathlib import Path
import re
import time

from agent import normalize
import workflows

STORE = Path.home()/".nexus-voice-shortcuts.json"
CHOICES = {
    "leave request": "Draft a leave application for tomorrow in Pages",
    "open safari": "Open Safari", "open pages": "Open Pages",
    "open calculator": "Open Calculator", "battery": "Check battery",
    "volume": "Check volume",
}
YES = {"yes","yes please","confirm","go ahead","sure","yeah","do it","yes do it"}
NO = {"no","no thanks","cancel","never mind","nevermind","forget it"}
RESERVED = YES | NO | {"stop listening","exit","stop nexus","goodbye","go offline",
                     "command mode","chat mode","auto mode","clear session memory",
                     "forget this session","forget our conversation","forget shortcuts"}


def load():
    if STORE.is_symlink():
        raise ValueError("Shortcut file must be a regular file")
    if not STORE.exists():
        return {}
    data = json.loads(STORE.read_text(encoding="utf-8"))
    if type(data) is not dict or not all(isinstance(v,str) and v in CHOICES for v in data.values()):
        raise ValueError("Invalid shortcuts")
    return data


def save(aliases):
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w",dir=STORE.parent,delete=False,encoding="utf-8") as tmp:
        json.dump(aliases,tmp,ensure_ascii=False)
    Path(tmp.name).replace(STORE)


class Dialogue:
    def __init__(self):
        self.waiting = None
        try:
            self.aliases = load()
        except (OSError,ValueError):
            self.aliases = None
            print("Couldn't read shortcuts. Learning disabled.")

    def wait(self, kind, value, message):
        workflows.reset()
        self.waiting = (time.monotonic()+60,kind,value)
        return message

    def respond(self, text, execute):
        import agent
        key = normalize(text).replace("’","'")
        current, self.waiting = self.waiting, None
        if agent.mode == "chat" or key in {"chat mode","auto mode","command mode","forget this session",
                                          "clear session memory","forget our conversation"}:
            return execute(text)
        if current and time.monotonic() > current[0]:
            if key in YES | NO or key in {"you","uh","um"}:
                return "That request expired. Please ask again."
            current = None
        if current:
            expiry, kind, value = current
            if key in NO:
                return "Cancelled."
            if kind == "teach":
                if key in RESERVED or len(key.split())<2 or len(key)>75 or key.startswith(("learn ","forget ")):
                    return "Choose a distinct phrase of two or more words. Nothing saved."
                return self.wait("save",(key,value),f"I heard {key}. Save that for {value}?")
            if key not in YES:
                if key in ("you","uh","um","hmm","what","sorry","pardon"):
                    self.waiting = current
                    return "I didn't catch that. Please say yes or cancel."
                return execute(text)
            if kind == "execute":
                return execute(value)
            if kind in ("save","erase"):
                updated = {} if kind=="erase" else {**self.aliases,value[0]:value[1]}
                try:
                    save(updated)
                except OSError:
                    return "I couldn't save the change."
                self.aliases = updated
                return "Shortcuts cleared." if kind=="erase" else "Shortcut saved."
        if workflows.pending and (workflows.pending[1][0].tool == "item_name" or workflows.pending[1][0].tool.startswith("wa_")):
            return execute(text)
        if workflows.pending and key in ("you","uh","um","hmm","what","sorry","pardon"):
            return "I didn't catch that. Please say confirm or cancel."
        if key.startswith("learn ") and key[6:] in CHOICES:
            if self.aliases is None:
                return "Shortcut storage isn't available."
            return self.wait("teach",key[6:],"Say your preferred phrase now, or say cancel.")
        if key=="forget shortcuts" and self.aliases is not None:
            return self.wait("erase",None,"Remove all saved voice shortcuts?")
        if self.aliases and key in self.aliases and key not in RESERVED:
            value = CHOICES[self.aliases[key]]
            return self.wait("execute",value,value+"?")
        if key in ("read it back","read it back to me","read that back","read the draft","read it aloud"):
            workflows.reset()
            return workflows.last_draft()
        # Preserve literal dictation, names and searches. Only match complete requests.
        simple = re.sub(r"^(?:(?:um|uh|hey|actually|just|please|can you|could you|would you|would you mind) )+", "",key)
        simple = re.sub(r"(?: for me| please)+$","",simple)
        if re.fullmatch(r"(?:i (?:need|want|would like)(?: to take)? |i'd like |i'm taking |)(?:a |one day |a day of )?(?:leave|live|leave application|leave letter|live application|day off|a day off|the day off) (?:for )?tomorrow|(?:kal|kal ke liye) (?:chutti|chhutti|leave) (?:chahiye|chaahiye)",simple):
            return self.wait("execute",CHOICES["leave request"],"Shall I draft a leave application for tomorrow in Pages?")
        if re.fullmatch(r"(?:write|draft|make|prepare|compose)(?: me)? (?:a |my |an )?(?:leave|live) (?:letter|request|application) (?:for )?tomorrow(?: and read it (?:back|aloud)(?: to me)?)?",simple):
            return execute(CHOICES["leave request"] + (" and read it back" if " and read " in simple else ""))
        if re.fullmatch(r"(?:write|draft|prepare|make)(?: me)? (?:a |my )?(?:leave|live) (?:application|letter|request)",simple):
            return self.wait("execute",CHOICES["leave request"],"Is this for tomorrow? Say yes to draft it in Pages, or cancel.")
        app = re.fullmatch(r"(?:(?:open up|bring up|pull up|start|launch|open|go to|opening) (?:the )?(safari|pages|calculator|calc|settings)(?: app)?|(safari|calculator|pages) (?:open karo|kholo|open kro))",simple)
        if app:
            return execute("Open "+(app[1] or app[2]))
        if simple in {"how much battery do i have","how much battery is left","battery kitni hai","what's my battery at"}:
            return execute("Check battery")
        return execute(text)
