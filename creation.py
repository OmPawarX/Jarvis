"""Create one local item. Spoken words never become a shell command or a path."""
from contextlib import ExitStack
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

import mac_tools as mac


STANDARD = ("Desktop", "Documents", "Downloads")
CHOOSER = "Choose"
WORKSPACE = "NexusFiles"
EXTENSIONS = {"txt": ".txt", "text": ".txt", "plain text": ".txt",
              "markdown": ".md", "md": ".md", "csv": ".csv"}
SIMPLE = re.compile(r"[\w][\w .()'-]{0,79}")
HELP = 'Say a location like Documents, or say "in a folder I choose".'
PREFIX = re.compile(
    r"(?:(?:just |kindly )?(?:make|create|set up|add|write|save)(?: me)?"
    r"|(?:would you )?mind (?:creating|making)|i (?:need|want|could use|would like)"
    r"(?: you to (?:create|make))?|i['’]d like(?: you to (?:create|make))?) "
    r"(?:(?:a|an|one|the|my) )?(?:(?:new|blank|empty) )*"
    r"(?:(desktop|documents|downloads) )?"
    r"(?:(plain text|text|txt|markdown|csv) )?(folder|directory|file|note)\b[ ,]*(.*)",
    re.I | re.S)
LOCATION = re.compile(
    r"\b(?:on|in|inside(?: of)?|at|under|into|to) (?:my |the )?"
    r"(desktop|documents|downloads|nexus ?files|a folder I choose|a location I choose|"
    r"another folder|another location|a custom location|a different folder|a different location)"
    r"(?: folder)?\b", re.I)
LABEL = re.compile(r"^(?:(?:and )?(?:name|call) it|the name is|it should be|let['’]s call it|"
                   r"by the name of|with (?:the )?name(?: of)?|named|called|titled|name)\b[: ,]*",re.I)
BODY = re.compile(r"\s*:\s*|,? (?:saying|that says|containing|with (?:the )?(?:text|content)|"
                  r"and (?:then )?write(?: in it)?)\b[ ,:]*", re.I)
CONJUNCTION = re.compile(r"\b(?:and|then|or|inside|under|in|on|at|into|to|instead|don't|never|cancel)\b|,",re.I)


def validate(part):
    if not SIMPLE.fullmatch(part) or ".." in part or part.endswith((".", " ")):
        raise ValueError("Please give me one simple name without a path.")


@dataclass(frozen=True)
class NewItem:
    kind: str
    root: str = WORKSPACE
    name: str = ""
    subfolder: str = ""
    suffix: str = ""
    body: str = ""

    @property
    def location(self):
        if self.root == CHOOSER:
            return "in a folder you choose"
        where = "on your Desktop" if self.root == "Desktop" else "in " + self.root
        return f"in {self.subfolder} {where}" if self.subfolder else where

    def named(self, text):
        """Extract the destination independently of name order, including follow-ups."""
        tail = re.sub(r"(?:,? please| for me)+$", "", text.strip(), flags=re.I)
        tail = re.sub(r"\bin (?:the )?finder\b[, ]*|^for me\b[, ]*", "", tail, flags=re.I).strip()
        tail = re.sub(r"\band (?:put|place|save) it (?=(?:on|in|inside|under|into) )", "", tail, flags=re.I)
        matches = list(LOCATION.finditer(tail))
        if len(matches) > 1:
            raise ValueError("Which single location should I use?")
        root, sub = self.root, self.subfolder
        if matches:
            found = matches[0]
            key = found[1].replace(" ", "").casefold()
            root = next((s for s in (*STANDARD, WORKSPACE) if s.casefold() == key), CHOOSER)
            before, after = tail[:found.start()].strip(" ,"), tail[found.end():].strip(" ,")
            # "Plan in College on my Desktop" or "in College on my Desktop called Plan"
            sub = ""
            child = re.search(r"\b(?:in|inside|under) (?:the |my )?(.+?)(?: folder)?$", before, re.I)
            if child:
                sub = child[1].strip(' "“”')
                validate(sub)
                if root == CHOOSER or CONJUNCTION.search(sub):
                    raise ValueError(HELP)
                before = before[:child.start()].strip(" ,")
            if before and after:
                raise ValueError("Please say the name first and the destination last.")
            tail = before or after
        name = LABEL.sub("", tail).strip(' "“”')
        if not name or name.casefold() in {"it", "here", "there", "for me"} or tail.lower().startswith("for "):
            return replace(self, root=root, subfolder=sub)
        if CONJUNCTION.search(name):
            raise ValueError(HELP)
        if self.kind == "file":
            name = re.sub(r" dot (txt|text|md|csv)$", lambda m: EXTENSIONS[m[1].lower()], name, flags=re.I)
            ext = Path(name).suffix.lower()
            if ext and (ext not in EXTENSIONS.values() or self.suffix and self.suffix != ext):
                raise ValueError("Please use a text, Markdown or CSV filename.")
            if not ext:
                name += self.suffix or ".txt"
        validate(name)
        return replace(self, name=name, root=root, subfolder=sub)


