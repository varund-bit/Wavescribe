from faster_whisper import WhisperModel

from config import WHISPER_MODEL_SIZE, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE


class Transcriber:
    def __init__(self):
        self._model = None

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    def load_model(self):
        self._model = WhisperModel(
            WHISPER_MODEL_SIZE,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )

    def transcribe(self, audio_path: str, language: str = "en") -> str:
        if self._model is None:
            raise RuntimeError("Whisper model is not loaded yet.")

        segments, _ = self._model.transcribe(
            audio_path,
            beam_size=5,
            language=language,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()