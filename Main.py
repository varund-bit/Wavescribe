import json
import os
import re
import sys
import threading
import time
from datetime import datetime
import sounddevice as sd
from PyQt6.QtCore import QTimer, QObject, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QLabel,
    QStackedWidget,
    QFileDialog,
)

from config import WHISPER_MODEL_SIZE, WHISPER_DEVICE, GEMINI_MODEL, OUTPUT_DIR
from audio_engine import AudioRecorder
from transcriber import Transcriber
from storage import HistoryStorage
from ai_notes import AINoteGenerator
from ui_widgets import (
    HeaderBar,
    ConversationsHomePage,
    ConversationDetailPage,
    TranscriptChatPage,
    THEME,
    extract_topic_title,
)


def _format_chat_text(text: str) -> str:
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", text or "")
    cleaned = re.sub(r"(?<!\*)\*(?!\*)", "", cleaned)
    lines = []
    for raw_line in cleaned.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("- "):
            stripped = "• " + stripped[2:].strip()
        lines.append(stripped)
    return "\n".join(lines).strip()


class WorkerSignals(QObject):
    model_ready = pyqtSignal()
    transcription_done = pyqtSignal(dict)
    notes_ready = pyqtSignal(str, str, str, str)
    notes_error = pyqtSignal(str, str)
    quiz_ready = pyqtSignal(str, list, str)
    quiz_error = pyqtSignal(str, str)
    chat_ready = pyqtSignal(str)
    chat_error = pyqtSignal(str)
    error = pyqtSignal(str)


class WaveScribeApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WaveScribe — AI Audio Recorder & Transcriber")
        self.resize(1280, 860)
        self.setMinimumSize(1040, 720)
        self.setStyleSheet(f"QMainWindow {{ background-color: {THEME['canvas_bg']}; }}")

        self.recorder = AudioRecorder()
        self.transcriber = Transcriber()
        self.storage = HistoryStorage()
        self.ai_notes = AINoteGenerator()
        self.signals = WorkerSignals()

        self._recording_start = 0.0
        self._wave_step = 0
        self._current_entry_id = None
        self._current_audio_path = None
        self._generating_ids = set()
        self._input_device_name = self._get_input_device_name()

        self.signals.model_ready.connect(self._on_model_ready)
        self.signals.transcription_done.connect(self._on_transcription_done)
        self.signals.notes_ready.connect(self._on_notes_ready)
        self.signals.notes_error.connect(self._on_notes_error)
        self.signals.quiz_ready.connect(self._on_quiz_ready)
        self.signals.quiz_error.connect(self._on_quiz_error)
        self.signals.chat_ready.connect(self._on_chat_ready)
        self.signals.chat_error.connect(self._on_chat_error)
        self.signals.error.connect(self._show_error)

        self._build_layout()
        self._refresh_conversations()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_timer)

        self._wave_timer = QTimer(self)
        self._wave_timer.timeout.connect(self._animate_waveform)
        self._wave_timer.start(35)

        threading.Thread(target=self._load_whisper_model, daemon=True).start()

    @staticmethod
    def _get_input_device_name() -> str:
        try:
            info = sd.query_devices(kind="input")
            return str(info.get("name") or "Default Microphone")
        except Exception:
            return "Default Microphone"

    def _build_layout(self):
        central = QWidget()
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.header = HeaderBar()
        root_layout.addWidget(self.header)

        self.pages = QStackedWidget()

        self.home_page = ConversationsHomePage(
            on_toggle_record=self.toggle_recording,
            on_open_conversation=self.open_conversation,
            on_delete_conversation=self.delete_conversation,
            on_open_chat_page=self.open_chat_page,
            on_quick_prompt=self.open_chat_with_prompt,
            device_name=self._input_device_name,
        )

        self.detail_page = ConversationDetailPage(
            on_back=self.go_home,
            on_play=self.play_current_audio,
            on_stop_play=self.stop_current_audio,
            on_generate_quiz=self.generate_quiz,
            on_copy=self.copy_detail_text,
            on_export=self.export_detail_text,
        )

        self.chat_page = TranscriptChatPage(
            on_back=self.go_home,
            on_ask=self.ask_transcript_chatbot,
        )

        self.pages.addWidget(self.home_page)
        self.pages.addWidget(self.detail_page)
        self.pages.addWidget(self.chat_page)
        root_layout.addWidget(self.pages, stretch=1)

        footer = QLabel(
            f"   Whisper: {WHISPER_MODEL_SIZE} ({WHISPER_DEVICE.upper()})  |  Primary Gemini: {GEMINI_MODEL} (auto-routed by task & quota)  |  Saved in outputs/"
        )
        footer.setFixedHeight(34)
        footer.setStyleSheet(f"""
            QLabel {{
                background-color: {THEME['surface']};
                color: {THEME['muted']};
                font-size: 11px;
                border-top: 1px solid {THEME['border']};
                padding-left: 20px;
            }}
        """)
        root_layout.addWidget(footer)

    # ------------------------------------------
    # Navigation & Conversations
    # ------------------------------------------
    def go_home(self):
        self.recorder.stop_playback()
        self.detail_page.set_stop_play_enabled(False)
        self.pages.setCurrentWidget(self.home_page)
        self._refresh_conversations(selected_id=self._current_entry_id)

    def open_chat_page(self):
        self.recorder.stop_playback()
        self.detail_page.set_stop_play_enabled(False)
        self.chat_page.set_entries(self.storage.get_all(), self._current_entry_id)
        self.pages.setCurrentWidget(self.chat_page)

    def open_chat_with_prompt(self, prompt_text: str):
        self.open_chat_page()
        self.chat_page.set_draft_question(prompt_text)

    def _refresh_conversations(self, selected_id=None):
        entries = self.storage.get_all()
        self.home_page.populate(
            entries,
            selected_id=selected_id,
            generating_ids=self._generating_ids,
        )
        self.chat_page.set_entries(entries, selected_id or self._current_entry_id)

    def open_conversation(self, entry_id: str):
        entry = self.storage.get_by_id(entry_id)
        if not entry:
            return
        self._current_entry_id = entry["id"]
        self._current_audio_path = entry["audio_path"]
        audio_exists = os.path.exists(self._current_audio_path)

        display_title = extract_topic_title(entry.get("notes", "")) or entry["title"]
        self.detail_page.set_conversation_data(
            title=display_title,
            duration=entry["duration"],
            transcript=entry.get("transcript", ""),
            notes=entry.get("notes", ""),
            quiz=entry.get("quiz", []),
            audio_exists=audio_exists,
        )
        self.detail_page.set_stop_play_enabled(False)
        self.pages.setCurrentWidget(self.detail_page)

    def delete_conversation(self, entry_id: str):
        self._generating_ids.discard(entry_id)
        if entry_id == self._current_entry_id:
            self.recorder.stop_playback()
            self._current_entry_id = None
            self._current_audio_path = None
            self.pages.setCurrentWidget(self.home_page)
        self.storage.delete_entry(entry_id)
        self._refresh_conversations()

    # ------------------------------------------
    # Background Workers
    # ------------------------------------------
    def _load_whisper_model(self):
        try:
            self.transcriber.load_model()
            self.signals.model_ready.emit()
        except Exception as exc:
            self.signals.error.emit(str(exc))

    def _on_model_ready(self):
        self.header.set_status("Whisper AI Ready", THEME["mint_ink"], THEME["mint_bg"])
        self.home_page.record_bar.set_ready()

    # ------------------------------------------
    # Recording & Transcription Flow
    # ------------------------------------------
    def toggle_recording(self):
        if self.recorder.is_recording:
            self.stop_recording()
        else:
            self.start_recording()

    def start_recording(self):
        if self.recorder.is_recording or not self.transcriber.is_ready:
            return

        try:
            self.recorder.start()
        except Exception as exc:
            self._show_error(str(exc))
            return

        self._recording_start = time.time()
        self.home_page.record_bar.set_timer(0)
        self.home_page.record_bar.set_recording()
        self.header.set_status("Recording audio...", THEME["coral_hover"], "#FFE4EA")
        self._clock_timer.start(250)

    def stop_recording(self):
        if not self.recorder.is_recording:
            return

        self._clock_timer.stop()
        self.recorder.stop()
        self.home_page.left_panel.set_amplitude(0.0)
        self.home_page.record_bar.set_processing()
        self.header.set_status("Transcribing with Whisper AI...", THEME["amber_hover"], THEME["surface_warm"])

        elapsed = int(time.time() - self._recording_start)
        threading.Thread(
            target=self._process_audio,
            args=(elapsed,),
            daemon=True,
        ).start()

    def _process_audio(self, duration_sec: int):
        try:
            wav_path = self.storage.new_recording_path()
            self.recorder.save_wav(wav_path)
            transcript = self.transcriber.transcribe(wav_path)
            entry = self.storage.add_entry(wav_path, transcript, duration_sec)
            self.signals.transcription_done.emit(entry)
        except Exception as exc:
            self.signals.error.emit(str(exc))

    def _on_transcription_done(self, entry: dict):
        self.home_page.record_bar.set_ready()
        transcript = (entry.get("transcript") or "").strip()

        if transcript and transcript != "No speech detected.":
            self._generating_ids.add(entry["id"])
            self._refresh_conversations(selected_id=entry["id"])
            self.header.set_status("Generating AI notes...", THEME["violet"], THEME["pill_bg"])

            threading.Thread(
                target=self._generate_notes_worker,
                args=(entry["id"], transcript, entry.get("title", "")),
                daemon=True,
            ).start()
        else:
            self._refresh_conversations(selected_id=entry["id"])
            self.header.set_status("Whisper AI Ready", THEME["mint_ink"], THEME["mint_bg"])

    # ------------------------------------------
    # Automatic Gemini AI Notes & Topic Title
    # ------------------------------------------
    def _find_history_files(self) -> list:
        paths = []
        for attr in ("history_path", "file_path", "db_path", "storage_path"):
            val = getattr(self.storage, attr, None)
            if isinstance(val, str) and val.endswith(".json") and os.path.exists(val):
                paths.append(val)
        if not paths and os.path.isdir(OUTPUT_DIR):
            for name in os.listdir(OUTPUT_DIR):
                if name.endswith(".json"):
                    paths.append(os.path.join(OUTPUT_DIR, name))
        return list(dict.fromkeys(paths))

    def _persist_title(self, entry_id: str, new_title: str) -> str:
        clean_title = (new_title or "").strip()
        if not clean_title:
            return "Untitled Recording"

        try:
            self.storage.update_title(entry_id, clean_title)
        except AttributeError:
            pass

        for attr in ("entries", "items", "records", "data"):
            container = getattr(self.storage, attr, None)
            if isinstance(container, list):
                for item in container:
                    if isinstance(item, dict) and item.get("id") == entry_id:
                        item["title"] = clean_title

        for path in self._find_history_files():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                modified = False
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item.get("id") == entry_id:
                            item["title"] = clean_title
                            modified = True
                elif isinstance(data, dict) and isinstance(data.get("entries"), list):
                    for item in data["entries"]:
                        if isinstance(item, dict) and item.get("id") == entry_id:
                            item["title"] = clean_title
                            modified = True
                if modified:
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=2)
            except Exception:
                pass

        return clean_title

    def _generate_notes_worker(self, entry_id: str, transcript: str, current_title: str):
        try:
            notes = self.ai_notes.generate_notes(transcript)
            model_used = self.ai_notes.last_model_used or GEMINI_MODEL
            self.storage.update_notes(entry_id, notes)
            resolved_title = extract_topic_title(notes) or current_title or "Untitled Recording"
            resolved_title = self._persist_title(entry_id, resolved_title)
            self.signals.notes_ready.emit(entry_id, notes, resolved_title, model_used)
        except Exception as exc:
            self.signals.notes_error.emit(entry_id, str(exc))

    def _on_notes_ready(self, entry_id: str, notes: str, title: str, model_used: str):
        self._generating_ids.discard(entry_id)
        self._refresh_conversations(selected_id=self._current_entry_id)

        if self._current_entry_id == entry_id:
            self.detail_page.title_lbl.setText(title)
            self.detail_page.set_notes(notes)

        if not self._generating_ids:
            self.header.set_status(f"AI Notes Ready ({model_used})", THEME["mint_ink"], THEME["mint_bg"])

    def _on_notes_error(self, entry_id: str, message: str):
        self._generating_ids.discard(entry_id)
        self._refresh_conversations(selected_id=self._current_entry_id)
        self._show_error(message)

    # ------------------------------------------
    # Interactive AI Quiz
    # ------------------------------------------
    def generate_quiz(self):
        if not self._current_entry_id:
            return
        entry = self.storage.get_by_id(self._current_entry_id)
        transcript = (entry.get("transcript") or "").strip() if entry else ""
        if not transcript or transcript == "No speech detected.":
            self._show_error("No transcript text available to quiz on.")
            return

        entry_id = self._current_entry_id
        self.detail_page.set_quiz_loading(True)
        self.header.set_status("Building quiz...", THEME["cobalt"], "#DBEAFE")

        threading.Thread(
            target=self._generate_quiz_worker,
            args=(entry_id, transcript),
            daemon=True,
        ).start()

    def _generate_quiz_worker(self, entry_id: str, transcript: str):
        try:
            quiz_data = self.ai_notes.generate_quiz(transcript)
            model_used = self.ai_notes.last_model_used or "gemini-3.5-flash-lite"
            self.storage.update_quiz(entry_id, quiz_data)
            self.signals.quiz_ready.emit(entry_id, quiz_data, model_used)
        except Exception as exc:
            self.signals.quiz_error.emit(entry_id, str(exc))

    def _on_quiz_ready(self, entry_id: str, quiz_data: list, model_used: str):
        if self._current_entry_id == entry_id:
            self.detail_page.set_quiz_loading(False)
            self.detail_page.set_quiz(quiz_data)
        self.header.set_status(f"Quiz Ready ({model_used})", THEME["mint_ink"], THEME["mint_bg"])

    def _on_quiz_error(self, entry_id: str, message: str):
        if self._current_entry_id == entry_id:
            self.detail_page.set_quiz_loading(False)
        self._show_error(message)

    # ------------------------------------------
    # Transcript Q&A Chatbot
    # ------------------------------------------
    def ask_transcript_chatbot(self, question: str, scope_mode: str, target_entry_id: str):
        self.chat_page.append_message("You", _format_chat_text(question))
        self.chat_page.set_loading(True)

        entries = self.storage.get_all()
        threading.Thread(
            target=self._chat_worker,
            args=(question, entries, scope_mode, target_entry_id),
            daemon=True,
        ).start()

    def _chat_worker(self, question: str, entries: list, scope_mode: str, target_entry_id: str):
        try:
            answer = self.ai_notes.ask_transcripts(question, entries, scope_mode, target_entry_id)
            self.signals.chat_ready.emit(_format_chat_text(answer))
        except Exception as exc:
            self.signals.chat_error.emit(str(exc))

    def _on_chat_ready(self, answer: str):
        self.chat_page.set_loading(False)
        self.chat_page.append_message("Assistant", answer)

    def _on_chat_error(self, message: str):
        self.chat_page.set_loading(False)
        self.chat_page.append_message("System", message)

    def _show_error(self, message: str):
        self.header.set_status(f"Error: {message}", THEME["coral_hover"], "#FFE4EA")
        if self.transcriber.is_ready:
            self.home_page.record_bar.set_ready()

    # ------------------------------------------
    # Timers & Actions
    # ------------------------------------------
    def _update_timer(self):
        if self.recorder.is_recording:
            self.home_page.record_bar.set_timer(int(time.time() - self._recording_start))

    def _animate_waveform(self):
        is_rec = self.recorder.is_recording
        amp = self.recorder.get_amplitude() if is_rec else 0.0
        self.home_page.record_bar.waveform.update_wave(is_rec, amp, self._wave_step)
        self.home_page.left_panel.set_amplitude(amp if is_rec else 0.0)
        self._wave_step += 1

    def play_current_audio(self):
        if not self._current_audio_path:
            return
        try:
            self.recorder.play_wav(self._current_audio_path)
            self.detail_page.set_stop_play_enabled(True)
            self.header.set_status("Playing recording...", THEME["amber_hover"], THEME["surface_warm"])
        except Exception as exc:
            self._show_error(str(exc))

    def stop_current_audio(self):
        self.recorder.stop_playback()
        self.detail_page.set_stop_play_enabled(False)
        self.header.set_status("Playback stopped", THEME["muted"], THEME["pill_bg"])

    def copy_detail_text(self):
        text = self.detail_page.get_active_text()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.header.set_status("Copied to clipboard", THEME["mint_ink"], THEME["mint_bg"])

    def export_detail_text(self):
        text = self.detail_page.get_active_text()
        if not text:
            return

        os.makedirs(OUTPUT_DIR, exist_ok=True)
        prefix = self.detail_page.export_prefix()
        default_name = f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        default_path = os.path.join(OUTPUT_DIR, default_name)

        path, _ = QFileDialog.getSaveFileName(
            self, "Export Text", default_path, "Text Files (*.txt)"
        )
        if path:
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)
            self.header.set_status("Exported successfully", THEME["mint_ink"], THEME["mint_bg"])

    def closeEvent(self, event):
        self.recorder.stop()
        self.recorder.stop_playback()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WaveScribeApp()
    window.show()
    sys.exit(app.exec())