def parse(command):
    match = PREFIX.fullmatch(command)
    if not match:
        return None
    root, fmt, noun, tail = match.groups()
    kind = "folder" if noun.lower() in ("folder", "directory") else "file"
    pieces = BODY.split(tail, maxsplit=1) if kind == "file" else [tail]
    head = pieces[0].strip().rstrip(".?!")
    if kind == "folder" and re.search(r"\b(?:and|then)\s+(?:then )?(?:create|write|save|put|add) (?:a )?(?:new )?note\b",head,re.I):
        if root or LOCATION.search(BODY.split(head, maxsplit=1)[0]):
            raise ValueError("Create the folder first, then ask for the file inside it.")
        return None  # Existing compound workspace workflow.
    subfolder = ""
    if kind == "file" and len(pieces) == 2:
        if not pieces[1].strip() or len(pieces[1]) > 5000:
            raise ValueError("Please dictate between one and 5,000 characters.")
        # Old commands like "Save note Plan in College: Study" refer to the workspace.
        if not root and not LOCATION.search(head) and (noun.lower()=="note" or (fmt or "").lower()=="text"):
            child = re.fullmatch(r"(.+?) in (.+)", head, re.I)
            if child and not CONJUNCTION.search(child[2]) and child[2].lower() not in ("finder","the finder"):
                head, subfolder = child.groups()
                validate(subfolder)
    if root and LOCATION.search(head):
        raise ValueError("Please specify one destination.")
    if kind == "folder" and fmt:
        raise ValueError("Did you want a file or a folder?")
    item = NewItem(kind, root.title() if root else WORKSPACE, subfolder=subfolder,
                   suffix=EXTENSIONS.get((fmt or "").lower(), ""),
                   body=pieces[1] if len(pieces) == 2 else "")
    return item.named(head)


def standard_directory(label):
    """Ask macOS for its per-user location. Do not create missing system folders."""
    if label not in STANDARD:
        raise ValueError(HELP)
    if sys.platform == "darwin":
        from Foundation import (NSFileManager, NSDesktopDirectory, NSDocumentDirectory,
                                NSDownloadsDirectory, NSUserDomainMask)
        directory = {"Desktop": NSDesktopDirectory, "Documents": NSDocumentDirectory,
                     "Downloads": NSDownloadsDirectory}[label]
        urls = NSFileManager.defaultManager().URLsForDirectory_inDomains_(directory, NSUserDomainMask)
        if not urls:
            raise FileNotFoundError(label)
        return Path(str(urls[0].path()))
    return Path.home() / label


def choose_directory():
    """Only the native chooser supplies custom paths, never the speech or model."""
    script = '''try
        set destinationFolder to choose folder with prompt "Choose where NEXUS should create the new item"
        return POSIX path of destinationFolder
    on error number -128
        return ""
    end try'''
    result = subprocess.run(["/usr/bin/osascript", "-e", script], check=True, timeout=150,
                            text=True, capture_output=True)
    chosen = result.stdout.removesuffix("\n")
    if not chosen:
        return None
    if not Path(chosen).is_absolute() or any(ord(c) < 32 for c in chosen):
        raise ValueError("I couldn't verify the selected folder.")
    return Path(chosen)


def create(item):
    """Exclusive creation, then independent verification before any success message."""
    if not isinstance(item, NewItem) or item.kind not in ("folder", "file"):
        raise ValueError("Invalid creation request.")
    validate(item.name)
    if item.subfolder:
        validate(item.subfolder)
    if item.kind == "file" and (Path(item.name).suffix.lower() not in EXTENSIONS.values() or len(item.body)>5000):
        raise ValueError("Please use a short text, Markdown or CSV file.")
    started = False
    where = item.location
    try:
        if item.root == CHOOSER:
            base = choose_directory()
            if base is None:
                return "Cancelled. Nothing was created."
            where = "in " + (base.name or "the chosen folder")
        elif item.root == WORKSPACE:
            base = mac.workspace()
        else:
            base = standard_directory(item.root)
        parent = base / item.subfolder if item.subfolder else base
        if item.root == WORKSPACE and item.subfolder:
            parent = mac.directory(item.subfolder)
        path = parent / item.name
        print(f"[Create] Target {path}", flush=True)
        with ExitStack() as stack:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(base, flags)
            stack.callback(os.close, fd)
            if item.subfolder:
                fd = os.open(parent.name, flags, dir_fd=fd)
                stack.callback(os.close, fd)
            if item.root == WORKSPACE:
                path = mac.item(parent, item.name)
            if item.kind == "folder":
                os.mkdir(path.name, mode=0o700, dir_fd=fd)
                started = True
            else:
                out = os.open(path.name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                              0o600, dir_fd=fd)
                started = True
                with os.fdopen(out, "w+b") as stream:
                    data = item.body.encode("utf-8")
                    stream.write(data)
                    stream.flush()
                    stream.seek(0)
                    if stream.read(len(data)+1) != data:
                        raise OSError("Content verification failed")
                    written = os.fstat(stream.fileno())
            entry = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
            matches = (stat.S_ISDIR(entry.st_mode) if item.kind == "folder" else
                       stat.S_ISREG(entry.st_mode) and os.path.samestat(written, entry))
            if not matches or not os.path.samestat(entry, path.lstat()):
                raise OSError("Target changed during verification")
    except ValueError as error:
        return str(error)
    except FileExistsError:
        return f"{item.name} already exists {where}. I left it unchanged."
    except (OSError, subprocess.SubprocessError) as error:
        print("[Create]", type(error).__name__, str(error), flush=True)
        if started:
            return f"I couldn't verify {item.name}. Please check the destination before trying again."
        if isinstance(error, PermissionError):
            return f"Access was denied {where}. Check Files and Folders for the app running NEXUS."
        if isinstance(error, (FileNotFoundError, NotADirectoryError)):
            return f"I couldn't find a regular folder {where}. Try choosing a folder instead."
        return f"I couldn't create it {where}. Check the terminal for details."
    print(f"[Create] Verified {path}", flush=True)
    reply = f"Created {path.name} {where}."
    if item.root != WORKSPACE:
        try:
            mac.finder(path, True)
        except (OSError, subprocess.SubprocessError) as error:
            print("[Finder]", type(error).__name__, str(error))
            reply += " Finder couldn't show it."
    return reply
