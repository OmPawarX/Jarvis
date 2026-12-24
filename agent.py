"""One session for both voice and keyboard. Only explicit actions reach macOS."""
import re
import time
from collections import deque
from voice_style import pick, bad_model_reply
import narration
import app_state
from functools import lru_cache

import calculator
from desktop import close_application
from pages_control import create_pages_document

WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
history = deque(maxlen=10)
chat_log = deque(maxlen=6)
target = None
mode = "auto"


def normalize(text):
    text = text.strip().casefold()
    text = text.translate(
        str.maketrans(
            "०१२३४५६७८९",
            "0123456789"
        )
    )
    text = " ".join(
        text.strip(" .?!।")
        .replace(",", " ")
        .split()
    )
    text = re.sub(
        r"^(?:(?:hey|okay|ok|nexus|jarvis|please) )+",
        "",
        text
    )
    return re.sub(r"^(?:can you|could you|would you) (?:please )?", "", text)


names = {"Percent": "percent of", "Multiply": "times", "Divide": "divided by", "Add": "plus", "Subtract": "minus"}
ops = {word: key for key, words in {
    "Multiply": ("times","multiply","multiplied by","into","in to","x","×","*","by","इंटू","गुणा"),
    "Divide": ("divide","divided by","/","÷"),
    "Add": ("plus","add","+"), "Subtract": ("minus","subtract","-")
}.items() for word in words}


def solve(a, operation, b):
    global target
    target = None
    result = calculator.calculate(a, operation, b)
    if isinstance(result, str):
        return result
    target, answer, value = result
    history.append((f"{a} {names[operation]} {b}", answer, value))
    return f"That's {value}."


def clean_response(text):
    text = re.sub(r"(?i)^(?:sir|om),\s*", "", str(text or "").strip())
    return re.sub(r"(?i),\s*(?:sir|om)(?=[.!?]|$)", "", text)


@lru_cache(maxsize=1)
def local_client():
    from ollama import Client
    return Client(host="http://127.0.0.1:11434", timeout=30)


