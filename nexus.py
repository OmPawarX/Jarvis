"""NEXUS command-line entry point."""
import argparse
import re
from agent import normalize, process_command


def text_session():
    print("NEXUS | Auto mode | Type exit to quit")
    while True:
        try:
            line = input("You: ").strip()
        except EOFError:
            break
        if line.casefold() == "exit":
            break
        if line:
            print("NEXUS:", process_command(line))


def voice_session(practice, wake=False):
    import speech as voice
    from conversation import Dialogue
    import workflows
    import time
    dialogue = Dialogue()
    from voice_style import pick, unclear
    last_prompt = -100.0
    misses = 0
    reminded = False
    device = voice.select_microphone()
    noise, rate = voice.calibrate(device)
    if practice:
        print("Practice only. No actions or spoken responses.")
    elif wake:
        voice.speak("Ready. Say Jarvis or Nexus before each command.")
    else:
        voice.speak(pick("I'm ready. What's up?", "Hey, what are we working on?", "I'm listening."))
    while True:
        audio, noise = voice.listen(device, rate, noise)
        command = voice.transcribe(audio) if audio is not None else ""
        if not command:
            active = dialogue.waiting or workflows.pending
            if active and not practice and time.monotonic() <= active[0]:
                misses += 1
                if misses >= 2 and not reminded:
                    reminded = True
                    hint = "Please repeat your phrase." if dialogue.waiting and dialogue.waiting[1]=="teach" else "Please say confirm or cancel."
                    if workflows.pending and workflows.pending[1][0].tool == "item_name":
                        hint = f"Please repeat the {workflows.pending[1][0].value.kind} name."
                    if workflows.pending and workflows.pending[1][0].tool.startswith("wa_"):
                        hint = {"wa_who":"Please repeat the WhatsApp chat name.", "wa_where":"Please repeat the location.",
                                "wa_attach":"Say attach files or cancel.", "wa_send":"Please repeat the full send confirmation, or cancel."}[workflows.pending[1][0].tool]
                    voice.speak("I didn't catch that. " + hint)
            elif not practice and not wake and type(command).__name__ == "Unclear" and time.monotonic()-last_prompt >= 12:
                voice.speak(unclear())
                last_prompt = time.monotonic()
            continue
        print("Recognized:", repr(command))
        if normalize(command) in ("stop listening", "stop listening please", "stop nexus",
                                  "exit", "goodbye", "go offline"):
            if not practice:
                voice.speak("Going offline.")
            break
        if wake and not re.match(r"^(?:hey[ ,]+)?(?:jarvis|nexus)\b", command, re.I):
            print("Skipped. Say Jarvis or Nexus first.")
            continue
        if not practice:
            if not dialogue.waiting and not workflows.pending and normalize(command) in {"you","um","uh","hmm","open","close","move","send","delete","read it for"}:
                if time.monotonic()-last_prompt >= 12:
                    voice.speak(unclear())
                    last_prompt = time.monotonic()
                continue
            misses, reminded = 0, False
            announced = []
            def progress(line):
                ok = voice.speak(line)
                if ok:
                    announced.append(line.casefold())
                return ok
            # Preserve the playback callback required by the Calculator close workflow.
            opening = re.match(r"^(?:open|start|launch|pull up|bring up|go to|open up) ",normalize(command))
            report = progress if opening else voice.speak
            reply = dialogue.respond(command, lambda value: process_command(value, report=report))
            if not (isinstance(reply,str) and reply.startswith("Opened ") and
                    ("opening "+reply[7:].casefold()) in announced):
                voice.speak(reply)


def verify_install():
    from pathlib import Path
    import workflows
    expected = Path(__file__).resolve().with_name("workflows.py")
    actual = getattr(workflows, "__file__", None)
    if not actual or Path(actual).resolve() != expected or not all(
        callable(getattr(workflows, name, None)) for name in ("handle", "reset", "compose")
    ):
        raise SystemExit(f"NEXUS stopped before listening. Loaded {actual}, expected the complete {expected}.")
    print("NEXUS 2.9.0 | Workflow check passed:", actual, flush=True)


def main():
    verify_install()
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--text", action="store_true")
    group.add_argument("--practice", action="store_true")
    group.add_argument("--test-audio", action="store_true")
    parser.add_argument("--wake", action="store_true", help="Require Nexus before voice commands")
    parser.add_argument("--review",action="store_true",help="Keep the previous file and folder review prompts")
    args = parser.parse_args()
    import actions
    actions.review_local = args.review
    try:
        if args.test_audio:
            from playback import speak
            speak("First word. That's eighteen. Last word.")
        elif args.text:
            text_session()
        else:
            voice_session(args.practice, args.wake)
    except KeyboardInterrupt:
        print("NEXUS stopped.")


if __name__ == "__main__":
    main()
