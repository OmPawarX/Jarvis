"""Voice workflows. Only the executor can use tools. Drafts and notes stay data."""
import json
import re
import subprocess
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from whatsapp import Share
from urllib.parse import urlencode

import mac_tools as mac
import creation
from narration import announce
from voice_style import bad_model_reply
from pages_control import create_pages_document


@dataclass(frozen=True)
class Step:
    tool: str
    value: "str | tuple | creation.NewItem | Share" = ""


pending = None
_recent = None


def forget_draft():
    global _recent
    _recent = None


def recent_body():
    if _recent and time.monotonic() < _recent[0]:
        return _recent[1]
    forget_draft()
    return None


def offer_read():
    if not recent_body():
        return last_draft()
    return ask([Step("recall")], "Did you want me to read your recent draft aloud?")


def offer_leave():
    return ask([Step("draft","a leave application for tomorrow"),Step("pages")],
               "Would you like a leave application for tomorrow in Pages?")


def last_draft():
    if _recent and time.monotonic() < _recent[0]:
        return "Here's the draft I created. " + _recent[1]
    forget_draft()
    return "I don't have a recent verified draft to read."


def reset():
    global pending
    pending = None


def ask(steps, prompt):
    global pending
    pending = (time.monotonic() + 90, tuple(steps))
    return prompt + " Say confirm or cancel."


def pages_transcript(text):
    """Only correct these recognition errors in a Pages drafting request."""
    text = re.sub(r"^(?:hey[ ,]+)?next(?: is)?[ ,]+(?=(?:open|launch) (?:the )?pages\b)",
                  "", text, flags=re.I)
    return text


COLLEGE_LEAVE = "a leave application for tomorrow explaining that I cannot attend college"


def draft(topic, client):
    schema = {"type":"object","properties":{"document":{"type":"string","maxLength":1500}},
              "required":["document"],"additionalProperties":False}
    result = client().chat(model="qwen3:4b", think=False, keep_alive="15m", format=schema,
        messages=[{"role":"system","content":
            "Return JSON with one document field containing the requested plain text under 90 words. "
            "Preserve relative dates like tomorrow. Use placeholders for unknown names. "
            "Do not invent reasons, personal data or facts. No commentary or tool calls. /no_think"},
            {"role":"user","content":topic + " /no_think"}],
        options={"temperature":0.2,"num_predict":768,"num_ctx":4096})
    body = (result.message.content or "").strip()
    reason = getattr(result, "done_reason", None)
    print(f"[Draft] stop={reason}, characters={len(body)}")
    if reason == "length":
        raise ValueError("generation limit reached")
    if "</think>" in body:
        body = body.rsplit("</think>",1)[1].strip()
    if "<think>" in body:
        raise ValueError("unfinished reasoning block")
    if body.startswith("{"):
        doc = json.loads(body)
        if set(doc) != {"document"} or not isinstance(doc["document"], str):
            raise ValueError("unexpected draft fields")
        body = doc["document"].strip()
    if not body or "<think>" in body or "</think>" in body or bad_model_reply(body):
        raise ValueError("empty or invalid document")
    if len(body)>2000:
        raise ValueError("document over 2000 characters")
    return body


def compose(topic, client):
    try:
        return draft(topic, client), False
    except Exception as exc:
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        print("[Draft] Failed:", detail)
        if topic == COLLEGE_LEAVE:
            return ("Subject: Leave request for tomorrow\n\nDear [Recipient],\n\n"
                    "I will be unable to attend college tomorrow and request leave for the day. "
                    "I will catch up on any missed coursework.\n\nThank you for your consideration.\n\n"
                    "Yours sincerely,\n[Your name]"), True
        if not re.fullmatch(r"(?:(?:a|the) )?(?:short )?leave application for tomorrow",topic,re.I):
            raise
        print("[Draft] Using local leave template")
        return ("Subject: Leave request for tomorrow\n\nDear [Recipient],\n\n"
                "I am writing to request one day of leave tomorrow. "
                "Please let me know if you need any further information.\n\n"
                "Thank you for considering my request.\n\nYours sincerely,\n[Your name]"), True