def chat_reply(command, *, retry=False):
    """Use structured local output for novel requests. Never execute model text."""
    import json
    import workflows as w
    choices = ["reply"] if mode == "chat" or retry else ["reply","offer_leave","offer_read","clarify_close","clarify","create_folder","finder","search","draft","unsupported"]
    schema = {"type":"object", "properties":{
        "intent":{"type":"string","enum":choices},
        "reply":{"type":"string","maxLength":420}},
        "required":["intent","reply"],"additionalProperties":False}
    prompt = """You are Jarvis, the conversational voice of NEXUS on a Mac. Return JSON only.
Use intent reply for conversation and information, including how-to questions.
Answer naturally in the user's language, one or two short spoken sentences unless
asked for detail. Vary phrasing, skip greetings and honorifics. No markdown.
Never claim you did anything on the laptop. No invented results.
Select exactly one permitted intent for the current turn. Chat history is context only.
For create_folder, finder, search or draft, reply is ONLY the exact contiguous words
from the current request naming the folder, local file, search subject or document topic.
Python asks before executing any such proposal. For garbled or missing details use
clarify with a single short question. Never infer a filename or a recipient.
offer_leave suggests a leave request for a person missing work or school tomorrow.
offer_read suggests reading the recent draft. clarify_close asks for the app name.
For other actions including sending or deleting use unsupported. Never simulate tools.
When only reply is allowed, answer conversationally and explain that chat cannot act.
/no_think"""
    if retry:
        prompt = ("Answer the current question directly in the speaker's language. "
                  "Return JSON with intent reply and a concise reply. Do not claim to perform tasks. /no_think")
    messages = [{"role":"system","content":prompt + " Allowed: " + ", ".join(choices)}]
    for question, answer in (() if retry else chat_log):
        if bad_model_reply(answer):
            continue
        messages.extend([{"role":"user","content":question},
                         {"role":"assistant","content":json.dumps({"intent":"reply","reply":answer})}])
    messages.append({"role":"user","content":command})
    try:
        start = time.perf_counter()
        response = local_client().chat(model="qwen3:4b", messages=messages, format=schema,
            think=False, keep_alive="15m", options={"num_ctx":4096,"num_predict":384,"temperature":0.2})
        reason = getattr(response,"done_reason",None)
        print(f"[Language] {time.perf_counter()-start:.2f}s, stop={reason}")
        if reason == "length":
            raise ValueError("generation truncated")
        obj = json.loads(response.message.content)
        if (type(obj) is not dict or set(obj) != {"intent","reply"} or obj["intent"] not in choices
            or not isinstance(obj["reply"],str)):
            raise ValueError("unexpected output")
        intent, text = obj["intent"], obj["reply"].strip()
        print("[Intent]",intent)
        repeated = len(text)>35 and any(text==a and command!=q for q,a in chat_log)
        if intent in ("reply","clarify") and (bad_model_reply(text) or repeated):
            print("[Language] Discarded an irrelevant or repeated answer.")
            if not retry:
                return chat_reply(command,retry=True)
            return pick("I missed the point there. What would you like me to do?",
                        "I didn't get a useful answer. Could you put that another way?")
        if not retry and mode != "chat" and intent in ("clarify","reply","unsupported","create_folder") and re.search(r"\b(?:folder|directory)\b",command,re.I) and re.search(r"\b(?:make|create|set up|new|need|want)\b",command,re.I) and not re.search(r"\b(?:how|why|explain|not|never|don.t|delete|move|desktop|downloads|documents)\b",command,re.I):
            if intent != "create_folder" or not text:
                from actions import offer_item
                from creation import NewItem
                return offer_item(NewItem("folder"))
        if intent in ("create_folder","search","finder","draft"):
            from actions import propose
            return propose(intent,text,command)
        if intent == "unsupported":
            return "I can't do that on your Mac yet."
        if intent == "clarify":
            if 2 < len(text) <= 135 and text.endswith("?") and "<" not in text:
                return text
            return "Could you say that another way?"
        if intent == "offer_leave":
            return w.offer_leave()
        if intent == "offer_read":
            return w.offer_read()
        if intent == "clarify_close":
            if not re.search(r"\b(?:quit|close|exit)\b",command,re.I):
                return "What would you like me to do with that app?"
            return "Which app? Say close followed by its name."
        if not text or len(text)>420 or "<think>" in text or "</think>" in text:
            raise ValueError("invalid reply")
        if re.search(r"(?i)^(?:done[.!]|(?:i |i've |i have |i just )(?:opened|sent|created|deleted|moved|shared|closed|saved|forwarded)\b)",text):
            return "I haven't taken any action. What would you like me to do?"
        chat_log.append((command[:500],text))
        return text
    except Exception as exc:
        print("Language error:",type(exc).__name__)
        return "I couldn't get a complete response from the local model."


def arithmetic(key):
    """Parse operands once. Return None when no arithmetic matches."""
    from planner import spoken_numbers
    key = spoken_numbers(key.replace("’","'"))
    s = re.sub(r"\b[a-z]+\b", lambda m: str(WORDS.index(m[0])) if m[0] in WORDS else m[0], key)
    s = re.sub(r"^(?:now |then |please |calculate |compute |work out |how much is |what is |what's )+", "", s)
    s = re.sub(r"(?: please| for me| equals what)+$", "", s)
    s = re.sub(r" (?:calculate |कैलकुलेट )?(?:karo|kro|kar do|करो|कर दो)$", "", s)
    s = re.sub(r"^(?:open (?:the )?calculator (?:and )?)?(?:clear it (?:and )?)?calculate ", "", s)
    s = re.sub(r" and (?:tell|give|read) me the (?:displayed )?result$", "", s)
    s = re.sub(r"^(\d+)\s*(%|percent|per cent)$", r"\1% of 1", s)
    pct = re.fullmatch(r"(\d{1,4})\s*(?:%|percent|per cent)\s*of\s*(\d{1,4})", s)
    if pct:
        return solve(pct[1], "Percent", pct[2])
    follow = re.fullmatch(r"(multiply|divide) (?:that|it|the result|that result) by (\d{1,4})", s)
    add = re.fullmatch(r"(add|subtract) (\d{1,4}) (?:to|from) (?:that|it|the result)", s)
    if follow or add:
        if not history:
            return "Which number should I start with?"
        last = history[-1][1]
        if last != int(last) or not 0 <= last <= 9999:
            return "I need a whole number between zero and 9999 for that follow-up."
        op, b = (follow or add).groups()
        return solve(int(last), ops[op], b)
    pair = re.fullmatch(r"(add|subtract) (\d{1,4}) (and|to|from) (\d{1,4})", s)
    if pair:
        op, a, link, b = pair.groups()
        if op == "subtract" and link == "from":
            return solve(b, "Subtract", a)
        if op == "add" and link in ("and", "to"):
            return solve(a, "Add", b)
    match = re.fullmatch(r"(multiply|divide) (\d{1,4}) (?:by|and) (\d{1,4})", s)
    if match:
        op, a, b = match.groups()
        return solve(a, ops[op], b)
    match = re.fullmatch(r"(\d{1,4})\s*([^\d]+?)\s*(\d{1,4})", s)
    if match:
        a, op, b = match.groups()
        if op in ops:
            return solve(a, ops[op], b)
    return None


