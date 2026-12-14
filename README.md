# WaveScribe

WaveScribe is an AI-powered audio recorder, local transcriber, and study assistant built with Python. It captures lectures or voice notes, transcribes them locally using Faster-Whisper, and uses the Google Gemini API to generate structured study notes, summaries, flashcards, interactive quizzes, and a transcript-grounded Q&A chatbot.

WaveScribe includes both a **FastAPI web application** (with multi-user authentication) and a **PyQt6 desktop application**.

---

## Features

- **Local Audio Transcription:** Uses `faster-whisper` (`base` model, CPU `int8`) to transcribe recordings locally without sending audio files to external transcription APIs.
- **Flexible Audio Capture:**
  - **Web App:** Record directly in the browser with pause/resume, live waveform visualization, or upload existing audio files (`.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg`, `.aac`, `.flac`).
  - **Desktop App:** Record from your system microphone via `sounddevice` with an input level monitor and real-time waveform.
- **Structured AI Study Notes & Summaries:** Synthesizes transcripts into a big-picture summary, connected concept breakdowns, and cause-and-effect takeaways. Automatically skips AI generation for recordings under 10 seconds.
- **Interactive Flashcards & Quizzes:** Generates flip-card study decks and multiple-choice quizzes with instant scoring and explanations.
- **Transcript Q&A Chatbot:** Ask questions scoped to a single recording or across all saved transcripts, grounded strictly in your recorded content.
- **Automatic Model Routing & Quota Fallback:** Routes tasks across Gemini models (`gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`) and automatically falls back when rate limits or server overloads occur.
- **Multi-User Auth (Web):** Session-based sign-up, login, and per-user recording isolation with PBKDF2-SHA256 password hashing.
- **Export Options:** Copy to clipboard or export as plain text (`.txt`), full Markdown study sheets (`.md`), or JSON study bundles (`.json`).

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Speech-to-Text** | `faster-whisper` (CTranslate2) |
| **AI Generation** | Google Gemini API (`google-genai`) |
| **Web Backend** | FastAPI, Uvicorn, Starlette Sessions, Pydantic |
| **Web Frontend** | Vanilla HTML/CSS/JS, `marked.js`, `DOMPurify` |
| **Desktop App** | PyQt6, `sounddevice`, `numpy` |
| **Storage** | Local JSON (`outputs/history.json`, `outputs/users.json`) & audio files |

---

## Project Structure

```text
WaveScribe/
├── server.py          # FastAPI web server, auth, and REST API endpoints
├── static/
│   └── index.html     # Web application frontend
├── Main.py            # PyQt6 desktop application entry point
├── ui_widgets.py      # Desktop UI components and pages
├── ai_notes.py        # Gemini API client, prompts, and quota fallback logic
├── transcriber.py     # Faster-Whisper transcription wrapper
├── audio_engine.py    # Microphone recording and WAV playback (desktop)
├── storage.py         # JSON persistence for recordings, notes, quizzes, and flashcards
├── config.py          # Paths, model settings, and UI palette constants
├── .env               # Local environment variables (not tracked by Git)
└── outputs/           # Saved audio recordings and JSON data (not tracked by Git)
```

---

## Setup & Installation

### 1. Clone the repository

```bash
git clone [https://github.com/varund-bit/Wavescribe.git](https://github.com/varund-bit/Wavescribe.git)
cd Wavescribe
```

### 2. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the required packages:

```bash
pip install fastapi uvicorn python-multipart itsdangerous pydantic python-dotenv google-genai faster-whisper mutagen
```

If you also want to run the **PyQt6 desktop app**, install:

```bash
pip install PyQt6 sounddevice numpy
```

### 3. Configure environment variables

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_gemini_api_key_here

# Optional web server authentication & session settings
WAVESCRIBE_USER=admin
WAVESCRIBE_PASSWORD=your_secure_password
WAVESCRIBE_SESSION_SECRET=a_long_random_secret_string
HTTPS_ONLY=false
```

> **Note:** If `WAVESCRIBE_USER` and `WAVESCRIBE_PASSWORD` are not set, the web server defaults to `admin` / `wavescribe123` for local development.

---

## Running the App

### Web Application

Start the FastAPI server:

```bash
python3 -m uvicorn server:app --reload
```

Open `http://localhost:8000` in your browser.

### Desktop Application

```bash
python3 Main.py
```

---

## API Overview (Web Server)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/auth/session` | Check current login session |
| `POST` | `/api/auth/register` | Create a new user account |
| `POST` | `/api/auth/login` | Log in with username and password |
| `POST` | `/api/auth/logout` | Clear current session |
| `POST` | `/api/recordings` | Upload and transcribe an audio recording |
| `GET` | `/api/recordings` | List all recordings for the logged-in user |
| `GET` | `/api/recordings/{id}` | Fetch a single recording's details |
| `PATCH` | `/api/recordings/{id}` | Rename a recording |
| `DELETE` | `/api/recordings/{id}` | Delete a recording and its audio file |
| `GET` | `/api/recordings/{id}/audio` | Stream the saved audio file |
| `POST` | `/api/recordings/{id}/notes` | Generate or regenerate AI study notes |
| `POST` | `/api/recordings/{id}/flashcards` | Generate study flashcards |
| `POST` | `/api/recordings/{id}/quiz` | Generate a multiple-choice quiz |
| `POST` | `/api/chat` | Ask questions across one or all transcripts |
