import sounddevice as sd
import numpy as np


def test_microphone():

    from speech import select_microphone
    index = select_microphone()
    device = sd.query_devices(index)
    sample_rate = int(device["default_samplerate"])

    print("Microphone:", device["name"])
    print("Sample rate:", sample_rate)
    print("Speak into your microphone...\n")

    chunk_size = int(sample_rate * 0.2)

    with sd.InputStream(
        device=index,
        samplerate=sample_rate,
        channels=1,
        dtype="float32"
    ) as stream:

        for _ in range(50):

            audio, overflowed = stream.read(chunk_size)

            volume = np.sqrt(np.mean(audio ** 2))

            print(
                "Volume:",
                round(float(volume), 4),
                "|" + "#" * min(50, int(volume * 200)),
                flush=True
            )


if __name__ == "__main__":
    test_microphone()
