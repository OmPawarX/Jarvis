"""Build typed local tool requests. Never execute strings from a model."""
import json
import os
import re
import stat
import mac_tools as mac
import workflows as w
import creation

review_local = False


def trace(tool, **args):
    print(json.dumps({"tool": tool, "arguments": args}, ensure_ascii=False), flush=True)


def identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Choose a regular file.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def prepare_move(filename, destination, source=None):
    src = mac.item(mac.directory(source),filename)
    if not src.is_file():
        return "Which file should I move? Include its extension or say note and its name."
    dest = mac.directory(destination)
    out = mac.item(dest,src.name)
    if out.exists():
        return f"{src.name} already exists there. I left both locations unchanged."
    meta = dest.lstat()
    args = (src.name,source,destination,identity(src),(meta.st_dev,meta.st_ino))
    trace("prepare_move",filename=src.name,source=source or "NexusFiles",destination=dest.name)
    return w.ask([w.Step("move",args)],f"Move {src.name} from {src.parent.name} to {dest.name}?")


def commit_move(args):
    name,source,destination,signature,folder_id = args
    src = mac.item(mac.directory(source),name)
    folder = mac.directory(destination)
    meta = folder.lstat()
    if not src.exists() or identity(src)!=signature or folder_id!=(meta.st_dev,meta.st_ino):
        return "The file or destination changed. Please ask again."
    out = mac.item(folder,name)
    if out.exists():
        return "That filename is taken. I left the original alone."
    # Same filesystem only. Exclusive link creation cannot replace an existing entry.
    os.link(src,out,follow_symlinks=False)
    try:
        if identity(out)!=signature or identity(src)!=signature:
            return "I stopped before removing the original. Check both folders."
        src.unlink()
    except OSError:
        return "I couldn't finish the move. Check both folders."
    if src.exists() or identity(out)!=signature:
        return "I couldn't verify the move. Please check both folders."
    return f"Moved {name} into {folder.name}."


def request(text):
    original = mac.PREFIX.sub("",text.strip()).strip()
    text = original.rstrip(".?!")
    if re.match(r"^(?:delete|erase|trash|remove|send|forward|share|whatsapp)\b",text,re.I):
        if re.match(r"^(?:delete|erase|trash|remove)\b",text,re.I):
            return "I can't delete files in this version."
        return "For a file, name one chat and say on WhatsApp. Nothing was sent."
    if re.fullmatch(r"(?:open|launch) whatsapp(?: and|,| to) .+",text,re.I):
        return "Try saying send a file to a contact on WhatsApp. Nothing was sent."
    if re.match(r"^move\b",text,re.I) and not re.search(r"\bpages\b",text,re.I):
        m = re.fullmatch(r"move (?:my |the )?(?:(note|file) )?(.+?)(?: from (.+?))? (?:into|to) (?:the )?(?:folder )?(.+)",text,re.I)
        if not m:
            return "Which file and destination folder did you mean?"
        kind,name,source,dest = m.groups()
        if (kind or "").lower()=="note" and not name.lower().endswith(".txt"):
            name+=".txt"
        try:
            return prepare_move(name,dest,source)
        except ValueError as exc:
            return str(exc)
    save = re.fullmatch(r"(?:now )?save (?:a (?:text )?copy of )?(?:(?:the |this |that |my |last )?draft|it) as (.+)",text,re.I)
    if save:
        body = w.recent_body()
        if not body:
            return "I don't have a recent verified draft to save."
        try:
            item = creation.NewItem("file",suffix=".txt",body=body).named(save[1])
        except ValueError as error:
            return str(error)
        result = offer_item(item,direct=not review_local)
        if result.startswith("Created"):
            result += " That's a text copy of the original draft."
        return result
    try:
        item = creation.parse(original)
        if item:
            # Explicit creation never replaces an existing item. Indirect wishes stay proposals.
            explicit = not text.lower().startswith(("i could use ", "i need "))
            direct = explicit and (not review_local or (item.root==creation.WORKSPACE and (item.kind=="folder" or bool(item.body))))
            return offer_item(item, direct)
    except ValueError as error:
        return str(error)


def offer_item(item, direct=False):
    if not item.name:
        import time
        w.pending = (time.monotonic()+60, (w.Step("item_name",item),))
        return f"What should I call the {item.kind} {item.location}?"
    step = w.Step("create_"+item.kind, item)
    trace(step.tool if direct else "propose_"+step.tool, name=item.name,
          destination=item.root, subfolder=item.subfolder)
    if direct:
        return w.run([step], None)
    label = "a folder called " if item.kind == "folder" else ""
    return w.ask([step], f"Create {label}{item.name} {item.location}?")


def answer_item(command,key):
    """Complete a missing name or redirect a pending creation without writing yet."""
    import time
    expires, (step,) = w.pending
    item = step.value
    text = mac.PREFIX.sub("",command.strip()).strip().rstrip(".?!")
    if step.tool != "item_name":
        text = re.sub(r"^(?:put|make|create|save) it | instead$", "", text, flags=re.I)
    if text.title() in creation.STANDARD:
        text = "in " + text
    location = creation.LOCATION.fullmatch(text)
    if key == "confirm search" and step.tool != "item_name":
        return "Please say confirm to create it, or cancel."
    if step.tool != "item_name" and not location:
        return None
    w.reset()
    if key in ("cancel","cancel it","stop","never mind","nevermind","no","no thanks"):
        return "Cancelled."
    if time.monotonic()>expires:
        return "That request expired. Nothing was created."
    if key in ("yes","yeah","confirm","go ahead","it","you","um","uh","sure","what","hmm","sorry","pardon"):
        return offer_item(item)
    if re.match(r"^(?:create|make|open|close|quit|move|send|read|search|delete|forget|check|list|show|draft|write|launch|calculate|switch|save|share|set|learn)\b",text,re.I):
        return None
    try:
        return offer_item(item.named(text),direct=not review_local and step.tool=="item_name")
    except ValueError as error:
        return str(error) + " " + offer_item(item)


def propose(tool,argument,command):
    """Require a literal slot in the latest user turn and explicit approval."""
    if not isinstance(argument,str) or not argument.strip() or len(argument)>180:
        return "What name or search term should I use?"
    arg=argument.strip()
    if not re.search(r"(?<!\w)"+re.escape(arg)+r"(?!\w)",command,re.I):
        return "I didn't catch the exact name. Could you repeat it?"
    if re.search(r"\b(?:don't|never|not|instead|cancel|delete|send|share)\b",command,re.I):
        return "Could you clarify what you want me to do?"
    if tool=="create_folder":
        if not re.search(r"\b(?:folder|directory)\b",command,re.I):
            return "Did you want to create a folder?"
        if not re.fullmatch(r"[\w][\w .()-]{0,79}",arg) or ".." in arg or arg.endswith("."):
            return "Please use a simple folder name."
        # Only literal, user-specified locations can leave the workspace.
        if re.search(r"\b(?:desktop|downloads|documents|in|on|at|under|inside|into)\b", command, re.I):
            return 'Please say "create folder", the name, and where to put it.'
        return offer_item(creation.NewItem("folder",name=arg))
    elif tool=="finder":
        prompt=f"Look for {arg} in NexusFiles and show it in Finder?"
    elif tool=="search":
        prompt=f"Search Google in Safari for {arg}?"
    elif tool=="draft":
        prompt=f"Draft {arg} in a new Pages document?"
    else:
        return "I don't have that tool."
    steps=[w.Step(tool,arg)]
    if tool=="draft":
        steps.append(w.Step("pages"))
    trace("propose_"+tool,value=arg)
    return w.ask(steps,prompt)
