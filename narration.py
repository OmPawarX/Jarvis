"""One ordered progress stream per request. Mac work can run during playback."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar

_channel = ContextVar("narration", default=None)


@contextmanager
def during(report):
    if not report:
        yield
        return
    # Threads start only on the first announcement. Finish before the mic reopens.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="nexus-voice") as audio:
        token = _channel.set((audio,report))
        try:
            yield
        finally:
            _channel.reset(token)


def announce(text):
    channel = _channel.get()
    if not channel:
        print("[Progress]",text,flush=True)
        return
    audio,report = channel
    def play():
        try:
            report(text)
        except Exception as exc:
            print("[Voice]",type(exc).__name__)
    audio.submit(play)
