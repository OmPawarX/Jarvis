"""Local variation for short acknowledgements, without changing tool results."""
from random import choice

_last = {}


def pick(*lines):
    previous = _last.get(lines)
    line = choice([s for s in lines if s != previous] or list(lines))
    _last[lines] = line
    return line


def unclear():
    return pick("I missed that. Could you say it again?", "Could you repeat that last part?",
                "I didn't quite catch that. What did you mean?")


def bad_model_reply(text):
    """Reject irrelevant model capability claims in replies and generated documents."""
    import re
    plain = " ".join(text.lower().replace("’","'").split())
    return bool(re.search(
        r"(?:ask me|provide|give me|submit|send me|try).{0,50}(?:math(?:ematical)? (?:problems?|questions?)|calculations?).{0,20}in english"
        r"|(?:i (?:can['’]?t|cannot|can not|am unable to|am only able to|can only)|i'm (?:unable to|limited to))"
        r".{0,45}(?:calculat|solve math|math problems?|create (?:a |new )?documents?|open pages|access (?:your |the )?finder)"
        r"|(?:only|limited to) (?:answering |solving )?(?:math|arithmetic) (?:problems?|questions?)", plain))
