"""Voice capture. Running this file uses the same router as nexus.py."""
if __name__ == "__main__":
    from nexus import main
    main()
    raise SystemExit

import time
from collections import deque
from math import gcd
import numpy as np
from playback import speak

MODEL = "mlx-community/whisper-small-mlx"

MICROPHONE_NAME = "MacBook Air Microphone"

LANGUAGE = "en"

CHUNK_SECONDS = 0.05
# Allow a brief thinking pause without splitting a spoken request.
END_FRAMES = 21



def select_microphone():

    import sounddevice as sd
    devices = sd.query_devices()

    for index, device in enumerate(devices):

        if (
            device["max_input_channels"] > 0
            and MICROPHONE_NAME.casefold()
            in device["name"].casefold()
        ):

            print("Microphone:", device["name"])
            print("Device ID:", index)

            return index

    raise RuntimeError(
        "MacBook microphone not found."
    )


# =================================
# MICROPHONE CALIBRATION
# =================================

def calibrate(device_id):

    import sounddevice as sd
    device = sd.query_devices(device_id)

    sample_rate = int(
        device["default_samplerate"]
    )

    print("Calibrating microphone...")
    print("Stay quiet for 2 seconds.")

    audio = sd.rec(
        int(sample_rate * 2),
        samplerate=sample_rate,
        channels=1,
        dtype="float32",
        device=device_id
    )

    sd.wait()

    frames = np.array_split(
        audio.flatten(),
        40
    )

    levels = [
        np.sqrt(np.mean(frame ** 2))
        for frame in frames
    ]

    noise = float(np.median(levels))

    print(f"Background noise: {noise:.6f}")
    print(f"Sample rate: {sample_rate}")

    return noise, sample_rate


# =================================
# ADAPTIVE SPEECH DETECTOR
# =================================

class Detector:

    def __init__(self, noise):

        self.noise = noise

        self.recent = deque(maxlen=12)

        self.hits = deque(maxlen=4)

        self.audio = []

        self.quiet = 0

        self.voiced = 0

    def feed(self, frame):

        level = float(
            np.sqrt(np.mean(frame ** 2))
        )

        threshold = max(
            0.0007,
            self.noise * 3
        )

        if not self.audio:

            self.recent.append(frame)

            self.hits.append(
                level > threshold
            )

            if sum(self.hits) < 3:

                if level < threshold:

                    self.noise = (
                        0.98 * self.noise
                        + 0.02 * level
                    )

                return "waiting"

            self.audio = list(self.recent)

            self.voiced = 3

            return "started"

        self.audio.append(frame)

        if level > threshold * 0.6:

            self.voiced += 1

            self.quiet = 0

        else:

            self.quiet += 1

        if self.quiet >= END_FRAMES:

            return "done"

        if len(self.audio) >= 520:

            return "too long"

        return "recording"


# =================================
# AUDIO CAPTURE
# =================================

def listen(device_id, sample_rate, noise):

    import sounddevice as sd
    from scipy.signal import resample_poly
    detector = Detector(noise)

    chunk_size = int(
        sample_rate * CHUNK_SECONDS
    )

    print("\nListening...", flush=True)

    with sd.InputStream(
        samplerate=sample_rate,
        device=device_id,
        channels=1,
        dtype="float32"
    ) as stream:

        while True:

            chunk, overflowed = stream.read(
                chunk_size
            )

            if overflowed:

                print("Audio overflow. Discarding incomplete command.")
                return None, detector.noise

            state = detector.feed(chunk.copy())

            if state == "started":

                print("Speech detected.")

            elif state == "too long":

                print("Recording limit reached.")

                return None, detector.noise

            elif state == "done":

                break

    if detector.voiced < 6:

        return None, detector.noise

    audio = np.concatenate(
        detector.audio
    ).flatten()

    divisor = gcd(sample_rate, 16000)

    audio = resample_poly(
        audio,
        16000 // divisor,
        sample_rate // divisor
    ).astype(np.float32)

    peak = float(np.max(np.abs(audio)))

    if peak > 0.0001:

        gain = min(0.85 / peak, 8.0)

        audio = audio * gain

    print(
        f"Audio duration: {len(audio)/16000:.2f}s"
    )

    return audio, detector.noise


# =================================
# WHISPER RECOGNITION
# =================================

class Unclear(str):
    """Empty for routing, distinguishable from background noise for feedback."""


def transcribe(audio):

    print("Understanding...", flush=True)

    start = time.perf_counter()

    import mlx_whisper
    result = mlx_whisper.transcribe(

        audio,

        path_or_hf_repo=MODEL,

        language=LANGUAGE,

        temperature=0.0,

        condition_on_previous_text=False,

    )
    latency = time.perf_counter() - start

    print(f"STT latency: {latency:.2f}s")

    text = result.get("text", "").strip()

    segments = result.get("segments", [])

    if not text or not segments:
        print("[Mic] No words decoded. Ignoring audio.")
        return ""
    if any(s.get("no_speech_prob", 0) > 0.75 for s in segments):
        print("[Mic] Likely non-speech. No action.")
        return ""
    if segments:

        confidence = float(np.mean([
            segment.get("avg_logprob", -1.0)
            for segment in segments
        ]))

        print(
            f"Average log probability: "
            f"{confidence:.3f}"
        )

        if confidence < -1.0:

            print("[Mic] Low confidence. No action.")
            return Unclear()

    return text
