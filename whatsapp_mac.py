"""Optional WhatsApp Desktop integration. No global keystrokes or guessed UI positions."""
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import time
import unicodedata


def pick_files():
    # This constant script contains no transcript, filename or contact interpolation.
    script = '''try
        set pickedFiles to choose file with prompt "Select files for WhatsApp review" with multiple selections allowed
        set outputPaths to ""
        repeat with eachFile in pickedFiles
            set onePath to POSIX path of (contents of eachFile)
            if onePath contains linefeed or onePath contains return then error "Unsupported filename"
            set outputPaths to outputPaths & onePath & linefeed
        end repeat
        return outputPaths
    on error number -128
        return ""
    end try'''
    result = subprocess.run(["/usr/bin/osascript","-e",script], text=True,
                            check=True,capture_output=True,timeout=180)
    paths = [Path(p) for p in result.stdout.split("\n") if p]
    if any(not p.is_absolute() for p in paths):
        raise ValueError("I couldn't verify the file selection.")
    return paths


def norm(s):
    return unicodedata.normalize("NFC",str(s or "")).strip().casefold()


def front():
    import ui_control as ui
    app = ui.get_active_application()
    if norm(app["bundle_id"]) not in {"net.whatsapp.whatsapp","net.whatsapp.whatsappsm","net.whatsapp.whatsappdesktop"}:
        return None
    return app["pid"], app["bundle_id"]


def check_front(app):
    if not app or front()!=app:
        raise ValueError("WhatsApp isn't the same active app. Please start again.")


def attr(element,key):
    import ui_control as ui
    return ui.get_attribute(element,key) if element is not None else None


def role(element):
    return str(attr(element,"AXRole") or "")


def label(element):
    return norm(attr(element,"AXTitle") or attr(element,"AXDescription") or
                (attr(element,"AXValue") if role(element) in ("AXStaticText","AXHeading") else ""))


def tree(root, skip=(), limit=200):
    """Walk only the needed controls. Never read the chat transcript to identify a recipient."""
    todo, found = deque([root]), []
    while todo and len(found)<limit:
        el = todo.popleft()
        if el is None or role(el) in skip or attr(el,"AXHidden"):
            continue
        found.append(el)
        todo.extend(attr(el,"AXChildren") or [])
        if len(todo)>limit:
            return []
    return [] if todo else found


def context(app):
    import ui_control as ui
    if not ui.AXIsProcessTrusted():
        return None, None
    root = ui.AXUIElementCreateApplication(app[0])
    return root, attr(root,"AXFocusedWindow")


SKIP = ("AXTable","AXList","AXOutline","AXScrollArea","AXWebArea","AXBrowser")
HEADERS = {"chatheader","chattitle","conversationtitle","contactname","navigationtitle"}


def header_is(window, person):
    # A search result, selected sidebar row, or message text alone is never sufficient.
    if not window:
        return False
    if norm(attr(window,"AXTitle"))==norm(person):
        return True
    headers = set()
    for element in tree(window,SKIP+("AXSheet","AXDialog")):
        ident = re.sub("[^a-z]","",norm(attr(element,"AXIdentifier")))
        if ident in HEADERS or role(element)=="AXHeading":
            text = label(element)
            if text:
                headers.add(text)
    return headers=={norm(person)}


def open_chat(person):
    from desktop import open_application
    try:
        open_application("WhatsApp")
    except (OSError,subprocess.SubprocessError):
        raise ValueError("I couldn't open WhatsApp Desktop. Check that it's installed.") from None
    for _ in range(7):
        app = front()
        if app:
            break
        time.sleep(.2)
    if not app:
        raise ValueError("I couldn't verify WhatsApp Desktop. Open it first and try again.")
    try:
        from ApplicationServices import AXUIElementSetAttributeValue
        root, window = context(app)
        if window is not None and not header_is(window,person):
            fields = [el for el in tree(window,SKIP+("AXSheet","AXDialog"))
                      if role(el)=="AXTextField" and attr(el,"AXSubrole")=="AXSearchField"
                      and norm(attr(el,"AXPlaceholderValue") or attr(el,"AXDescription"))
                      in ("search","search chats","search or start a new chat","search or start new chat")
                      and not attr(el,"AXValue")]
            if len(fields)==1 and front()==app:
                AXUIElementSetAttributeValue(fields[0],"AXValue",person)
        # Never select the first result. The user chooses which contact or group to open.
    except Exception as error:
        print("[WhatsApp] Search unavailable:",type(error).__name__)
    return app


def copy_urls(paths):
    from AppKit import NSPasteboard, NSPasteboardContentsCurrentHostOnly, NSURL
    board = NSPasteboard.generalPasteboard()
    urls = [NSURL.fileURLWithPath_(str(p)) for p in paths]
    board.prepareForNewContentsWithOptions_(NSPasteboardContentsCurrentHostOnly)
    if not board.writeObjects_(urls):
        raise ValueError("I couldn't copy the attachments.")
    count = board.changeCount()
    actual = board.readObjectsForClasses_options_([NSURL],{}) or ()
    if ([Path(str(x.path())) for x in actual if x.isFileURL()] != list(paths)
            or len(actual)!=len(paths) or board.changeCount()!=count):
        raise ValueError("I couldn't verify the copied files. Don't paste yet.")
    return count


