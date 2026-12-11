import os
import queue
import wave
import numpy as np
import sounddevice as sd

from config import SAMPLE_RATE, CHANNELS


class AudioRecorder:
    def __init__(self):
        self._queue = queue.Queue()
        self._frames = []
        self._stream = None
        self._amplitude = 0.0
        self._samplerate = SAMPLE_RATE
        self.is_recording = False

    def _get_native_samplerate(self) -> int:
        try:
            device_info = sd.query_devices(kind="input")
            return int(device_info["default_samplerate"])
        except Exception:
            return SAMPLE_RATE

    def _callback(self, indata, frame_count, time_info, status):
        if status:
            print(f"Audio status: {status}")
        # Lock-free: never block the real-time audio thread
        self._queue.put(indata.copy())
        if len(indata) > 0:
            self._amplitude = float(np.max(np.abs(indata)))

    def start(self):
        self.stop_playback()
        self._frames = []
        self._amplitude = 0.0

        # Clear any leftover chunks in the queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

        self._samplerate = self._get_native_samplerate()

        self._stream = sd.InputStream(
            samplerate=self._samplerate,
            channels=CHANNELS,
            dtype="float32",
            blocksize=2048,
            latency="high",
            callback=self._callback,
        )
        self._stream.start()
        self.is_recording = True

    def stop(self):
        self.is_recording = False
        self._amplitude = 0.0
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

        # Drain all recorded chunks safely after the stream stops
        while not self._queue.empty():
            try:
                self._frames.append(self._queue.get_nowait())
            except queue.Empty:
                break

    def get_amplitude(self) -> float:
        return self._amplitude

    def save_wav(self, filepath: str) -> str:
        if not self._frames:
            raise RuntimeError("No audio was recorded.")

        os.makedirs(os.path.dirname(filepath), exist_ok=True)

        audio = np.concatenate(self._frames, axis=0)

        # Remove DC offset
        audio = audio - np.mean(audio, axis=0)

        # Gentle normalization
        peak = float(np.max(np.abs(audio)))
        if peak > 0.01:
            audio = audio * (0.9 / peak)

        audio = np.clip(audio, -1.0, 1.0)
        pcm_audio = (audio * 32767).astype(np.int16)

        with wave.open(filepath, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(self._samplerate)
            wf.writeframes(pcm_audio.tobytes())

        return filepath

    def play_wav(self, filepath: str):
        if not os.path.exists(filepath):
            raise FileNotFoundError("Audio file not found.")

        with wave.open(filepath, "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32767.0
            if channels > 1:
                audio = audio.reshape(-1, channels)

        sd.stop()
        sd.play(audio, rate)

    def stop_playback(self):
        sd.stop()