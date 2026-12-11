import math
import re
import sys
from PyQt6.QtCore import Qt, QPointF, QTimer, QRectF
from PyQt6.QtGui import QPainter, QPen, QColor, QPainterPath, QBrush
from PyQt6.QtWidgets import (
    QWidget,
    QFrame,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QScrollArea,
    QLineEdit,
    QProgressBar,
    QComboBox,
)

from config import COLORS

THEME = {
    "canvas_bg": "#FAF7FF",
    "surface": "#FFFFFF",
    "surface_alt": "#F6F2FF",
    "surface_warm": "#FFF9F2",
    "border": "#E6DDF7",
    "border_warm": "#F6DEC2",
    "ink": "#1E1B4B",
    "muted": "#645D82",
    "coral": "#F43F5E",
    "coral_hover": "#E11D48",
    "amber": "#F59E0B",
    "amber_hover": "#D97706",
    "violet": "#7C3AED",
    "violet_hover": "#6D28D9",
    "indigo": "#312E81",
    "indigo_hover": "#1E1B4B",
    "cobalt": "#2563EB",
    "cobalt_hover": "#1D4ED8",
    "mint_bg": "#ECFDF5",
    "mint_ink": "#047857",
    "mint_bar": "#10B981",
    "pill_bg": "#F1ECFA",
}

COMBO_STYLE = f"""
    QComboBox {{
        background-color: rgba(255, 255, 255, 175);
        color: {THEME['ink']};
        border: 1px solid rgba(196, 181, 253, 180);
        border-radius: 10px;
        padding: 0 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QComboBox:hover {{
        background-color: rgba(255, 255, 255, 225);
        border-color: rgba(124, 58, 237, 170);
    }}
    QComboBox::drop-down {{
        border: none;
        width: 22px;
        background: transparent;
    }}
    QComboBox QAbstractItemView {{
        background-color: rgba(250, 247, 255, 238);
        color: {THEME['ink']};
        border: 1px solid rgba(196, 181, 253, 200);
        border-radius: 10px;
        padding: 4px;
        outline: none;
        selection-background-color: rgba(124, 58, 237, 45);
        selection-color: {THEME['ink']};
    }}
    QComboBox QAbstractItemView::item {{
        padding: 6px 10px;
        border-radius: 6px;
        background: transparent;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: rgba(244, 63, 94, 24);
    }}
"""


def _get_platform_lecture_tip() -> str:
    if sys.platform == "darwin":
        return "Keep Mic Mode on Standard for long sessions; notes and quizzes auto-sync."
    if sys.platform.startswith("win"):
        return "Disable aggressive mic enhancements for long sessions; notes and quizzes auto-sync."
    return "Check input device gain before long sessions; notes and quizzes auto-sync."


def extract_topic_title(notes_md: str) -> str:
    if not notes_md:
        return ""
    for line in notes_md.splitlines():
        s = line.strip()
        if not s:
            continue
        match = re.match(r"^(?:#+\s*)?Topic\s*:\s*(.+)$", s, flags=re.IGNORECASE)
        if match:
            topic = match.group(1).strip()
            topic = re.sub(r"^\[(.+)\]$", r"\1", topic).strip()
            topic = re.sub(r"\*\*(.*?)\*\*", r"\1", topic).strip()
            topic = re.sub(r"(?<!\*)\*(?!\*)", "", topic).strip()
            return topic
    return ""


def _extract_takeaway(notes_md: str) -> str:
    if not notes_md:
        return ""
    for line in notes_md.splitlines():
        s = line.strip()
        if s.startswith("- "):
            clean = re.sub(r"\*\*(.*?)\*\*", r"\1", s[2:]).strip()
            clean = re.sub(r"(?<!\*)\*(?!\*)", "", clean).strip()
            if clean:
                return clean[:115] + ("..." if len(clean) > 115 else "")
    return ""


def _display_row_title(entry: dict, is_generating: bool) -> str:
    from_notes = extract_topic_title(entry.get("notes", ""))
    if from_notes:
        return from_notes

    title = (entry.get("title") or "").strip()
    looks_like_timestamp = bool(
        re.match(r"^[A-Z][a-z]{2}\s+\d{1,2},\s+\d{1,2}:\d{2}(\s*[AP]M)?$", title)
    )
    if not title or looks_like_timestamp or title == "Untitled Recording":
        return "Generating Title..." if is_generating else "Untitled Recording"
    return title


class SpinnerWidget(QWidget):
    def __init__(self, size: int = 18, color: str = THEME["violet"], parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color = QColor(color)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._rotate)
        self._timer.start(30)

    def _rotate(self):
        self._angle = (self._angle + 15) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(2.5, 2.5, self.width() - 5, self.height() - 5)

        track_pen = QPen(QColor(THEME["border"]), 2.5)
        painter.setPen(track_pen)
        painter.drawEllipse(rect)

        arc_pen = QPen(self._color, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(rect, -self._angle * 16, -240 * 16)


class WaveformWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)
        self.is_recording = False
        self.amplitude = 0.0
        self.step = 0

    def update_wave(self, is_recording: bool, amplitude: float, step: int):
        self.is_recording = is_recording
        self.amplitude = amplitude
        self.step = step
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return

        if not self.is_recording:
            path = QPainterPath()
            for x in range(0, w + 1, 6):
                y = h / 2 + math.sin(x * 0.045) * 2.5
                if x == 0:
                    path.moveTo(QPointF(x, y))
                else:
                    path.lineTo(QPointF(x, y))
            pen = QPen(QColor("#C4B5FD"), 2.0)
            painter.setPen(pen)
            painter.drawPath(path)
            return

        amp = min(5 + self.amplitude * 28, 14)
        layers = [
            (QColor(THEME["amber"]), 0.036, 0.4),
            (QColor(THEME["coral"]), 0.026, 1.2),
            (QColor(THEME["violet"]), 0.044, 2.0),
        ]
        for color, freq, phase in layers:
            path = QPainterPath()
            for x in range(0, w + 1, 5):
                envelope = math.sin(x * math.pi / w)
                y = h / 2 + math.sin(x * freq + self.step * 0.16 + phase) * amp * envelope
                if x == 0:
                    path.moveTo(QPointF(x, y))
                else:
                    path.lineTo(QPointF(x, y))
            pen = QPen(color, 2.1)
            painter.setPen(pen)
            painter.drawPath(path)


class HeaderBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['surface']},
                    stop:0.5 {THEME['surface_warm']},
                    stop:1 {THEME['surface_alt']}
                );
                border-bottom: 1px solid {THEME['border']};
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)

        logo_icon = QLabel("//")
        logo_icon.setStyleSheet(
            f"font-size: 20px; font-weight: 900; color: {THEME['coral']}; border: none; background: transparent;"
        )
        layout.addWidget(logo_icon)

        logo_title = QLabel("WaveScribe")
        logo_title.setStyleSheet(
            f"font-size: 19px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent; margin-left: 4px;"
        )
        layout.addWidget(logo_title)
        layout.addStretch()

    def set_status(self, text: str, text_color: str, bg_color: str):
        pass


class CompactRecordBar(QFrame):
    """Compact top-left record control bar."""

    def __init__(self, on_toggle, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['surface']},
                    stop:1 {THEME['surface_warm']}
                );
                border: 1px solid {THEME['border_warm']};
                border-radius: 16px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(12)

        self.record_btn = QPushButton("Record")
        self.record_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.record_btn.setFixedHeight(36)
        self.record_btn.setEnabled(False)
        self.record_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['coral']},
                    stop:1 {THEME['amber']}
                );
                color: #FFFFFF;
                font-size: 13px;
                font-weight: 700;
                padding: 0 18px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['coral_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.record_btn.clicked.connect(on_toggle)
        layout.addWidget(self.record_btn)

        self.timer_lbl = QLabel("00:00")
        self.timer_lbl.setStyleSheet(
            f"font-size: 15px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        layout.addWidget(self.timer_lbl)

        self.waveform = WaveformWidget()
        self.waveform.setFixedWidth(120)
        layout.addWidget(self.waveform)

        self.state_lbl = QLabel("Ready")
        self.state_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {THEME['violet']}; border: none; background: transparent;"
        )
        layout.addWidget(self.state_lbl)

    def set_ready(self):
        self.record_btn.setText("Record")
        self.record_btn.setEnabled(True)
        self.record_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['coral']},
                    stop:1 {THEME['amber']}
                );
                color: #FFFFFF;
                font-size: 13px;
                font-weight: 700;
                padding: 0 18px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['coral_hover']}; }}
        """)
        self.state_lbl.setText("Ready")

    def set_recording(self):
        self.record_btn.setText("Stop")
        self.record_btn.setEnabled(True)
        self.record_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['indigo']};
                color: #FFFFFF;
                font-size: 13px;
                font-weight: 700;
                padding: 0 18px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['indigo_hover']}; }}
        """)
        self.state_lbl.setText("Recording")

    def set_processing(self):
        self.record_btn.setText("Transcribing")
        self.record_btn.setEnabled(False)
        self.state_lbl.setText("Processing")

    def set_timer(self, seconds: int):
        mins, secs = divmod(seconds, 60)
        self.timer_lbl.setText(f"{mins:02}:{secs:02}")


class TopStudioStrip(QFrame):
    """Top strip beside the record bar for searching specific transcripts."""

    def __init__(self, on_search_change, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['surface_alt']},
                    stop:1 {THEME['surface']}
                );
                border: 1px solid {THEME['border']};
                border-radius: 16px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        lbl = QLabel("Search Transcripts")
        lbl.setStyleSheet(
            f"font-size: 11px; font-weight: 800; color: {THEME['violet']}; border: none; background: transparent;"
        )
        layout.addWidget(lbl)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search inside specific transcripts...")
        self.search_input.setFixedHeight(34)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {THEME['surface']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 9px;
                padding: 0 12px;
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: {THEME['violet']};
                background-color: {THEME['surface_warm']};
            }}
        """)
        self.search_input.textChanged.connect(on_search_change)
        layout.addWidget(self.search_input, stretch=1)

        clear_btn = QPushButton("Clear")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['pill_bg']};
                color: {THEME['violet']};
                border: 1px solid {THEME['border']};
                border-radius: 9px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: #E5DCFA;
                border-color: {THEME['violet']};
            }}
        """)
        clear_btn.clicked.connect(self.search_input.clear)
        layout.addWidget(clear_btn)


