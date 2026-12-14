WaveScribeWaveScribe is an AI-powered audio recorder, local transcriber, and study assistant built with Python. It captures lectures or voice notes, transcribes them locally using Faster-Whisper, and uses the Google Gemini API to generate structured study notes, summaries, flashcards, interactive quizzes, and a transcript-grounded Q&A chatbot.WaveScribe includes both a FastAPI web application (with multi-user authentication) and a PyQt6 desktop application.FeaturesLocal Audio Transcription: Uses faster-whisper (base model, CPU int8) to transcribe recordings locally without sending audio files to external transcription APIs.Flexible Audio Capture:Web App: Record directly in the browser with pause/resume, live waveform visualization, or upload existing audio files (.mp3, .wav, .m4a, .webm, .ogg, .aac, .flac).Desktop App: Record from your system microphone via sounddevice with an input level monitor and real-time waveform.Structured AI Study Notes & Summaries: Synthesizes transcripts into a big-picture summary, connected concept breakdowns, and cause-and-effect takeaways. Automatically skips AI generation for recordings under 10 seconds.Interactive Flashcards & Quizzes: Generates flip-card study decks and multiple-choice quizzes with instant scoring and explanations.Transcript Q&A Chatbot: Ask questions scoped to a single recording or across all saved transcripts, grounded strictly in your recorded content.Automatic Model Routing & Quota Fallback: Routes tasks across Gemini models (gemini-3.8-flash, gemini-3.6-flash, gemini-3.5-flash-lite, gemini-3.1-flash-lite) and automatically falls back when rate limits or server overloads occur.Multi-User Auth (Web): Session-based sign-up, login, and per-user recording isolation with PBKDF2-SHA256 password hashing.Export Options: Copy to clipboard or export as plain text (.txt), full Markdown study sheets (.md), or JSON study bundles (.json).Tech StackLayerTechnologiesSpeech-to-Textfaster-whisper (CTranslate2)AI GenerationGoogle Gemini API (google-genai)Web BackendFastAPI, Uvicorn, Starlette Sessions, PydanticWeb FrontendVanilla HTML/CSS/JS, marked.js, DOMPurifyDesktop AppPyQt6, sounddevice, numpyStorageLocal JSON (outputs/history.json, outputs/users.json) & audio filesProject StructureWaveScribe/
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
Setup & Installation1. Clone the repositorygit clone https://github.com/varund-bit/Wavescribe.git
cd Wavescribe
2. Create a virtual environment and install dependenciespython3 -m venv .venv
source .venv/bin/activate
Install the required packages:pip install fastapi uvicorn python-multipart itsdangerous pydantic python-dotenv google-genai faster-whisper mutagen
If you also want to run the PyQt6 desktop app, install:pip install PyQt6 sounddevice numpy
3. Configure environment variablesCreate a .env file in the project root:GEMINI_API_KEY=your_gemini_api_key_here

# Optional web server authentication & session settings
WAVESCRIBE_USER=admin
WAVESCRIBE_PASSWORD=your_secure_password
WAVESCRIBE_SESSION_SECRET=a_long_random_secret_string
HTTPS_ONLY=false
If WAVESCRIBE_USER and WAVESCRIBE_PASSWORD are not set, the web server defaults to admin / wavescribe123 for local development.Running the AppWeb ApplicationStart the FastAPI server:python3 -m uvicorn server:app --reload
Open http://localhost:8000 in your browser.Desktop Applicationpython3 Main.py
API Overview (Web Server)MethodEndpointDescriptionGET/api/auth/sessionCheck current login sessionPOST/api/auth/registerCreate a new user accountPOST/api/auth/loginLog in with username and passwordPOST/api/auth/logoutClear current sessionPOST/api/recordingsUpload and transcribe an audio recordingGET/api/recordingsList all recordings for the logged-in userGET/api/recordings/{id}Fetch a single recording's detailsPATCH/api/recordings/{id}Rename a recordingDELETE/api/recordings/{id}Delete a recording and its audio fileGET/api/recordings/{id}/audioStream the saved audio filePOST/api/recordings/{id}/notesGenerate or regenerate AI study notesPOST/api/recordings/{id}/flashcardsGenerate study flashcardsPOST/api/recordings/{id}/quizGenerate a multiple-choice quizPOST/api/chatAsk questions across one or all transcripts
