"""Bounded plans. Model output never supplies app names, code, or permission to quit."""
import json
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    expression: str
    close: bool
    source: str


CLOSE = re.compile(r" (?:and )?(?:then )?(?:please )?(?:close|quit) (?:it|(?:the )?calculator(?: app)?)(?: please)?$")
REPORT = re.compile(r" (?:and )?(?:then )?(?:tell me|give me|read(?: me)?|say|speak|announce) (?:the |its )?(?:displayed )?(?:result|answer|output|value|it)(?: out loud| aloud)?$")
OPEN = re.compile(r"^(?:(?:open|launch|start|use) (?:the )?calculator(?: app)?|in calculator) (?:and )?(?:then )?(?:clear it (?:and )?(?:then )?)?")
HINTS = {"product": "Multiply", "sum": "Add", "quotient": "Divide",
         "difference": "Subtract", "percentage": "Percent"}
RETRY = "Please give me one calculation, followed by what to do with Calculator."


def flexible_plan(text, client):
    """Constrain uncommon wording to one operation and two literal integer operands."""
    match = re.fullmatch(
        r"(?:calculate|find|work out|what is|what's|compute) (?:the )?"
        r"(product|sum|quotient|difference|percentage) (?:of|between) "
        r"([0-9]{1,4}) (?:and|by|of) ([0-9]{1,4})", text)
    if not match:
        return None
    hint, a, b = match.groups()
    if hint == "percentage":
        return None  # "percentage of A and B" does not specify a direction.
    schema = {"type":"object","additionalProperties":False,
              "properties":{"operation":{"type":"string","enum":list(HINTS.values())},
                            "left":{"type":"integer"},"right":{"type":"integer"}},
              "required":["operation","left","right"]}
    try:
        response = client().chat(model="qwen3:4b", think=False, format=schema,
            messages=[{"role":"system","content":"Plan one arithmetic operation. Copy both integers in order. Do not evaluate."},
                      {"role":"user","content":text}],
            options={"temperature":0,"num_predict":70}, keep_alive="15m")
        data = json.loads(response.message.content)
        if (type(data) is dict and type(data.get("left")) is int and type(data.get("right")) is int
            and data == {"operation":HINTS[hint],"left":int(a),"right":int(b)}):
            return f"{a} {data['operation'].lower()} {b}"
    except Exception as exc:
        print("Local planner unavailable:", type(exc).__name__)
    return None


def spoken_numbers(text):
    units = "one two three four five six seven eight nine".split()
    tens = "twenty thirty forty fifty sixty seventy eighty ninety".split()
    def number(match):
        a, b = match.groups()
        if b == "hundred":
            return str((units.index(a)+1)*100)
        return str((tens.index(a)+2)*10 + (units.index(b)+1 if b else 0))
    digits = "|".join(units)
    text = re.sub(rf"\b({digits}) (hundred)\b",number,text)
    return re.sub(rf"\b({'|'.join(tens)})(?:[ -]({digits}))?\b",number,text)


def plan(key, client):
    # Whisper may put sentence boundaries between steps.
    text = re.sub(r"[.!?]+\s+", " ", key.replace("’", "'"))
    if not re.match(r"^(?:(?:open|use|launch|start) (?:the )?calculator\b|in calculator |calculate |compute |find the (?:sum|product|difference|quotient) |work out |what is |what's |multiply |divide |subtract |add |[0-9])", text):
        return None
    close = bool(CLOSE.search(text))
    body = CLOSE.sub("", text)
    report = bool(REPORT.search(body))
    body = REPORT.sub("", body)
    opened = bool(OPEN.match(body))
    body = OPEN.sub("", body)
    unusual = bool(re.match(r"^(?:calculate|compute|find|work out|what is|what's) (?:the )?(?:product|sum|quotient|difference|percentage) ", body))
    if not (close or report or unusual or opened):
        return None
    body = spoken_numbers(body)
    if unusual:
        expr = flexible_plan(body, client)
        return Plan(expr or "", close, "Qwen")
    if not (close or report) and not re.match(r"^(?:calculate|compute|multiply|divide|subtract|add|work out) ",body):
        return None
    body = re.sub(r"^(?:compute|work out|calculate) ", "", body)
    return Plan(body, close, "direct")