class TranscriptChatPage(QWidget):
    """Dedicated page for asking questions across saved transcripts."""

    def __init__(self, on_back, on_ask, parent=None):
        super().__init__(parent)
        self._on_ask = on_ask

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.setSpacing(14)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        back_btn = QPushButton("Back to Conversations")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setFixedHeight(34)
        back_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['surface']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 10px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: {THEME['surface_alt']}; }}
        """)
        back_btn.clicked.connect(on_back)
        top_row.addWidget(back_btn)

        title_lbl = QLabel("Transcript Assistant")
        title_lbl.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {THEME['ink']};"
        )
        top_row.addWidget(title_lbl)
        top_row.addStretch()

        scope_lbl = QLabel("Scope:")
        scope_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {THEME['muted']};"
        )
        top_row.addWidget(scope_lbl)

        self.scope_combo = QComboBox()
        self.scope_combo.setFixedHeight(34)
        self.scope_combo.setMinimumWidth(220)
        self.scope_combo.setStyleSheet(COMBO_STYLE)
        top_row.addWidget(self.scope_combo)

        outer.addLayout(top_row)

        chat_card = QFrame()
        chat_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 18px;
            }}
        """)
        card_layout = QVBoxLayout(chat_card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)

        sub_lbl = QLabel("Ask questions about any individual recording or across all saved transcripts.")
        sub_lbl.setStyleSheet(
            f"font-size: 12px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        card_layout.addWidget(sub_lbl)

        self.chat_history = QTextEdit()
        self.chat_history.setReadOnly(True)
        self.chat_history.setPlaceholderText(
            "Ask a question to search and synthesize facts from your transcripts..."
        )
        self.chat_history.setStyleSheet(f"""
            QTextEdit {{
                background-color: {THEME['surface_alt']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
                padding: 14px;
                font-size: 13px;
            }}
        """)
        card_layout.addWidget(self.chat_history, stretch=1)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)

        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("Type your question about the transcripts...")
        self.question_input.setFixedHeight(38)
        self.question_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {THEME['surface_warm']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border_warm']};
                border-radius: 10px;
                padding: 0 12px;
                font-size: 13px;
            }}
            QLineEdit:focus {{ border-color: {THEME['violet']}; }}
        """)
        self.question_input.returnPressed.connect(self._submit)
        input_row.addWidget(self.question_input, stretch=1)

        self.send_btn = QPushButton("Ask")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setFixedSize(76, 38)
        self.send_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['violet']};
                color: #FFFFFF;
                font-size: 13px;
                font-weight: 700;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['violet_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.send_btn.clicked.connect(self._submit)
        input_row.addWidget(self.send_btn)

        clear_btn = QPushButton("Clear Chat")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setFixedHeight(38)
        clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['pill_bg']};
                color: {THEME['muted']};
                font-size: 12px;
                font-weight: 600;
                padding: 0 14px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['border']}; }}
        """)
        clear_btn.clicked.connect(self.chat_history.clear)
        input_row.addWidget(clear_btn)

        card_layout.addLayout(input_row)
        outer.addWidget(chat_card, stretch=1)

    def set_entries(self, entries: list, current_entry_id: str = None):
        current_mode = self.scope_combo.currentData()
        self.scope_combo.blockSignals(True)
        self.scope_combo.clear()
        self.scope_combo.addItem("All Saved Transcripts", ("all", None))

        if current_entry_id:
            match = next((e for e in entries if e.get("id") == current_entry_id), None)
            if match:
                t_label = _display_row_title(match, False)
                short_title = t_label if len(t_label) <= 24 else t_label[:23] + "..."
                self.scope_combo.addItem(f"Selected: {short_title}", ("selected", current_entry_id))

        for e in entries[:15]:
            t_label = _display_row_title(e, False)
            label = t_label if len(t_label) <= 28 else t_label[:27] + "..."
            self.scope_combo.addItem(label, ("selected", e["id"]))

        if current_mode:
            for i in range(self.scope_combo.count()):
                if self.scope_combo.itemData(i) == current_mode:
                    self.scope_combo.setCurrentIndex(i)
                    break

        self.scope_combo.blockSignals(False)

    def set_draft_question(self, text: str):
        self.question_input.setText(text)
        self.question_input.setFocus()

    def _submit(self):
        q = self.question_input.text().strip()
        if not q or not self.send_btn.isEnabled():
            return
        scope_data = self.scope_combo.currentData() or ("all", None)
        scope_mode, target_id = scope_data
        self.question_input.clear()
        self._on_ask(q, scope_mode, target_id)

    def append_message(self, role: str, text: str):
        safe = (
            (text or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )
        color = THEME["violet"] if role == "You" else THEME["ink"]
        block = f"<p style='margin: 0 0 10px 0; line-height: 1.45;'><strong style='color:{color};'>{role}:</strong> {safe}</p>"
        self.chat_history.append(block)
        sb = self.chat_history.verticalScrollBar()
        sb.setValue(sb.maximum())

    def set_loading(self, loading: bool):
        self.send_btn.setEnabled(not loading)
        self.question_input.setEnabled(not loading)
        self.send_btn.setText("..." if loading else "Ask")


class LeftSessionPanel(QFrame):
    """Left rail: mic level meter, filters, button to open chatbot page, quick prompts, and lecture tip."""

    def __init__(
        self,
        on_filter_change,
        on_open_chat_page,
        on_quick_prompt,
        device_name: str = "Default Mic",
        parent=None,
    ):
        super().__init__(parent)
        self.setFixedWidth(244)
        self._on_filter = on_filter_change
        self._on_quick_prompt = on_quick_prompt
        self._active_filter = "all"

        self.setObjectName("LeftSessionPanel")
        self.setStyleSheet(f"""
            QFrame#LeftSessionPanel {{
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 {THEME['surface']},
                    stop:1 {THEME['surface_alt']}
                );
                border: 1px solid {THEME['border']};
                border-radius: 18px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        mic_title = QLabel("Input Monitor")
        mic_title.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        layout.addWidget(mic_title)

        short_dev = device_name if len(device_name) <= 26 else device_name[:25] + "..."
        self.device_lbl = QLabel(short_dev)
        self.device_lbl.setStyleSheet(
            f"font-size: 11px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        layout.addWidget(self.device_lbl)

        self.level_bar = QProgressBar()
        self.level_bar.setRange(0, 100)
        self.level_bar.setValue(0)
        self.level_bar.setTextVisible(False)
        self.level_bar.setFixedHeight(8)
        self.level_bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: {THEME['pill_bg']};
                border: none;
                border-radius: 4px;
            }}
            QProgressBar::chunk {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['mint_bar']},
                    stop:1 {THEME['amber']}
                );
                border-radius: 4px;
            }}
        """)
        layout.addWidget(self.level_bar)

        filter_hdr = QLabel("Filter Lectures")
        filter_hdr.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent; margin-top: 2px;"
        )
        layout.addWidget(filter_hdr)

        self.filter_buttons = {}
        filters = [
            ("all", "All Lectures"),
            ("notes", "AI Notes Ready"),
            ("quiz", "Has Quiz"),
        ]
        for key, label in filters:
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(31)
            btn.clicked.connect(lambda checked, k=key: self.set_filter(k))
            layout.addWidget(btn)
            self.filter_buttons[key] = btn

        self._style_filters()

        chat_hdr = QLabel("Assistant")
        chat_hdr.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent; margin-top: 4px;"
        )
        layout.addWidget(chat_hdr)

        self.open_chat_btn = QPushButton("Open Transcript Chat")
        self.open_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_chat_btn.setFixedHeight(35)
        self.open_chat_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {THEME['violet']},
                    stop:1 {THEME['coral']}
                );
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['violet_hover']}; }}
        """)
        self.open_chat_btn.clicked.connect(on_open_chat_page)
        layout.addWidget(self.open_chat_btn)

        prompts_hdr = QLabel("Starter Prompts")
        prompts_hdr.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: {THEME['muted']}; border: none; background: transparent;"
        )
        layout.addWidget(prompts_hdr)

        starter_prompts = [
            "Summarize key takeaways",
            "List key people and terms",
            "Compare main ideas",
        ]
        for p_text in starter_prompts:
            p_btn = QPushButton(f"+ {p_text}")
            p_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            p_btn.setFixedHeight(28)
            p_btn.setStyleSheet(f"""
                QPushButton {{
                    text-align: left;
                    background-color: {THEME['surface']};
                    color: {THEME['violet']};
                    border: 1px solid {THEME['border']};
                    border-radius: 8px;
                    padding: 0 10px;
                    font-size: 11px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: {THEME['surface_warm']};
                    border-color: {THEME['violet']};
                }}
            """)
            p_btn.clicked.connect(lambda checked, q=p_text: self._on_quick_prompt(q))
            layout.addWidget(p_btn)

        tip_box = QFrame()
        tip_box.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface_warm']};
                border: 1px solid {THEME['border_warm']};
                border-radius: 12px;
            }}
        """)
        tip_layout = QVBoxLayout(tip_box)
        tip_layout.setContentsMargins(10, 9, 10, 9)
        tip_layout.setSpacing(3)

        tip_hdr = QLabel("Lecture Tip")
        tip_hdr.setStyleSheet(
            f"font-size: 11px; font-weight: 800; color: {THEME['amber_hover']}; border: none; background: transparent;"
        )
        tip_layout.addWidget(tip_hdr)

        tip_txt = QLabel(_get_platform_lecture_tip())
        tip_txt.setWordWrap(True)
        tip_txt.setStyleSheet(
            f"font-size: 11px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        tip_layout.addWidget(tip_txt)
        layout.addWidget(tip_box)

        layout.addStretch()

    def set_amplitude(self, amp: float):
        val = int(max(0, min(100, amp * 160)))
        self.level_bar.setValue(val)

    def set_filter(self, key: str):
        self._active_filter = key
        self._style_filters()
        self._on_filter(key)

    def _style_filters(self):
        for key, btn in self.filter_buttons.items():
            if key == self._active_filter:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        text-align: left;
                        background-color: #FFE4EA;
                        color: {THEME['coral_hover']};
                        border: 1px solid {THEME['coral']};
                        border-radius: 10px;
                        padding: 0 12px;
                        font-size: 12px;
                        font-weight: 700;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        text-align: left;
                        background-color: {THEME['surface']};
                        color: {THEME['ink']};
                        border: 1px solid {THEME['border']};
                        border-radius: 10px;
                        padding: 0 12px;
                        font-size: 12px;
                        font-weight: 600;
                    }}
                    QPushButton:hover {{
                        background-color: {THEME['pill_bg']};
                    }}
                """)


class RightMomentumPanel(QFrame):
    """Right rail: study stats cards, jump-back card, and quiz coverage card."""

    def __init__(self, on_open_latest, parent=None):
        super().__init__(parent)
        self.setFixedWidth(240)
        self._latest_id = None
        self._on_open_latest = on_open_latest

        self.setObjectName("RightMomentumPanel")
        self.setStyleSheet(f"""
            QFrame#RightMomentumPanel {{
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 {THEME['surface']},
                    stop:1 {THEME['surface_warm']}
                );
                border: 1px solid {THEME['border']};
                border-radius: 18px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hdr = QLabel("Study Overview")
        hdr.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        layout.addWidget(hdr)

        self.lectures_val = self._make_stat_tile(
            layout, "Saved Lectures", "0", THEME["coral"], THEME["surface_warm"]
        )
        self.time_val = self._make_stat_tile(
            layout, "Total Recorded", "00:00", THEME["amber"], THEME["surface_warm"]
        )
        self.notes_val = self._make_stat_tile(
            layout, "AI Notes Ready", "0", THEME["violet"], THEME["surface_alt"]
        )

        latest_box = QFrame()
        latest_box.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface_alt']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
            }}
        """)
        l_layout = QVBoxLayout(latest_box)
        l_layout.setContentsMargins(12, 10, 12, 10)
        l_layout.setSpacing(5)

        l_title = QLabel("Jump Back In")
        l_title.setStyleSheet(
            f"font-size: 11px; font-weight: 800; color: {THEME['violet']}; border: none; background: transparent;"
        )
        l_layout.addWidget(l_title)

        self.latest_desc = QLabel("No sessions yet.")
        self.latest_desc.setWordWrap(True)
        self.latest_desc.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {THEME['ink']}; border: none; background: transparent;"
        )
        l_layout.addWidget(self.latest_desc)

        self.latest_btn = QPushButton("Open Latest")
        self.latest_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.latest_btn.setFixedHeight(32)
        self.latest_btn.setEnabled(False)
        self.latest_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['indigo']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['indigo_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.latest_btn.clicked.connect(self._handle_latest)
        l_layout.addWidget(self.latest_btn)

        layout.addWidget(latest_box)

        quiz_box = QFrame()
        quiz_box.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
            }}
        """)
        q_layout = QVBoxLayout(quiz_box)
        q_layout.setContentsMargins(12, 10, 12, 10)
        q_layout.setSpacing(4)

        q_title = QLabel("Study Readiness")
        q_title.setStyleSheet(
            f"font-size: 11px; font-weight: 800; color: {THEME['cobalt']}; border: none; background: transparent;"
        )
        q_layout.addWidget(q_title)

        self.quiz_cov_lbl = QLabel("0 of 0 lectures have quizzes")
        self.quiz_cov_lbl.setWordWrap(True)
        self.quiz_cov_lbl.setStyleSheet(
            f"font-size: 11px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        q_layout.addWidget(self.quiz_cov_lbl)

        layout.addWidget(quiz_box)
        layout.addStretch()

    def _make_stat_tile(
        self, parent_layout, label: str, initial: str, accent: str, fill_bg: str
    ) -> QLabel:
        tile = QFrame()
        tile.setStyleSheet(f"""
            QFrame {{
                background-color: {fill_bg};
                border: 1px solid {THEME['border']};
                border-left: 4px solid {accent};
                border-radius: 10px;
            }}
        """)
        t_layout = QVBoxLayout(tile)
        t_layout.setContentsMargins(10, 8, 10, 8)
        t_layout.setSpacing(2)

        lbl = QLabel(label)
        lbl.setStyleSheet(
            f"font-size: 11px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        t_layout.addWidget(lbl)

        val = QLabel(initial)
        val.setStyleSheet(
            f"font-size: 16px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        t_layout.addWidget(val)

        parent_layout.addWidget(tile)
        return val

    def _handle_latest(self):
        if self._latest_id:
            self._on_open_latest(self._latest_id)

    @staticmethod
    def _parse_duration_seconds(duration_str: str) -> int:
        try:
            parts = [int(p) for p in str(duration_str).split(":")]
            if len(parts) == 2:
                return parts[0] * 60 + parts[1]
            if len(parts) == 3:
                return parts[0] * 3600 + parts[1] * 60 + parts[2]
        except ValueError:
            pass
        return 0

    def update_stats(self, entries: list):
        count = len(entries)
        total_sec = sum(self._parse_duration_seconds(e.get("duration", "00:00")) for e in entries)
        notes_count = sum(1 for e in entries if e.get("notes"))
        quiz_count = sum(1 for e in entries if e.get("quiz"))

        hrs, rem = divmod(total_sec, 3600)
        mins, secs = divmod(rem, 60)
        time_str = f"{hrs}:{mins:02}:{secs:02}" if hrs > 0 else f"{mins:02}:{secs:02}"

        self.lectures_val.setText(str(count))
        self.time_val.setText(time_str)
        self.notes_val.setText(str(notes_count))
        self.quiz_cov_lbl.setText(
            f"{quiz_count} of {count} lecture{'s' if count != 1 else ''} have quizzes"
        )

        if entries:
            latest = entries[0]
            self._latest_id = latest["id"]
            self.latest_desc.setText(f"{_display_row_title(latest, False)} ({latest['duration']})")
            self.latest_btn.setEnabled(True)
        else:
            self._latest_id = None
            self.latest_desc.setText("No sessions yet.")
            self.latest_btn.setEnabled(False)


class ConversationsHomePage(QWidget):
    """Main landing view with top search bar, subtle edge accents, left/right rails, and centered list."""

    def __init__(
        self,
        on_toggle_record,
        on_open_conversation,
        on_delete_conversation,
        on_open_chat_page,
        on_quick_prompt,
        device_name: str = "Default Mic",
        parent=None,
    ):
        super().__init__(parent)
        self._on_open = on_open_conversation
        self._on_delete = on_delete_conversation
        self._all_entries = []
        self._filter_mode = "all"
        self._search_query = ""
        self._selected_id = None
        self._generating_ids = set()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 14, 20, 14)
        outer.setSpacing(12)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(12)
        self.record_bar = CompactRecordBar(on_toggle=on_toggle_record)
        self.top_strip = TopStudioStrip(on_search_change=self._sync_search_from_top)
        top_bar.addWidget(self.record_bar)
        top_bar.addWidget(self.top_strip, stretch=1)
        outer.addLayout(top_bar)

        main_row = QHBoxLayout()
        main_row.setSpacing(14)

        self.left_panel = LeftSessionPanel(
            on_filter_change=self._apply_filter,
            on_open_chat_page=on_open_chat_page,
            on_quick_prompt=on_quick_prompt,
            device_name=device_name,
        )
        main_row.addWidget(self.left_panel)

        center_card = QFrame()
        center_card.setStyleSheet(f"""
            QFrame#CenterConversationsCard {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 20px;
            }}
        """)
        center_card.setObjectName("CenterConversationsCard")

        card_layout = QVBoxLayout(center_card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setSpacing(10)

        header_row = QHBoxLayout()
        heading = QLabel("Saved Conversations")
        heading.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        header_row.addWidget(heading)

        self.count_lbl = QLabel("0 recordings")
        self.count_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {THEME['violet']}; border: none; background: transparent;"
        )
        header_row.addWidget(self.count_lbl)
        header_row.addStretch()

        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.setFixedHeight(32)
        self.delete_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #FFE4EA;
                color: {THEME['coral_hover']};
                font-size: 12px;
                font-weight: 700;
                padding: 0 12px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{ background-color: #FECDD3; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.delete_btn.clicked.connect(self._handle_delete)
        header_row.addWidget(self.delete_btn)

        card_layout.addLayout(header_row)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by title, notes, or transcript text...")
        self.search_input.setFixedHeight(36)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {THEME['surface_alt']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 10px;
                padding: 0 12px;
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: {THEME['violet']};
                background-color: {THEME['surface_warm']};
            }}
        """)
        self.search_input.textChanged.connect(self._sync_search_from_card)
        card_layout.addWidget(self.search_input)

        self.list_stack = QStackedWidget()

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                background-color: {THEME['surface_alt']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
                margin-bottom: 8px;
            }}
            QListWidget::item:hover {{
                background-color: {THEME['surface_warm']};
                border-color: {THEME['amber']};
            }}
            QListWidget::item:selected {{
                background-color: #FFE4EA;
                border: 1px solid {THEME['coral']};
            }}
        """)
        self.list_widget.itemClicked.connect(
            lambda item: self._on_open(item.data(Qt.ItemDataRole.UserRole))
        )

        self.empty_state = QFrame()
        self.empty_state.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface_warm']};
                border: 1px dashed {THEME['border_warm']};
                border-radius: 14px;
            }}
        """)
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(10)

        self.empty_title = QLabel("No saved conversations yet")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title.setStyleSheet(
            f"font-size: 15px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        empty_layout.addWidget(self.empty_title)

        self.empty_sub = QLabel(
            "Click Record in the top-left to capture a lecture.\n"
            "Whisper transcribes locally, and Gemini builds connected notes and quizzes."
        )
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_sub.setStyleSheet(
            f"font-size: 12px; color: {THEME['muted']}; border: none; background: transparent;"
        )
        empty_layout.addWidget(self.empty_sub)

        self.list_stack.addWidget(self.list_widget)
        self.list_stack.addWidget(self.empty_state)
        card_layout.addWidget(self.list_stack, stretch=1)

        main_row.addWidget(center_card, stretch=1)

        self.right_panel = RightMomentumPanel(on_open_latest=on_open_conversation)
        main_row.addWidget(self.right_panel)

        outer.addLayout(main_row, stretch=1)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(124, 58, 237, 14)))
        painter.drawEllipse(QRectF(-55, h * 0.25, 135, 135))
        painter.setBrush(QBrush(QColor(244, 63, 94, 14)))
        painter.drawEllipse(QRectF(w - 80, h * 0.58, 145, 145))
        painter.setBrush(QBrush(QColor(245, 158, 11, 16)))
        painter.drawEllipse(QRectF(w - 50, h * 0.14, 95, 95))

        arc_pen = QPen(QColor(124, 58, 237, 26), 1.5)
        painter.setPen(arc_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(-25, h * 0.65, 110, 110), -60 * 16, 150 * 16)
        painter.drawArc(QRectF(w - 85, h * 0.35, 115, 115), 110 * 16, 150 * 16)

    def _sync_search_from_top(self, text: str):
        if self.search_input.text() != text:
            self.search_input.blockSignals(True)
            self.search_input.setText(text)
            self.search_input.blockSignals(False)
        self._search_query = text.strip().lower()
        self._render_list()

    def _sync_search_from_card(self, text: str):
        if self.top_strip.search_input.text() != text:
            self.top_strip.search_input.blockSignals(True)
            self.top_strip.search_input.setText(text)
            self.top_strip.search_input.blockSignals(False)
        self._search_query = text.strip().lower()
        self._render_list()

    def _apply_filter(self, mode: str):
        self._filter_mode = mode
        self._render_list()

    def _handle_delete(self):
        item = self.list_widget.currentItem()
        if item:
            self._on_delete(item.data(Qt.ItemDataRole.UserRole))

    def _build_conversation_row(self, entry: dict, is_generating: bool) -> QWidget:
        row = QWidget()
        row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.setStyleSheet("background: transparent; border: none;")

        layout = QVBoxLayout(row)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)

        row_title = _display_row_title(entry, is_generating)
        title_lbl = QLabel(row_title)
        title_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {THEME['ink']}; background: transparent; border: none;"
        )
        top.addWidget(title_lbl)

        if entry.get("notes") and not is_generating:
            badge = QLabel("Notes Ready")
            badge.setStyleSheet(
                f"font-size: 11px; font-weight: 700; color: {THEME['violet']}; background: {THEME['pill_bg']}; "
                "padding: 2px 8px; border-radius: 6px; border: none;"
            )
            top.addWidget(badge)

        if entry.get("quiz"):
            q_badge = QLabel("Quiz")
            q_badge.setStyleSheet(
                f"font-size: 11px; font-weight: 700; color: {THEME['cobalt']}; background: #DBEAFE; "
                "padding: 2px 8px; border-radius: 6px; border: none;"
            )
            top.addWidget(q_badge)

        top.addStretch()

        if is_generating:
            spinner = SpinnerWidget(size=16, color=THEME["violet"])
            top.addWidget(spinner)

        open_arrow = QLabel("Open ->")
        open_arrow.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {THEME['coral_hover']}; background: transparent; border: none;"
        )
        top.addWidget(open_arrow)

        layout.addLayout(top)

        snippet = (entry.get("transcript") or "").strip().replace("\n", " ")
        if not snippet:
            snippet = "(No speech detected)"
        elif len(snippet) > 105:
            snippet = snippet[:105] + "..."

        snippet_lbl = QLabel(snippet)
        snippet_lbl.setStyleSheet(
            f"font-size: 12px; color: {THEME['muted']}; background: transparent; border: none;"
        )
        layout.addWidget(snippet_lbl)

        takeaway = _extract_takeaway(entry.get("notes", ""))
        if takeaway:
            takeaway_lbl = QLabel(f"Takeaway: {takeaway}")
            takeaway_lbl.setStyleSheet(
                f"font-size: 11px; font-weight: 600; color: {THEME['violet']}; background: transparent; border: none;"
            )
            layout.addWidget(takeaway_lbl)

        return row

    def _filtered_entries(self) -> list:
        result = []
        for e in self._all_entries:
            if self._filter_mode == "notes" and not e.get("notes"):
                continue
            if self._filter_mode == "quiz" and not e.get("quiz"):
                continue
            if self._search_query:
                haystack = f"{_display_row_title(e, False)} {e.get('title', '')} {e.get('transcript', '')} {e.get('notes', '')}".lower()
                if self._search_query not in haystack:
                    continue
            result.append(e)
        return result

    def _render_list(self):
        visible = self._filtered_entries()
        self.list_widget.clear()
        self.count_lbl.setText(
            f"{len(visible)} of {len(self._all_entries)} recording{'s' if len(self._all_entries) != 1 else ''}"
            if self._all_entries
            else "0 recordings"
        )
        self.delete_btn.setEnabled(len(visible) > 0)

        if not visible:
            if self._all_entries:
                self.empty_title.setText("No matching conversations")
                self.empty_sub.setText("Try clearing your search or switching the filter on the left.")
            else:
                self.empty_title.setText("No saved conversations yet")
                self.empty_sub.setText(
                    "Click Record in the top-left to capture a lecture.\n"
                    "Whisper transcribes locally, and Gemini builds connected notes and quizzes."
                )
            self.list_stack.setCurrentWidget(self.empty_state)
            return

        self.list_stack.setCurrentWidget(self.list_widget)
        for entry in visible:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            widget = self._build_conversation_row(
                entry, is_generating=(entry["id"] in self._generating_ids)
            )
            item.setSizeHint(widget.sizeHint())
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, widget)

            if self._selected_id and entry["id"] == self._selected_id:
                self.list_widget.setCurrentItem(item)

    def populate(self, entries, selected_id=None, generating_ids=None):
        self._all_entries = list(entries)
        self._selected_id = selected_id
        self._generating_ids = generating_ids or set()
        self.right_panel.update_stats(self._all_entries)
        self._render_list()


class QuizCardWidget(QFrame):
    """Dedicated widget for generating and taking an interactive multiple-choice quiz."""

    def __init__(self, on_generate_quiz, parent=None):
        super().__init__(parent)
        self._quiz_data = []
        self._score = 0
        self._answered = 0

        self.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 16px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        top_bar = QHBoxLayout()
        title_lbl = QLabel("Quiz")
        title_lbl.setStyleSheet(
            f"font-size: 15px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        top_bar.addWidget(title_lbl)

        self.score_lbl = QLabel("No quiz generated yet")
        self.score_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {THEME['muted']}; border: none; background: transparent; margin-left: 10px;"
        )
        top_bar.addWidget(self.score_lbl)
        top_bar.addStretch()

        self.gen_btn = QPushButton("Generate Quiz")
        self.gen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gen_btn.setFixedHeight(34)
        self.gen_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['cobalt']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['cobalt_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.gen_btn.clicked.connect(on_generate_quiz)
        top_bar.addWidget(self.gen_btn)
        layout.addLayout(top_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch()

        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, stretch=1)

    def set_loading(self, loading: bool):
        self.gen_btn.setEnabled(not loading)
        if loading:
            self.gen_btn.setText("Generating...")
            self.score_lbl.setText("Creating questions...")
        else:
            self.gen_btn.setText("Regenerate Quiz" if self._quiz_data else "Generate Quiz")

    def _clear_cards(self):
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def load_quiz(self, quiz_data: list):
        self._quiz_data = quiz_data or []
        self._score = 0
        self._answered = 0
        self._clear_cards()

        if not self._quiz_data:
            self.score_lbl.setText("Click 'Generate Quiz' to test yourself")
            self.gen_btn.setText("Generate Quiz")
            return

        self.score_lbl.setText(f"Score: 0 / {len(self._quiz_data)}")
        self.gen_btn.setText("Regenerate Quiz")

        for idx, q in enumerate(self._quiz_data):
            card = self._build_question_card(idx + 1, q)
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)

    def _build_question_card(self, number: int, q: dict) -> QFrame:
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface_alt']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
            }}
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(7)

        q_lbl = QLabel(f"Q{number}. {q.get('question', '')}")
        q_lbl.setWordWrap(True)
        q_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {THEME['ink']}; border: none; background: transparent;"
        )
        card_layout.addWidget(q_lbl)

        options = q.get("options", [])
        correct_idx = int(q.get("answer_index", 0))
        explanation = q.get("explanation", "")
        letters = ["A", "B", "C", "D"]

        buttons = []
        exp_lbl = QLabel("")
        exp_lbl.setWordWrap(True)
        exp_lbl.setVisible(False)
        exp_lbl.setStyleSheet(
            f"font-size: 12px; color: {THEME['muted']}; background-color: {THEME['surface_warm']}; "
            "padding: 8px 10px; border-radius: 8px; border: none;"
        )

        def make_handler(chosen_idx):
            def handle_click():
                for i, btn in enumerate(buttons):
                    btn.setEnabled(False)
                    if i == correct_idx:
                        btn.setStyleSheet(f"""
                            QPushButton {{
                                text-align: left;
                                background-color: {THEME['mint_bg']};
                                color: {THEME['mint_ink']};
                                border: 1px solid {THEME['mint_bar']};
                                border-radius: 8px;
                                padding: 7px 11px;
                                font-size: 12px;
                                font-weight: 700;
                            }}
                        """)
                    elif i == chosen_idx:
                        btn.setStyleSheet(f"""
                            QPushButton {{
                                text-align: left;
                                background-color: #FFE4EA;
                                color: {THEME['coral_hover']};
                                border: 1px solid {THEME['coral']};
                                border-radius: 8px;
                                padding: 7px 11px;
                                font-size: 12px;
                                font-weight: 700;
                            }}
                        """)

                self._answered += 1
                if chosen_idx == correct_idx:
                    self._score += 1
                self.score_lbl.setText(
                    f"Score: {self._score} / {len(self._quiz_data)}  ({self._answered} answered)"
                )

                prefix = "Correct: " if chosen_idx == correct_idx else "Incorrect: "
                exp_lbl.setText(f"{prefix}{explanation}")
                exp_lbl.setVisible(True)

            return handle_click

        for i, opt in enumerate(options[:4]):
            btn = QPushButton(f"{letters[i]}.  {opt}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(f"""
                QPushButton {{
                    text-align: left;
                    background-color: {THEME['surface']};
                    color: {THEME['ink']};
                    border: 1px solid {THEME['border']};
                    border-radius: 8px;
                    padding: 7px 11px;
                    font-size: 12px;
                }}
                QPushButton:hover {{
                    background-color: {THEME['surface_warm']};
                    border-color: {THEME['violet']};
                }}
            """)
            btn.clicked.connect(make_handler(i))
            buttons.append(btn)
            card_layout.addWidget(btn)

        card_layout.addWidget(exp_lbl)
        return card

    def to_plain_text(self) -> str:
        if not self._quiz_data:
            return ""
        letters = ["A", "B", "C", "D"]
        lines = []
        for idx, q in enumerate(self._quiz_data, 1):
            lines.append(f"Q{idx}. {q.get('question', '')}")
            for i, opt in enumerate(q.get("options", [])[:4]):
                lines.append(f"   {letters[i]}. {opt}")
            ans = int(q.get("answer_index", 0))
            ans_letter = letters[ans] if 0 <= ans < 4 else "A"
            lines.append(f"   Answer: {ans_letter} - {q.get('explanation', '')}\n")
        return "\n".join(lines).strip()


class ConversationDetailPage(QWidget):
    """Detail view for a single conversation: Summary / AI notes / Transcript tabs + separate Quiz widget."""

    def __init__(
        self,
        on_back,
        on_play,
        on_stop_play,
        on_generate_quiz,
        on_copy,
        on_export,
        parent=None,
    ):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 18)
        layout.setSpacing(14)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(10)

        back_btn = QPushButton("Back to Conversations")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setFixedHeight(34)
        back_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['surface']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 10px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: {THEME['surface_alt']}; }}
        """)
        back_btn.clicked.connect(on_back)
        nav_row.addWidget(back_btn)

        self.title_lbl = QLabel("Conversation")
        self.title_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 800; color: {THEME['ink']}; margin-left: 6px;"
        )
        nav_row.addWidget(self.title_lbl)

        self.meta_lbl = QLabel("")
        self.meta_lbl.setStyleSheet(f"font-size: 12px; color: {THEME['muted']};")
        nav_row.addWidget(self.meta_lbl)

        nav_row.addStretch()

        self.play_btn = QPushButton("Play Audio")
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFixedHeight(34)
        self.play_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['amber']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['amber_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.play_btn.clicked.connect(on_play)
        nav_row.addWidget(self.play_btn)

        self.stop_play_btn = QPushButton("Stop Audio")
        self.stop_play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_play_btn.setFixedHeight(34)
        self.stop_play_btn.setEnabled(False)
        self.stop_play_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['coral']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['coral_hover']}; }}
            QPushButton:disabled {{ background-color: {THEME['pill_bg']}; color: {THEME['muted']}; }}
        """)
        self.stop_play_btn.clicked.connect(on_stop_play)
        nav_row.addWidget(self.stop_play_btn)

        layout.addLayout(nav_row)

        tab_bar_card = QFrame()
        tab_bar_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 14px;
            }}
        """)
        tab_bar_layout = QHBoxLayout(tab_bar_card)
        tab_bar_layout.setContentsMargins(16, 8, 16, 8)
        tab_bar_layout.setSpacing(24)

        self.summary_tab_btn = QPushButton("Summary")
        self.notes_tab_btn = QPushButton("AI notes")
        self.transcript_tab_btn = QPushButton("Transcript")

        for btn in (self.summary_tab_btn, self.notes_tab_btn, self.transcript_tab_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFlat(True)

        self.summary_tab_btn.clicked.connect(lambda: self.set_view_mode("summary"))
        self.notes_tab_btn.clicked.connect(lambda: self.set_view_mode("notes"))
        self.transcript_tab_btn.clicked.connect(lambda: self.set_view_mode("transcript"))

        tab_bar_layout.addWidget(self.summary_tab_btn)
        tab_bar_layout.addWidget(self.notes_tab_btn)
        tab_bar_layout.addWidget(self.transcript_tab_btn)
        tab_bar_layout.addStretch()

        layout.addWidget(tab_bar_card)

        split_row = QHBoxLayout()
        split_row.setSpacing(14)

        self.primary_card = QFrame()
        self.primary_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['surface']};
                border: 1px solid {THEME['border']};
                border-radius: 16px;
            }}
        """)
        primary_layout = QVBoxLayout(self.primary_card)
        primary_layout.setContentsMargins(16, 14, 16, 14)
        primary_layout.setSpacing(10)

        self.section_heading = QLabel("Summary")
        self.section_heading.setStyleSheet(
            f"font-size: 15px; font-weight: 800; color: {THEME['ink']}; border: none; background: transparent;"
        )
        primary_layout.addWidget(self.section_heading)

        self.primary_box = QTextEdit()
        self.primary_box.setReadOnly(True)
        self.primary_box.setStyleSheet(f"""
            QTextEdit {{
                background-color: {THEME['surface_alt']};
                color: {THEME['ink']};
                border: 1px solid {THEME['border']};
                border-radius: 12px;
                padding: 14px;
                font-size: 14px;
            }}
        """)
        self.primary_box.document().setDefaultStyleSheet(f"""
            h1, h2, h3 {{
                color: {THEME['violet']};
                margin-top: 12px;
                margin-bottom: 6px;
            }}
            p {{
                margin-top: 4px;
                margin-bottom: 8px;
                line-height: 145%;
            }}
            li {{
                margin-bottom: 5px;
            }}
            hr {{
                border: none;
                border-top: 1px solid {THEME['border']};
                margin: 12px 0;
            }}
        """)
        primary_layout.addWidget(self.primary_box, stretch=1)

        footer_btns = QHBoxLayout()
        copy_btn = QPushButton("Copy")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setFixedHeight(34)
        copy_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['violet']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['violet_hover']}; }}
        """)
        copy_btn.clicked.connect(on_copy)
        footer_btns.addWidget(copy_btn)

        export_btn = QPushButton("Export TXT")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.setFixedHeight(34)
        export_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME['indigo']};
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {THEME['indigo_hover']}; }}
        """)
        export_btn.clicked.connect(on_export)
        footer_btns.addWidget(export_btn)
        footer_btns.addStretch()

        primary_layout.addLayout(footer_btns)

        self.quiz_card = QuizCardWidget(on_generate_quiz=on_generate_quiz)
        self.quiz_card.setMinimumWidth(340)
        self.quiz_card.setMaximumWidth(420)

        split_row.addWidget(self.primary_card, stretch=3)
        split_row.addWidget(self.quiz_card, stretch=2)
        layout.addLayout(split_row, stretch=1)

        self._mode = "summary"
        self._notes_text = ""
        self._transcript_text = ""
        self.set_view_mode("summary")

    def _extract_summary(self, notes_md: str) -> str:
        if not notes_md:
            return ""
        marker = "### The Big Picture"
        if marker in notes_md:
            after = notes_md.split(marker, 1)[1]
            if "### Connected Breakdown" in after:
                after = after.split("### Connected Breakdown", 1)[0]
            return f"{marker}\n{after.strip()}"
        return notes_md

    def set_conversation_data(
        self, title: str, duration: str, transcript: str, notes: str, quiz: list, audio_exists: bool
    ):
        self.title_lbl.setText(title)
        self.meta_lbl.setText(f"|  {duration}")
        self._transcript_text = transcript or "No speech detected."
        self._notes_text = notes or ""
        self.play_btn.setEnabled(audio_exists)
        self.quiz_card.load_quiz(quiz or [])
        self._render_primary_box()

    def set_notes(self, notes: str):
        self._notes_text = notes or ""
        self._render_primary_box()

    def set_quiz(self, quiz: list):
        self.quiz_card.load_quiz(quiz or [])

    def set_quiz_loading(self, loading: bool):
        self.quiz_card.set_loading(loading)

    def set_play_enabled(self, enabled: bool):
        self.play_btn.setEnabled(enabled)

    def set_stop_play_enabled(self, enabled: bool):
        self.stop_play_btn.setEnabled(enabled)

    def set_view_mode(self, mode: str):
        self._mode = mode

        active_style = (
            f"font-size: 16px; font-weight: 800; color: {THEME['violet']}; "
            "border: none; background: transparent; padding: 4px 2px;"
        )
        inactive_style = (
            f"font-size: 16px; font-weight: 600; color: {THEME['muted']}; "
            "border: none; background: transparent; padding: 4px 2px;"
        )

        self.summary_tab_btn.setStyleSheet(active_style if mode == "summary" else inactive_style)
        self.notes_tab_btn.setStyleSheet(active_style if mode == "notes" else inactive_style)
        self.transcript_tab_btn.setStyleSheet(active_style if mode == "transcript" else inactive_style)

        if mode == "summary":
            self.section_heading.setText("Summary")
        elif mode == "notes":
            self.section_heading.setText("AI Notes")
        else:
            self.section_heading.setText("Full Transcript")

        self._render_primary_box()

    def _render_primary_box(self):
        if self._mode == "summary":
            summary_md = self._extract_summary(self._notes_text)
            if summary_md:
                self.primary_box.setMarkdown(summary_md)
            else:
                self.primary_box.setPlainText("Summary will appear once AI notes finish generating.")
        elif self._mode == "notes":
            if self._notes_text:
                self.primary_box.setMarkdown(self._notes_text)
            else:
                self.primary_box.setPlainText("AI notes are generating or not yet available.")
        else:
            self.primary_box.setPlainText(self._transcript_text)

    def get_active_text(self) -> str:
        return self.primary_box.toPlainText().strip()

    def export_prefix(self) -> str:
        return self._mode