"""Fresh state for regular macOS apps. Status queries never activate an app."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ALIASES = {"calc":"calculator","cal":"calculator","settings":"system settings",
           "vs code":"code","visual studio code":"code","vscode":"code","chrome":"google chrome",
           "whats app":"whatsapp","what's app":"whatsapp",
           "text edit":"textedit","apple music":"music","microsoft word":"microsoft word",
           "word":"microsoft word","excel":"microsoft excel","powerpoint":"microsoft powerpoint"}
NAMES = {"calculator":"Calculator","pages":"Pages","safari":"Safari","finder":"Finder",
         "whatsapp":"WhatsApp","system settings":"System Settings","terminal":"Terminal",
         "google chrome":"Google Chrome","code":"Visual Studio Code","notes":"Notes",
         "textedit":"TextEdit","spotify":"Spotify","telegram":"Telegram","mail":"Mail"}
# AppKit caches activation state between run-loop turns. This CLI uses a fresh snapshot.
SCRIPT = """
import json
from AppKit import NSWorkspace
workspace = NSWorkspace.sharedWorkspace()
front = workspace.frontmostApplication()
pid = int(front.processIdentifier()) if front else None
result = []
for app in workspace.runningApplications():
    if app.isTerminated() or app.activationPolicy()!=0 or not app.localizedName():
        continue
    url = app.bundleURL()
    result.append(dict(name=str(app.localizedName()),pid=int(app.processIdentifier()),
                       bundle_id=str(app.bundleIdentifier() or ''),
                       path=str(url.path()) if url else '',
                       active=int(app.processIdentifier())==pid, hidden=bool(app.isHidden())))
print(json.dumps(result))
"""


def snapshot():
    return json.loads(subprocess.check_output([sys.executable,"-c",SCRIPT],text=True,timeout=5))


def canonical(name):
    s = re.sub(r" (?:application|app)$","",name.strip().casefold())
    s = re.sub(r"^(?:the |my )","",s)
    return ALIASES.get(s,s)


def matches(name):
    key = canonical(name)
    return [app for app in snapshot() if key in
            {canonical(app["name"]),canonical(Path(app.get("path","")).stem),app["bundle_id"].lower()}]


def window_state(app, restore=False):
    """Read state only unless an explicit activation asks to restore a single window."""
    try:
        import ui_control as ui
        if not ui.AXIsProcessTrusted():
            return "unknown"
        root = ui.AXUIElementCreateApplication(app["pid"])
        candidates = ui.get_attribute(root,"AXWindows")
        if candidates is None:
            return "unknown"
        windows = [w for w in candidates if ui.get_attribute(w,"AXRole")=="AXWindow"
                   and ui.get_attribute(w,"AXSubrole") in ("AXStandardWindow",None)]
        if not windows:
            return "windowless" if not candidates else "unknown"
        if all(ui.get_attribute(w,"AXMinimized") for w in windows):
            if restore and len(windows)==1:
                from ApplicationServices import AXUIElementSetAttributeValue
                if AXUIElementSetAttributeValue(windows[0],"AXMinimized",False)==0:
                    return "restoring"
            return "minimized"
        return "normal"
    except (ImportError,RuntimeError,TypeError):
        return "unknown"


def status(name):
    key = canonical(name)
    found = matches(key)
    title = NAMES.get(key,name.title())
    if not found:
        return f"{title} is closed." if key in NAMES else f"I don't see {title} running."
    if len(found)>1:
        return f"I see {len(found)} running apps matching {title}."
    app = found[0]
    title = app["name"]
    if app.get("hidden"):
        return f"{title} is running but hidden."
    state = window_state(app)
    if state=="minimized":
        return f"{title} is open and minimized."
    if state=="windowless":
        return f"{title} is running with no open window."
    return f"{title} is open " + ("and in front." if app["active"] else "in the background.")


_recent = None


def remember(name):
    global _recent
    _recent = (time.monotonic()+120,canonical(name)) if name else None


def recent():
    return _recent[1] if _recent and _recent[0]>=time.monotonic() else None


def intent(key, previous=None):
    """Map only full app-status questions, never embedded quoted text or dictation."""
    text = key.replace("’","'")
    text = re.sub(r"^(?:(?:please|now|just|i mean|do you know|check|tell me|see|find out|let me know|if|whether) )+", "", text)
    text = re.sub(r" (?:right now|for me|please)$","",text)
    if re.fullmatch(r"(?:(?:list|show|show me|what|which|what are|which are) )?(?:the |all |my )*(?:open |running )?(?:apps|applications)(?: are)?(?: currently)?(?: open| running)?(?: on my mac)?",text):
        return "list",None
    if text in ("is anything open","is any app open","what's running","what is running"):
        return "list",None
    if text in ("yeah i'm asking that only","that's what i'm asking","yes that's what i meant") and recent():
        return "status",recent()
    ending = (r"(?:(?:is |'s )?(?:already |currently |still |now )?)"
              r"(?:open(?:ed)?|running|closed|active|minimi[sz]ed|hidden)"
              r"(?: or (?:closed|open|not|running))?(?: in the background| in front| on my mac)?")
    m = re.fullmatch(r"(?:is |whether )?(.+?) "+ending,text)
    if m and not re.match(r"^(?:how|why|when|where|open|close|write|save|create|send|make|draft|search|calculate|don't|stop|keep|leave|let|what|which|please)\b",m[1]):
        name = canonical(m[1])
        if name in ("it","that","this","that app","this app"):
            return "status",recent() or previous
        if re.fullmatch(r"[\w][\w .+'-]{0,75}",name) and not re.search(r"\b(?:and|then|or|to|if|can|should|not|is)\b",name):
            return "status",name
    switch = re.fullmatch(r"(?:switch to |focus |bring up |bring (?:back )?)(.+?)(?: to (?:the )?front| forward)?",text)
    if switch and switch[1]!="it" and not re.search(r"\b(?:and|then|or|to|send|delete)\b",switch[1]):
        return "activate",canonical(switch[1])
    if key in ("open it","open that app","bring it to the front","switch to it"):
        return "activate",recent() or previous
    if canonical(key) in NAMES and key not in ("what's up","cal","calculation"):
        return "status",canonical(key)
    return None


def answer(kind,name):
    if kind=="list":
        apps=sorted({p["name"] for p in snapshot()},key=str.casefold)
        if not apps:
            return "I don't see any running desktop apps."
        print("[Running apps]",", ".join(apps))
        return f"{len(apps)} open. " + ", ".join(apps[:8]) + (" and more in Terminal." if len(apps)>8 else ".")
    if not name:
        return "Which app should I check?"
    response = status(name)
    remember(name)
    return response