def find_file(name):
    root = mac.workspace()
    # One level below NexusFiles, like the note tools. Never open the document.
    directories = [root] + [p for p in root.iterdir() if not p.is_symlink()
                            and not p.name.startswith(".") and p.is_dir()]
    term = name.casefold().replace("résumé","resume")
    matches = []
    for folder in directories:
        for path in folder.iterdir():
            if path.is_symlink() or path.name.startswith(".") or not path.is_file():
                continue
            label = path.name.casefold().replace("résumé","resume")
            if term in label:
                matches.append(path)
    if not matches:
        return "No match in NexusFiles or its immediate subfolders."
    if len(matches)>1:
        return f"I found {len(matches)} matches. Try a more specific filename."
    return mac.finder(matches[0], True)


def run(steps, client, *, pages_open=False):
    """Execute in order. Never send tool output back through the command parser."""
    global _recent
    if any(step.tool == "pages" for step in steps):
        forget_draft()
    folder = body = None
    template = False
    replies = []
    document = "draft"
    for step in steps:
        name, value = step.tool, step.value
        print("[Tool]", name, flush=True)
        try:
            if name == "move":
                from actions import commit_move
                return commit_move(value)
            if name in ("create_folder","create_file"):
                if value.root==creation.CHOOSER:
                    announce("Choose a destination in the folder window.")
                else:
                    announce(f"Creating {value.name} {value.location}.")
                return creation.create(value)
            if name == "recall":
                return last_draft()
            if name == "folder":
                folder = mac.item(mac.workspace(), value)
                folder.mkdir(mode=0o700, exist_ok=True)
                if folder.is_symlink() or not folder.is_dir():
                    raise ValueError("Invalid folder")
            elif name == "note":
                if folder is None or not body:
                    raise ValueError("Missing note information")
                path = mac.item(mac.directory(folder.name),value if value.lower().endswith(".txt") else value+".txt")
                with path.open("x",encoding="utf-8") as f:
                    f.write(body)
                if path.read_text(encoding="utf-8") != body:
                    raise ValueError("Readback failed")
                replies.append(f"Saved {path.name} in {folder.name}.")
            elif name == "load_note":
                title, folder_name = value
                path = mac.item(mac.directory(folder_name), title if title.lower().endswith(".txt") else title+".txt")
                if not path.is_file():
                    return "I couldn't find that note in NexusFiles."
                with path.open(encoding="utf-8") as source:
                    body = source.read(5001)
                if not body.strip() or len(body)>5000 or "\x00" in body:
                    return "I need a nonempty plain text note of up to 5,000 characters."
            elif name == "text":
                body = value
            elif name == "draft":
                document = "application" if re.search(r"\bapplication\b",value,re.I) else "draft"
                announce("I'm drafting your application." if document=="application" else "I'm working on your draft.")
                body, template = compose(value,client)
            elif name == "pages":
                announce("I'm writing it in a new document." if pages_open else "I'm opening Pages and writing it in a new document.")
                if not body or not create_pages_document(body).get("verified"):
                    return "I couldn't verify the new document. Please check Pages."
                _recent = (time.monotonic()+180,body)
                if template:
                    replies.append("I used a local template.")
                replies.append(f"Your {document} is ready in Pages. It's unsaved.")
            elif name == "readback":
                replies.append(body)
            elif name == "finder":
                replies.append(find_file(value))
            elif name == "search":
                url = "https://www.google.com/search?" + urlencode({"q":value})
                subprocess.run(["/usr/bin/open","-b","com.apple.Safari",url],
                               capture_output=True,check=True,timeout=8)
                replies.append("I asked Safari to search Google for " + value + ".")
            elif name in ("battery","volume"):
                replies.append(mac.system("check "+name))
            else:
                raise ValueError("Unsupported tool")
        except FileExistsError:
            return "That name is already taken. I didn't overwrite anything."
        except Exception as exc:
            print("Stopped at",name,type(exc).__name__)
            return " ".join(replies + [{"draft":"I couldn't get a complete draft. I left Pages unchanged.",
                "pages":"I couldn't verify Pages. Check its Automation permission.",
                "note":"I couldn't verify that note. Please check NexusFiles."}.get(name,f"I stopped at the {name} step.")])
    return " ".join(replies)