def clipboard_ok(count):
    from AppKit import NSPasteboard
    return NSPasteboard.generalPasteboard().changeCount()==count


def same(a,b):
    from CoreFoundation import CFEqual
    return a is not None and b is not None and bool(CFEqual(a,b))


def can_press(el):
    import ui_control as ui
    return bool(attr(el,"AXEnabled")) and "AXPress" in ui.get_actions(el)


def press(el):
    from ApplicationServices import AXUIElementPerformAction
    return AXUIElementPerformAction(el,"AXPress")==0


def paste_control(root,window,person):
    if not header_is(window,person) or attr(window,"AXSheets"):
        return None
    editor = attr(root,"AXFocusedUIElement")
    if (role(editor) not in ("AXTextArea","AXTextField") or not same(attr(editor,"AXWindow"),window)
        or attr(editor,"AXSubrole")=="AXSearchField" or attr(editor,"AXValue") != ""):
        return None
    info = norm(attr(editor,"AXPlaceholderValue") or attr(editor,"AXDescription"))
    if info not in ("message","type a message","type a message here","message input","message text field"):
        return None
    menus = attr(attr(root,"AXMenuBar"),"AXChildren") or ()
    items = [el for menu in menus if label(menu)=="edit" for el in tree(menu)
             if role(el)=="AXMenuItem" and label(el)=="paste" and can_press(el)]
    return items[0] if len(items)==1 else None


@dataclass(frozen=True)
class Preview:
    window: object
    sheet: object
    button: object
    count: int


def inspect_preview(window,person,paths,count):
    """Only a dedicated attachment sheet with exact, countable files may qualify."""
    if not header_is(window,person):
        return None
    sheets = attr(window,"AXSheets") or [e for e in attr(window,"AXChildren") or () if role(e)=="AXSheet"]
    if len(sheets)!=1 or role(sheets[0])!="AXSheet":
        return None
    controls = tree(sheets[0])
    expected = sorted(norm(p.name) for p in paths)
    names, buttons, counts = [], [], []
    for el in controls:
        kind = role(el)
        if kind in ("AXTextField","AXTextArea") and attr(el,"AXValue"):
            return None
        if kind=="AXButton" and label(el) in ("send","send files","send documents") and can_press(el):
            buttons.append(el)
        if kind in ("AXStaticText","AXHeading","AXSheet"):
            text = label(el)
            if text.startswith(("send to ","to: ")) and text not in {"send to "+norm(person),"to: "+norm(person)}:
                return None
            if text in expected or re.search(r"\.[a-z0-9]{1,12}$",text):
                names.append(text)
            amount = re.fullmatch(r"(?:send )?(\d+) (?:files?|documents?|attachments?)",text)
            if amount:
                counts.append(int(amount[1]))
    # Do not infer the attachment count from one visible thumbnail in a carousel.
    if (sorted(names)!=expected or len(buttons)!=1 or not counts or set(counts)!={len(paths)}):
        return None
    return Preview(window,sheets[0],buttons[0],count)


def attach(app,person,paths):
    """None means manual paste. False means paste was attempted, so never repeat it."""
    check_front(app)
    count = copy_urls(paths)
    attempted = False
    try:
        root, window = context(app)
        paste = paste_control(root,window,person)
        if paste is None:
            return None
        if front()!=app or not clipboard_ok(count) or not same(window,attr(root,"AXFocusedWindow")):
            return None
        if not same(paste,paste_control(root,window,person)):
            return None
        attempted = True
        if not press(paste):
            return False
        for _ in range(6):
            time.sleep(.25)
            item = inspect_preview(window,person,paths,count)
            if item and same(window,attr(root,"AXFocusedWindow")) and front()==app:
                return item
    except Exception as error:
        print("[WhatsApp] Manual review needed:",type(error).__name__)
    return False if attempted else None


def send(app,person,paths,prior):
    """Reacquire and compare UI elements immediately before requesting a single press."""
    if not prior:
        return "There's no verified preview."
    check_front(app)
    root, window = context(app)
    current = inspect_preview(window,person,paths,prior.count)
    if (not current or not same(current.window,prior.window) or not same(current.sheet,prior.sheet)
            or not same(current.button,prior.button) or not clipboard_ok(prior.count)
            or front()!=app or not same(window,attr(root,"AXFocusedWindow")) or not can_press(current.button)):
        return "The chat or preview changed. I stopped before pressing Send."
    try:
        if press(current.button):
            return "I pressed Send. Check the WhatsApp chat for delivery."
    except Exception as error:
        print("[WhatsApp] Send status unknown:",type(error).__name__)
    return "I couldn't verify the send request. Check the chat before retrying."
