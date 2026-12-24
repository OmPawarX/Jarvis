"""Local, one-recipient WhatsApp workflow shared by the voice and text entry points.

The local model cannot call this module. Each pending turn is single-use.
"""
from dataclasses import dataclass, replace
import json
import re
import stat
import subprocess
import time
import unicodedata

import creation
import mac_tools as mac
import whatsapp_mac as desktop
import workflows as w
from narration import announce


@dataclass(frozen=True)
class Share:
    person: str = ""
    subject: str = ""
    location: str = ""
    files: tuple = ()
    app: object = None
    preview: object = None


PICK = {"", "a file", "a document", "file", "files", "documents", "the files", "the file",
        "some files", "these files", "this file", "multiple files", "my files", "a few files",
        "the document", "my documents", "select files", "choose files", "pick files"}
CANCEL = {"no", "no thanks", "stop", "cancel", "never mind", "nevermind", "cancel it", "don't send", "don't send it"}
GENERIC = {"yes", "yes please", "confirm", "go ahead", "send", "send it", "sure", "yeah", "ok",
           "do it", "you", "um", "uh", "hmm", "pardon", "what", "sorry"}
RECIPIENT = "Who should receive the files on WhatsApp? Say one chat name, or cancel."
LOCATION = "Which folder is it in? Say Desktop, Documents, Downloads, NexusFiles, or choose files."
NO_SEND = "Nothing was sent."
FOLDER = r"(?:desktop|documents|downloads|nexus ?files)"
WHATSAPP = r"(?:whats?['’]? ?app|whataspp)"
TIMEOUT = 120


def norm(value):
    return " ".join(unicodedata.normalize("NFC",value).casefold().split())


def trace(tool, count=0):
    print(json.dumps({"tool":"whatsapp_"+tool,"file_count":count}), flush=True)


def question(step, share, prompt):
    w.pending = (time.monotonic()+TIMEOUT, (w.Step("wa_"+step, share),))
    return prompt


def person_name(raw):
    name = re.sub(r"^(?:to |the chat (?:called |named )?)", "", raw.strip(), flags=re.I).strip(' "“”')
    if (not re.fullmatch(r"[\w][\w .’'-]{0,69}",name)
            or norm(name) in GENERIC | CANCEL | {"someone","somebody","them","that person","him","her","everyone","anyone","me","it","my friend","the group"}
            or re.search(r"\b(?:and|or|then|instead|also|except|all|send|delete|attach|confirm|cancel|don't|not|to)\b",name,re.I)):
        return ""
    return name


def parse(text):
    """Accept explicit WhatsApp requests only. Split chat, file and location literally."""
    text = re.sub(r"(?i)(?:,? please| for me)+$", "", text.strip().rstrip(".?!"))
    if not re.search(r"\b"+WHATSAPP+r"\b",text,re.I):
        return None
    text = re.sub(r"^(?:open|launch) "+WHATSAPP+r"(?:,? (?:and |then )?(?:please )?)(?=(?:send|share)\b)", "", text, flags=re.I)
    m = re.match(r"^(?:(?:send|share)\b|"+WHATSAPP+r" (?:(?:send|share) )?)(.*)$",text,re.I)
    if not m:
        return None
    rest = re.sub(r"\b(?:via|on|using|through|over|by) "+WHATSAPP+r"\b", "", m[1], flags=re.I).strip(" ,")
    rest = re.sub(r"^"+WHATSAPP+r"\b[, ]*", "", rest, flags=re.I)
    if re.search(r"\b(?:messages?|text message|a link|delete|remove|forward|instead|don't|cancel)\b",rest,re.I):
        raise ValueError("I can help with file attachments for one WhatsApp chat. " + NO_SEND)
    words = re.split(r"\s+to\s+", " "+rest, flags=re.I)
    if len(words)>2:
        raise ValueError("Please name one file and one WhatsApp chat. " + NO_SEND)
    person = person_name(words[1]) if len(words)==2 else ""
    subject = re.sub(r"^me ", "",words[0].strip(" ,"),flags=re.I)
    loc = re.search(r"\b(?:from|in|on) (.+)$", subject, re.I)
    location = loc[1] if loc else ""
    if loc:
        subject = subject[:loc.start()].strip(" ,")
    if norm(subject) in PICK:
        subject = ""
    else:
        subject = re.sub(r"^(?:(?:the|my|a) )?(?:(?:file|document|note|pdf file|text file) (?:named |called )?)?", "", subject, flags=re.I).strip(' "“”')
    return Share(person, subject, location)