# For less structured requests, Qwen proposes tool names only. Arguments are
# copied from the request by Python. No generated commands, URLs or paths.
def model_plan(text, client):
    tools = ["battery","volume","draft","pages","readback","search","finder"]
    schema = {"type":"object","properties":{"steps":{"type":"array","maxItems":4,
              "items":{"type":"string","enum":tools}}},"required":["steps"],"additionalProperties":False}
    response = client().chat(model="qwen3:4b",think=False,format=schema,keep_alive="15m",
        messages=[{"role":"system","content":"Plan tools in order. battery and volume only read. "
                   "For a document use draft then pages, followed by readback only if asked. "
                   "For Safari use search. For a local file use finder. Unsupported requests get an empty array."},
                  {"role":"user","content":text}],options={"temperature":0,"num_predict":80})
    data = json.loads(response.message.content)
    if type(data) is not dict or set(data)!={"steps"} or type(data["steps"]) is not list:
        raise ValueError("Bad plan")
    return data["steps"]


def handle(command, key, client, *, pages_open=False):
    global pending
    previous = pending
    reset()
    if key in ("confirm","yes confirm","confirm search","go ahead","cancel","never mind"):
        if key in ("cancel","never mind"):
            return "Cancelled." if previous else "Nothing is pending."
        if not previous or time.monotonic() > previous[0]:
            return "No current request to confirm."
        return run(previous[1],client)
    text = mac.PREFIX.sub("",command.strip()).strip()
    text = pages_transcript(text)
    plain = text.rstrip(".?!")
    def match(pattern):
        return re.fullmatch(pattern,plain,re.I|re.S)

    transfer = match(r"(?:open|copy|put|move) (?:my |the )?note (.+?)(?: (?:from|in) (.+?))? (?:in|into|to) pages(?: and read it (?:back|aloud)(?: to me)?)?")
    if transfer:
        if plain.lower().startswith("move "):
            return "I can copy your note into Pages and keep the original. Say copy note followed by its name and into Pages."
        steps = [Step("load_note",transfer.groups()),Step("pages")]
        if " and read it " in plain.lower():
            steps.append(Step("readback"))
        return run(steps,client)

    search = match(r"(?:(?:open|launch) safari[, ]+(?:and )?(?:then )?(?:search(?: for)?|look up)|search (?:in |on )?safari for) (.+)")
    reverse = match(r"(?:search for|look up) (.+?) (?:on|in|using) safari")
    if search or reverse:
        query = (search or reverse)[1].strip()
        if not 1 <= len(query) <= 240:
            return "Please give me a shorter search."
        return ask([Step("search",query)],f"Search Google in Safari for {query}?")

    file = match(r"(?:find|locate|show|reveal) (?:my |the )?(.+?)(?:,? (?:and )?(?:show|reveal) (?:it |that )?)? ?in finder")
    if file or key in ("find my resume","find my résumé"):
        return run([Step("finder",file[1] if file else "resume")],client)

    folder = re.fullmatch(r"(?:create|make) (?:a )?(?:new )?folder (?:called |named )?(.+?)(?:, | and | then |, and )(?:then )?(?:create|save|write|add|put) (?:a )?(?:new )?note(?: (?:called |named )?(.+?))?(?: (?:inside it|in it|there|inside))?(?: saying | with text |: )(.+)", text,re.I|re.S)
    if folder:
        directory, title, content = folder.groups()
        title = title or "Note"
        if title.casefold() in ("inside it","in it","there","inside"):
            title = "Note"
        if any(not re.fullmatch(r"[\w][\w .()-]{0,69}",v) or ".." in v or v.endswith(".")
               for v in (directory,title)) or len(content)>5000:
            return "Please use short names and a simple note."
        return run([Step("folder",directory),Step("text",content),Step("note",title)],client)
    if re.match(r"(?:create|make) (?:a )?(?:new )?folder ",plain,re.I) and re.search(r"\b(?:and|then) (?:create|write|save|put|add|open|delete|send)\b",plain,re.I):
        return "Try saying create folder College and save note Plan saying Prepare the demo."

    plain = re.sub(r", +and read ", " and read ", plain, flags=re.I)
    suffix = re.search(r",? (?:and |then |and then )?read (?:it|that|the draft) (?:back|aloud|out loud)(?: to me)?$",plain,re.I)
    request = plain[:suffix.start()] if suffix else plain
    # Use the context of the previous Pages launch. Only create a NEW document.
    # Reserve the literal "Write in Pages: ..." route for verbatim dictation.
    request = re.sub(r"^(?:(?:now|then|please|okay|can you|could you)[, ]+)+","",request,flags=re.I)
    blank = re.fullmatch(
        r"(?:(?:open|launch) (?:the )?pages[, ]+(?:and )?)?"
        r"(?:take|open|start|create|make|use|give me) (?:a |an |the )?(?:(?:new|blank|empty|fresh) )+"
        r"(?:pages )?(?:document|doc|page)(?: in pages)?[, ]+(?:(?:and|then) )*(.+)",request,re.I)
    if blank:
        request = blank[1]
    continuation = re.fullmatch(r"(?:write|compose|draft|prepare|make) (?:me )?(.+)",request,re.I)
    if (blank or pages_open) and continuation and not re.search(r"\b(?:in|using) pages\b",request,re.I):
        details = continuation[1]
        if re.search(r"\b(?:application|letter|essay|speech|email|report|invitation|proposal|summary|poem)\b",details,re.I):
            request = "draft " + details + " in Pages"
    if re.fullmatch(r"(?:write|draft|prepare|compose) (?:an? )?(?:(?:leave|live) )?application "
                    r"(?:in it |in there )?(?:saying |explaining )?(?:that )?i (?:can't|can’t|cannot|won't|won’t|will not) "
                    r"(?:(?:come|go) to|attend|be attending) (?:my |the )?college tomorrow",request,re.I):
        request = "draft "+request.split(" ",1)[1]+" in Pages"
    doc = re.fullmatch(r"(?:(?:open|launch) (?:the )?pages(?: app)?[, ]+(?:and )?(?:then )?(?:draft|compose|write)|(?:draft|compose|write) in pages) (.+)",request,re.I)
    alt = re.fullmatch(r"(?:draft|compose|write|prepare) (.+?) (?:using|in) pages",request,re.I)
    if doc or alt:
        topic = (doc or alt)[1].rstrip(", ").strip()
        topic = re.sub(r"\b(application|letter|report|essay|invitation|proposal) (?:in it|in there|on it)\b",r"\1",topic,flags=re.I)
        if re.fullmatch(r"(?:an? )?(?:(?:leave|live) )?application (?:saying |explaining )?(?:that )?"
                        r"i (?:can't|can’t|cannot|won't|won’t|will not) (?:(?:come|go) to|attend|be attending) "
                        r"(?:my |the )?college tomorrow",topic,re.I):
            topic = COLLEGE_LEAVE
        topic = re.sub(r"^((?:(?:a|the) )?(?:short )?)live application(?= for tomorrow$)",
                       r"\1leave application", topic, flags=re.I)
        if re.search(r"\b(?:application|letter|email|essay|report|speech|invitation|proposal|summary|poem)\b",topic,re.I) or re.match(r"draft|compose|prepare",request,re.I):
            steps = [Step("draft",topic), Step("pages")]
            if suffix:
                steps.append(Step("readback"))
            return run(steps,client,pages_open=pages_open)

    # Natural-language plan mode is explicit so ordinary dictation remains literal.
    if key.startswith("plan ") or re.fullmatch(r"(?:check|tell me|check my|tell me my) (?:battery(?: level)? and (?:my )?volume|volume and (?:my )?battery(?: level)?)",key):
        goal = re.sub(r"^plan +","",plain,flags=re.I)
        try:
            actions = model_plan(goal,client)
        except Exception:
            return "I couldn't plan that locally. Check Ollama or rephrase."
        if not actions:
            return "I don't have a supported plan for that."
        if len(actions)<=2 and all(a in ("battery","volume") for a in actions):
            words = re.findall(r"\b(?:battery|volume)\b",goal.casefold())
            if actions == words:
                return run([Step(a) for a in actions],client)
        if actions in (["draft","pages"],["draft","pages","readback"]) and re.search(r"\bpages\b",goal,re.I) and re.search(r"\b(?:write|compose|draft|prepare)\b",goal,re.I):
            if "readback" in actions and not re.search(r"\bread\b",goal,re.I):
                return "Please specify whether to read the document aloud."
            return ask([Step(a,goal if a=="draft" else "") for a in actions],
                       "Create a new unsaved Pages draft" + (" and read it aloud?" if "readback" in actions else "?"))
        if actions==["search"] and re.search(r"\bsafari\b",goal,re.I):
            q=re.search(r"(?:search for|look up) (.+?)(?: (?:in|on) safari)?$",goal,re.I)
            if q:
                return ask([Step("search",q[1])],f"Search Google in Safari for {q[1]}?")
        if actions==["finder"]:
            f=re.fullmatch(r"(?:find|locate|show) (?:my )?(.+?) in finder",goal,re.I)
            if f:
                return run([Step("finder",f[1])],client)
        return "I couldn't validate that plan. Nothing ran."
