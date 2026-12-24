

def speak(text):
    import subprocess
    import tempfile
    import wave
    from pathlib import Path
    if not text:
        return
    print("NEXUS:", text, flush=True)
    try:
        with tempfile.TemporaryDirectory() as folder:
            aiff = Path(folder) / "voice.aiff"
            wav = Path(folder) / "voice.wav"
            final = Path(folder) / "buffered.wav"
            subprocess.run(
                [
                    "/usr/bin/say",
                    "-r", "165",
                    "-o", str(aiff)
                ],
                input=text,
                text=True,
                check=True,
                timeout=30
            )
            subprocess.run(
                [
                    "/usr/bin/afconvert",
                    "-f", "WAVE",
                    "-d", "LEI16",
                    str(aiff),
                    str(wav)
                ],
                check=True,
                timeout=15
            )
            with wave.open(str(wav), "rb") as audio:
                params = audio.getparams()
                frames = audio.readframes(audio.getnframes())
                rate = audio.getframerate()
                channels = audio.getnchannels()
                width = audio.getsampwidth()
            start_silence = bytes(
                int(rate * 0.5) * channels * width
            )
            end_silence = bytes(
                int(rate * 0.7) * channels * width
            )
            with wave.open(str(final), "wb") as output:
                output.setparams(params)
                output.writeframes(
                    start_silence + frames + end_silence
                )
            subprocess.run(
                ["/usr/bin/afplay", str(final)],
                check=True,
                timeout=90
            )
        print("Playback completed.")
        return True
    except Exception as error:
        print("Audio playback error:", error)
        return False
