import json
import os
from datetime import datetime
from typing import List, Dict, Optional

from config import OUTPUT_DIR, RECORDINGS_DIR, HISTORY_FILE


class HistoryStorage:
    def __init__(self):
        os.makedirs(RECORDINGS_DIR, exist_ok=True)
        self._entries: List[Dict] = self._load()

    def _load(self) -> List[Dict]:
        if not os.path.exists(HISTORY_FILE):
            return []
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def _save(self):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(self._entries, f, indent=2, ensure_ascii=False)

    def new_recording_path(self) -> str:
        os.makedirs(RECORDINGS_DIR, exist_ok=True)
        filename = f"recording_{datetime.now().strftime('%Y%m%d_%H%M%S')}.wav"
        return os.path.join(RECORDINGS_DIR, filename)

    def add_entry(self, audio_path: str, transcript: str, duration_sec: int) -> Dict:
        now = datetime.now()
        mins, secs = divmod(duration_sec, 60)
        entry = {
            "id": now.strftime("%Y%m%d_%H%M%S_%f"),
            "title": now.strftime("%b %d, %I:%M %p"),
            "duration": f"{mins:02}:{secs:02}",
            "audio_path": audio_path,
            "transcript": transcript,
            "notes": "",
            "quiz": [],
        }
        self._entries.insert(0, entry)
        self._save()
        return entry

    def update_notes(self, entry_id: str, notes: str):
        for entry in self._entries:
            if entry["id"] == entry_id:
                entry["notes"] = notes
                self._save()
                return

    def update_quiz(self, entry_id: str, quiz: List[Dict]):
        for entry in self._entries:
            if entry["id"] == entry_id:
                entry["quiz"] = quiz
                self._save()
                return

    def get_all(self) -> List[Dict]:
        return list(self._entries)

    def get_by_id(self, entry_id: str) -> Optional[Dict]:
        for entry in self._entries:
            if entry["id"] == entry_id:
                return entry
        return None

    def delete_entry(self, entry_id: str):
        entry = self.get_by_id(entry_id)
        if not entry:
            return
        audio_path = entry.get("audio_path", "")
        if audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except OSError:
                pass
        self._entries = [e for e in self._entries if e["id"] != entry_id]
        self._save()