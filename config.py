import os

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
RECORDINGS_DIR = os.path.join(OUTPUT_DIR, "recordings")
HISTORY_FILE = os.path.join(OUTPUT_DIR, "history.json")

# Audio & AI Settings
SAMPLE_RATE = 48000
CHANNELS = 1
WHISPER_MODEL_SIZE = "base"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"
GEMINI_MODEL = "gemini-3.8-flash"

# UI Palette
COLORS = {
    "bg": "#F6F8FC",
    "card": "#FFFFFF",
    "border": "#E6E9F0",
    "text_main": "#1E2229",
    "text_muted": "#6C7381",
    "coral": "#FF5252",
    "coral_soft": "#FF756B",
    "coral_hover": "#E64545",
    "orange": "#FF9100",
    "purple": "#7B2CBF",
    "purple_hover": "#6522A0",
    "blue": "#2563EB",
    "blue_hover": "#1D4ED8",
    "cyan": "#00F2FE",
    "yellow": "#FFD56B",
    "green": "#00C853",
    "green_dark": "#008037",
    "green_bg": "#E8F8EF",
    "navy": "#1A1F2E",
    "navy_hover": "#2B3247",
    "pill_bg": "#F0F3F8",
}