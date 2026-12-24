"""Narrow local tools shared by the text and speech front ends."""
import re
import subprocess
from pathlib import Path

ROOT = Path.home() / "NexusFiles"
PREFIX = re.compile(r"^(?:(?:hey|nexus|ok|okay|please|can you|could you|would you)[, ]+)+", re.I)


def workspace():
    if ROOT.is_symlink() or (ROOT.exists() and not ROOT.is_dir()):
        raise ValueError("I need a regular NexusFiles folder in your home directory.")
    ROOT.mkdir(mode=0o700, exist_ok=True)
    return ROOT


def item(parent, name):
    name = name.strip()
    if not re.fullmatch(r"[\w][\w .()-]{0,79}", name) or name.endswith(".") or ".." in name:
        raise ValueError("Use a simple file or folder name without a path.")
    matches = [p for p in parent.iterdir() if p.name.casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError("Several names match. Please rename one in Finder.")
    path = matches[0] if matches else parent / name
    if path.is_symlink():
        raise ValueError("I won't follow a symbolic link.")
    return path


def directory(name):
    root = workspace()
    if not name:
        return root
    path = item(root, name)
    if not path.is_dir():
        raise ValueError("Create that folder in NexusFiles first.")
    return path


def finder(path, reveal=False):
    subprocess.run(["/usr/bin/open", *(["-R"] if reveal else []), str(path)],
                   check=True, capture_output=True, timeout=6)
    return f"I asked Finder to show {path.name}."


_listing = None


def list_request(command):
    """Read a single chosen directory. Never execute filenames as instructions."""
    import creation
    import time
    global _listing
    text = PREFIX.sub("",command).lower().replace("’","'").strip(" ?.!")
    text = re.sub(r"^(?:(?:now|tell me|please|just) )+| (?:please|for me)$","",text)
    if text in ("next files","list the next files","read the next files","more files","next six files"):
        if not _listing or _listing[0] < time.monotonic():
            return "Please ask for a file list first."
        expiry, names = _listing
        _listing = (expiry,names[6:]) if len(names)>6 else None
        return ", ".join(names[:6]) + (". Say next files for more." if _listing else ".")
    match = re.fullmatch(
        r"(?:(?:list|show|read out|give|name)(?: me)? (?:a list of )?|(?:what|which) )"
        r"(?:(?:all|of|the|my|available|visible) )*"
        r"(?:(desktop|documents|downloads) )?"
        r"(files and folders|folders and files|files|folders|items|documents)"
        r"(?: (?:are|do i have|can you see|are present|are available|are there|are stored))?"
        r"(?: (?:on|in|inside|under|from|at) (.+))?",text)
    if not match:
        alt = re.fullmatch(r"(?:what's|what is|what do i have|what can you see|show me what's|list everything) (?:there )?(?:on|in|inside) (?:my |the )?(desktop|documents|downloads|nexus ?files)(?: folder)?",text)
        if not alt:
            return None
        loc, kind = alt[1], "items"
    else:
        if match[1] and match[3]:
            return "Please name one folder to list."
        loc, kind = match[1] or match[3] or "nexusfiles", match[2]
    _listing = None
    loc = re.sub(r"^(?:my|the) | folder$","",loc)
    root = re.fullmatch(r"(?:(.+?)(?: folder)? (?:in|on|under) (?:the |my )?)?(desktop|documents|downloads|nexus ?files)",loc)
    try:
        if root:
            parent = root[2].replace(" ","")
            folder = ROOT if parent=="nexusfiles" else creation.standard_directory(parent.title())
            if folder.is_symlink():
                return "I won't follow a symbolic link."
            if root[1]:
                folder = item(folder,root[1])
        elif loc in ("a folder i choose","another folder","a different folder"):
            folder = creation.choose_directory()
            if not folder:
                return "Cancelled."
        else:
            folder = item(ROOT,loc)
        if folder.is_symlink():
            return "I won't follow a symbolic link."
        names = []
        for p in folder.iterdir():
            if p.name.startswith(".") or p.is_symlink():
                continue
            is_folder = p.is_dir()
            if kind=="folders" and not is_folder:
                continue
            if not (is_folder or p.is_file()):
                continue
            # Escape terminal control characters in unusual names.
            visible = "".join(c if c.isprintable() else "?" for c in p.name)
            names.append(visible + (" (folder)" if is_folder else ""))
        names.sort(key=str.casefold)
        print("[Files]",folder,flush=True)
        for index, name in enumerate(names,1):
            print(f"  {index}. {name}",flush=True)
        if not names:
            return f"I found no visible {kind} in {folder.name}."
        if len(names)>6:
            _listing = (time.monotonic()+120,names[6:])
        count = f"{len(names)} in {folder.name}. "
        return count + ", ".join(names[:6]) + (". Say next files for more." if _listing else ".")
    except PermissionError:
        return "Access was denied. Check Files and Folders for the app running NEXUS."
    except (FileNotFoundError,NotADirectoryError):
        return "I couldn't find that folder. Check its name and location."


def files(command):
    text = PREFIX.sub("", command.strip()).strip()
    if ":" not in text and not re.search(r" saying | with text ", text, re.I):
        text = text.rstrip(".?!")
    if re.fullmatch(r"(?:open|show) (?:my |the )?(?:desktop|documents|downloads)(?: folder)?",text,re.I):
        import creation
        label = re.search(r"desktop|documents|downloads",text,re.I)[0].title()
        return finder(creation.standard_directory(label))
    if text.casefold() in ("open nexus files", "open nexusfiles", "open my workspace"):
        return finder(workspace())
    show = re.fullmatch(r"(?:open|show) (?:the )?folder (.+)", text, re.I)
    if show:
        return finder(directory(show[1]))
    listing = list_request(text)
    if listing is not None:
        return listing
    read = re.fullmatch(r"(read|show|find|reveal) (?:the )?(note|file) (.+?)(?: in (.+))?", text, re.I)
    if read:
        name, folder = read[3], read[4]
        if read[2].lower() == "note" and not name.lower().endswith(".txt"):
            name += ".txt"
        path = item(directory(folder), name)
        if not path.is_file():
            return "I couldn't find that file in the requested folder."
        if read[1].lower() != "read":
            return finder(path, True)
        if path.suffix.lower() != ".txt":
            return "I can only read plain text files."
        with path.open(encoding="utf-8") as stream:
            body = stream.read(401)
        return body[:400] + ("… There's more in the file." if len(body)>400 else "") if body else "The file is empty."


def osa(script):
    return subprocess.run(["/usr/bin/osascript", "-e", script], check=True, text=True,
                          capture_output=True, timeout=6).stdout.strip()


def system(key):
    if key in ("battery", "battery level", "check battery", "battery percentage", "what's my battery level"):
        output = subprocess.run(["/usr/bin/pmset","-g","batt"], check=True,
                                capture_output=True, text=True, timeout=5).stdout
        match = re.search(r"(\d{1,3})%", output)
        return f"Battery is at {match[1]}%." if match else "Battery level unavailable."
    level = re.fullmatch(r"set (?:the |my )?volume (?:to )?(\d{1,3})(?:\s*(?:%|percent|per cent))?", key)
    if level:
        n = int(level[1])
        if n > 100:
            return "Choose a volume between zero and 100."
        osa(f"set volume output volume {n}")
    elif key in ("mute", "mute volume", "mute sound", "unmute", "unmute volume", "unmute sound"):
        osa("set volume " + ("without" if key.startswith("un") else "with") + " output muted")
    elif key not in ("check volume", "volume", "what's the volume", "what is the volume", "volume level"):
        return None
    actual = osa("output volume of (get volume settings)")
    muted = osa("output muted of (get volume settings)")
    if not actual.isdigit() or muted not in ("true","false"):
        return "I couldn't verify the volume on this device."
    return f"Volume is {actual}%, " + ("muted." if muted == "true" else "unmuted.")


def handle(command, key):
    try:
        return system(key) or files(command)
    except FileExistsError:
        return "That name already exists. I left it unchanged."
    except (ValueError, UnicodeError) as error:
        return "I couldn't read that as UTF-8." if isinstance(error, UnicodeError) else str(error)
    except (OSError, subprocess.SubprocessError) as error:
        print("Local tool error:", type(error).__name__)
        return "I couldn't complete that action. Check the device or folder permissions."