def signature(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or path.name.startswith(".") or any(ord(c)<32 for c in str(path)):
        raise ValueError("Please select a regular, visible file.")
    if info.st_size == 0:
        raise ValueError(f"{path.name} is empty. Please add some content first.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def named_files(subject, location):
    loc = re.fullmatch(r"(?:(?:the |my )?(.+?)(?: folder)? (?:on|in|under) )?(?:the |my )?("+FOLDER+r")(?: folder)?",location,re.I)
    if not loc:
        raise ValueError(LOCATION)
    name = norm(loc[2]).replace(" ", "")
    base = mac.ROOT if name=="nexusfiles" else creation.standard_directory(name.title())
    if not stat.S_ISDIR(base.lstat().st_mode):
        raise ValueError("Please choose a regular folder.")
    if loc[1]:
        creation.validate(loc[1])
        base = mac.item(base,loc[1])
        if not stat.S_ISDIR(base.lstat().st_mode):
            raise ValueError("Please choose a regular folder.")
    entries = [p for p in base.iterdir() if not p.name.startswith(".")]
    results = []
    for token in re.split(r"\s+and\s+|,\s*",subject,flags=re.I):
        token = re.sub(r"\s+dot\s+([a-z0-9]{1,8})$",r".\1",token.strip(),flags=re.I)
        token = re.sub(r"\s+(pdf|txt|csv|docx|xlsx|pptx|jpg|png|mp4|zip)$",r".\1",token,flags=re.I)
        if not token or "/" in token or ".." in token or token.startswith("."):
            raise ValueError("Please use a filename without a path.")
        matches = [p for p in entries if norm(p.name)==norm(token) or ("." not in token and norm(p.stem)==norm(token))]
        if len(matches)!=1:
            if matches:
                raise ValueError(f"More than one item matches {token}. Say the full filename, including its extension.")
            raise ValueError(f"I couldn't find {token} in {base.name}. Try the full filename or use the file picker.")
        results.append(matches[0])
    return results


def verify(share):
    if not share.files or any(signature(path)!=stamp for path,stamp in share.files):
        raise ValueError("The selected files changed. Start again.")


def prepare(share):
    if not share.person:
        return question("who",share,RECIPIENT)
    if share.subject and not share.location:
        return question("where",share,NO_SEND+" "+LOCATION)
    if share.subject:
        paths = named_files(share.subject,share.location)
    else:
        print("[WhatsApp] Select one or more files in the Mac dialog, or cancel.",flush=True)
        announce("Select the files you want to share.")
        paths = desktop.pick_files()
    if not paths:
        return "Cancelled. " + NO_SEND
    if len(set(norm(p.name) for p in paths))!=len(paths):
        return "Two selected files have the same name. Choose them separately. " + NO_SEND
    files = tuple((p,signature(p)) for p in paths)
    trace("review",len(files))
    for p,_ in files:
        print("[WhatsApp] Review",p,flush=True)
    announce("Opening WhatsApp for review.")
    app = desktop.open_chat(share.person)
    names = ", ".join(p.name for p in paths) if len(files)<=3 else f"{len(files)} files listed in Terminal"
    return question("attach",replace(share,files=files,app=app),
                    f"Check {share.person}'s chat and {names}. Say attach files to replace the clipboard, or cancel.")


def attach(share):
    verify(share)
    paths = [p for p,_ in share.files]
    trace("attach",len(paths))
    announce("Preparing the attachments.")
    preview = desktop.attach(share.app,share.person,paths)
    if preview is None:
        return ("I copied the files. Check the chat, press Command V, review the attachments and click Send yourself.")
    if preview is False:
        return "I couldn't verify the preview. Check WhatsApp and finish manually if everything looks right."
    return question("send",replace(share,preview=preview),
                    f"Check the preview for {share.person}. Say confirm send to, followed by the chat name, or cancel.")


def advance(stage, share, text, key):
    if stage=="who":
        return prepare(replace(share,person=person_name(text)))
    if stage=="where":
        if key in ("pick files","choose files","choose a file","file picker","select files"):
            return prepare(replace(share,subject=""))
        raw = re.sub(r"^(?:from|on|in) ", "", text, flags=re.I)
        if not re.search(r"\b"+FOLDER+r"(?: folder)?$",raw,re.I):
            return question(stage,share,LOCATION)
        return prepare(replace(share,location=raw))
    if stage=="attach":
        return attach(share)
    if stage=="send":
        verify(share)
        trace("request_send",len(share.files))
        return desktop.send(share.app,share.person,[p for p,_ in share.files],share.preview)
    raise ValueError("Please start a new WhatsApp request.")


def handle(command,key):
    """Only a separate, explicit confirmation can request the Send button."""
    text = mac.PREFIX.sub("",command.strip()).strip().rstrip(".?!")
    pending = w.pending
    step = pending[1][0] if pending else None
    active = step and step.tool.startswith("wa_")
    try:
        if active:
            stage, share = step.tool[3:],step.value
            if key in CANCEL or time.monotonic()>pending[0]:
                w.reset()
                result = "Cancelled." if key in CANCEL else "That request expired."
                return result + (" Remove the preview in WhatsApp." if stage=="send" else " "+NO_SEND)
            # An unrelated action disarms the request. A short "yes" never authorizes it.
            if re.match(r"^(?:open|close|create|make|save|read|write|check|calculate|send |share |search|move|delete|forget|clear session|chat mode|start conversation|auto mode|automatic mode|command mode|exit chat|let's chat|lets chat|back to commands)\b",key) and key not in GENERIC:
                w.reset()
            else:
                if stage=="attach" and key not in ("attach file","attach files","attach the files","attach the file"):
                    return "Check the chat first, then say attach files or cancel."
                if stage=="send" and norm(text)!=norm("confirm send to "+share.person):
                    if key.startswith("confirm send to "):
                        w.reset()
                        return "That name didn't match. I stopped. Check the preview in WhatsApp."
                    return "Say confirm send to, followed by the chat name, or cancel."
                if key in GENERIC:
                    return RECIPIENT if stage=="who" else LOCATION
                # Clear approval before any OS operation to prevent retries on an exception.
                w.reset()
                return advance(stage,share,text,key)
        if re.match(r"^(?:confirm send\b|attach (?:the )?files?\b)",key):
            return "There's no pending WhatsApp request."
        share = parse(text)
        if share:
            w.reset()
            return prepare(share)
    except Exception as error:
        w.reset()
        print("[WhatsApp]",type(error).__name__,str(error),flush=True)
        if isinstance(error,PermissionError):
            return "Access was denied. Check Files and Folders for the app running NEXUS."
        if isinstance(error,FileNotFoundError):
            return "I couldn't find the folder or file. Please check its location."
        if isinstance(error,ValueError):
            return str(error)
        return "I couldn't verify that step. Check WhatsApp before trying again."
    return None