def launch(name):
    global target
    import ui_control as ui
    from desktop import open_application
    target = None
    name = app_state.canonical(name)
    if not name or name in ("it","that","this"):
        return "Which app should I bring up?"
    narration.announce("Opening " + app_state.NAMES.get(name,name) + ".")
    try:
        info = open_application(name)
    except ValueError as error:
        return str(error)
    expected = info.get("pid") if isinstance(info,dict) else None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app = ui.get_active_application()
        if (expected and app["pid"]==expected) or (not expected and app_state.canonical(app["name"])==name):
            target = app.copy()
            app_state.remember(app["name"])
            if expected:
                return f"{app['name']} is in front."
            return f"Opened {app['name']}."
        time.sleep(0.15)
    return f"I requested {name} but couldn't verify focus."


def route(command, report=None):
    global target, mode
    command = re.sub(r"^(?:hey[ ,]+)?jarvis[ ,]+", "", command.strip(),flags=re.I)
    key = normalize(command)
    import workflows
    if mode != "chat":
        import whatsapp
        response = whatsapp.handle(command,key)
        if response is not None:
            target = None
            return response
    if workflows.pending and workflows.pending[1][0].tool == "clarify_pages":
        expires = workflows.pending[0]
        workflows.reset()
        if key in ("yes","yeah","yes please","please do","open it","confirm","go ahead"):
            if time.monotonic()>expires:
                return "Please ask me to open Pages again."
            return launch("pages")
        if key in ("no","no thanks","stop","cancel","never mind","don't"):
            return "Okay, I'll leave Pages alone."
    if workflows.pending and workflows.pending[1][0].tool in ("item_name","create_folder","create_file"):
        import actions
        if key in ("chat mode","command mode","auto mode","clear session memory","start conversation","automatic mode","exit chat"):
            workflows.reset()
        else:
            response = actions.answer_item(command,key)
            if response is not None:
                return response
    if workflows.pending and key in ("no","no thanks","stop","cancel it","nevermind"):
        key = "cancel"
    if workflows.pending and workflows.pending[1][0].tool == "move" and key in ("yes","yeah","sure","go ahead","yes please","confirm search"):
        return "Please say confirm to move the file, or cancel."
    if workflows.pending and key in ("yes","yeah","yes please","sure","yes do it","do it","no","no thanks"):
        if workflows.pending[1][0].tool in ("draft","recall","create_folder","create_file"):
            key = "cancel" if key in ("no","no thanks") else "confirm"
    if key not in ("confirm","confirm search","yes confirm","go ahead","cancel","never mind"):
        workflows.reset()
    if key in ("forget this session", "clear session memory", "forget our conversation"):
        workflows.forget_draft()
        app_state.remember(None)
        import mac_tools
        mac_tools._listing = None
        history.clear()
        chat_log.clear()
        target = None
        return "Session memory cleared."
    for selected, phrases in {
        "auto": ("auto mode", "automatic mode"),
        "chat": ("chat mode", "start conversation", "let's chat", "lets chat"),
        "command": ("command mode", "back to commands", "exit chat")
    }.items():
        if key in phrases:
            mode, target = selected, None
            return selected.capitalize() + " mode is on."
    if key in ("hey nexus", "nexus"):
        return "I'm listening."
    if mode == "chat":
        return clean_response(chat_reply(command))
    app_query = app_state.intent(key, target["name"] if target else None)
    if app_query:
        kind, name = app_query
        if kind=="activate":
            return launch(name) if name else "Which app should I bring up?"
        try:
            return app_state.answer(kind,name)
        except Exception as error:
            print("[Running apps]",type(error).__name__)
            return "I couldn't read the running apps from macOS."
    if re.fullmatch(r"not (?:open|launch) (?:the )?pages(?: app)?",key):
        workflows.pending=(time.monotonic()+60,(workflows.Step("clarify_pages"),))
        return "Did you want me to open Pages?"
    if re.fullmatch(r"(?:don['’]t|do not|never) (?:open|launch) (?:the )?pages(?: app)?",key):
        return "I'll leave Pages alone."
    key = re.sub(r"^(close|quit|exit|minimi[sz]e|restore) (.+?)(?: for me| please)+$", r"\1 \2", key)
    if re.fullmatch(r"read (?:me )?(?:it|that|the draft|the letter|the application|my draft)(?: back| out loud| aloud)?(?: for me| to me)?(?: please)?",key):
        return workflows.last_draft()
    if key in ("get back to me","back to me","read back") and workflows.recent_body():
        return workflows.offer_read()
    if re.search(r"[.!?] (?:please )?(?:close|quit) (?:it|that|that app)$",key):
        return "Which app? Say close followed by its name."
    import actions
    quick = actions.request(command)
    if quick is not None:
        target = None
        return quick
    pages_open = bool(target and normalize(target["name"])=="pages")
    flow = workflows.handle(command,key,local_client,pages_open=pages_open)
    if flow is not None:
        target = None
        return flow
    from mac_tools import handle
    local = handle(command, key)
    if local is not None:
        target = None
        return local
    from planner import plan, RETRY
    task = plan(key, local_client)
    if task is not None:
        target = None
        if not task.expression:
            return RETRY
        print(f"[{task.source}] Calculator: {task.expression} | verify | report" +
              (" | close" if task.close else ""))
        answer = arithmetic(task.expression)
        if answer is None:
            return RETRY
        if not task.close or not target:
            return answer
        expected, target = target, None
        if expected["bundle_id"] != calculator.CALCULATOR:
            return "I couldn't verify Calculator. I stopped."
        if report is not None and report(answer) is not True:
            return "Playback failed. I left Calculator open."
        prefix = "" if report is not None else answer + " "
        import ui_control as ui
        if ui.get_active_application() != expected:
            return prefix + "Focus changed. I left Calculator open."
        return prefix + close_application(expected["name"], expected["pid"])
    if key in ("what was my previous calculation", "what was my last calculation",
               "what was the last calculation", "what was my last result", "what was my previous result"):
        if not history:
            return "I haven't verified a calculation this session."
        expression, _, value = history[-1]
        return f"{expression} equals {value}."
    if key in ("close it", "quit it", "close that", "close that app"):
        if not target:
            return "Which app should I close?"
        import ui_control as ui
        expected, target = target, None
        active = ui.get_active_application()
        if any(active[k] != expected[k] for k in ("bundle_id", "pid")):
            return "The active app changed. Which app should I close?"
        return close_application(active["name"], expected["pid"])

    # Capture the original text, preserving names, case and punctuation.
    pages = re.fullmatch(
        r"(?:(?:hey|okay|ok|nexus|please|can you|could you|would you)[, ]+)*"
        r"(?:(?:open (?:the )?pages(?: app)?[, ]+(?:and )?)?(?:write|type|dictate) (?:in |into )?pages"
        r"|open (?:the )?pages(?: app)?[, ]+(?:and )?(?:write|type)"
        r"|(?:create|make) (?:a )?(?:new )?pages document (?:with|saying))"
        r"[: ,]+(.+)", command.strip(), re.I | re.S)
    if pages:
        target = None
        workflows.forget_draft()
        result = create_pages_document(pages[1])
        return "Your document is ready." if result.get("verified") else "Please check your document."
    if key in ("what app is active", "which app is active", "what's on my screen"):
        import ui_control as ui
        app = ui.get_active_application()
        if app["bundle_id"] == calculator.CALCULATOR:
            return f"It's showing {calculator.read_display(ui.inspect_active_application())}."
        return f"The active application is {app['name']}."
    if key in ("how are you", "how are you doing", "how are you nexus"):
        return "Running smoothly. How about you?"
    if key in ("good morning", "good morning nexus"):
        return "Good morning. What are we working on today?"
    if len(re.findall(r"\b(?:open|launch|close|quit|hide|minimi[sz]e|restore)\b", key)) > 1:
        return "Please give me one action at a time."
    if re.search(r"\b(?:and|then|or)\s+(?:open|launch|close|quit|delete|send)\b", key):
        return "Please give me one action at a time."
    window = re.fullmatch(r"(minimi[sz]e|restore|unminimi[sz]e) (?:the )?(.+?)(?: please)?", key)
    hindi = re.fullmatch(r"(.+?) (minimi[sz]e|restore) (?:kro|karo|kar do)", key)
    if window or hindi:
        verb, name = window.groups() if window else hindi.groups()[::-1]
        minimize = verb.startswith("min")
        previous, target = target, None
        import ui_control as ui
        if name in ("it", "that", "that app", "this", "this window", "window"):
            if not previous or not minimize:
                return "Please name the app."
            return ui.change_window(previous["name"], True, previous)
        return ui.change_window(name, minimize)
    close = (re.fullmatch(r"(?:close|quit|exit) (?:the )?(.+)", key)
             or re.fullmatch(r"(.+?) (?:band|close) (?:karo|kro|kar do)", key))
    if close and not key.startswith(("how ", "why ", "what ")):
        target = None
        return close_application(close[1])
    result = arithmetic(key)
    if result is not None:
        return result
    app = re.fullmatch(r"(?:open|launch) (.+)", key)
    if app and not re.search(r"\band\b", key):
        name = re.sub(r"^the | (?:please|for me)$", "", app[1])
        if re.search(r"\b(?:calculate|clear|write|type|send|delete|then)\b", name):
            return "Please give me one action at a time."
        return launch({"cal": "calculator", "calc": "calculator", "settings": "system settings"}.get(name, name))

    if key in ("clear calculator", "clear the calculator", "reset calculator",
               "calculator clear karo", "calculator clear kro"):
        calculator.clear_calculator()
        target = None
        return "Done."
    if ("calculator" in key and re.search(r"display|showing|output|kya hai|dikha|what's on", key)
            and not re.search(r"\d|calculate|multiply|divide|clear", key)
            and not key.startswith(("how ", "why ", "explain "))):
        snapshot = calculator.focus_calculator()
        value = calculator.read_display(snapshot)
        target = snapshot["application"].copy()
        return f"It's showing {value}."

    if key in ("hello", "hello nexus", "are you there", "nexus"):
        return pick("I'm right here. What's up?", "I'm here. What do you need?", "Yeah, I'm listening.")
    if key in ("thank you", "thanks", "thank you nexus"):
        return pick("Anytime.", "Of course.", "You're welcome.")

    target = None
    if mode == "command" or re.match(r"^(open|launch|calculate|multiply|divide|add|subtract|clear|close|quit) ", key):
        return "I couldn't match that command. Try one app name or a two-number calculation."
    if re.match(r"^\d+\s*[+*/%×÷-]", key):
        return "Try two whole numbers with up to four digits each."
    return clean_response(chat_reply(command))


def process_command(command, report=None):
    global target
    try:
        with narration.during(report):
            return route(command, report)
    except Exception as error:
        target = None
        print("Command error:", type(error).__name__, error)
        return "I couldn't verify that step. I stopped."


run_agent = process_command

if __name__ == "__main__":
    print("NEXUS:", process_command(input("You: ")))
