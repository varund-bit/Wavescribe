import hashlib
import hmac
import json
import os
import re
import secrets
import threading
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from config import BASE_DIR, OUTPUT_DIR, WHISPER_MODEL_SIZE, WHISPER_DEVICE, GEMINI_MODEL
from storage import HistoryStorage
from transcriber import Transcriber
from ai_notes import AINoteGenerator

MIN_AI_DURATION_SECONDS = 10

transcriber = Transcriber()
storage = HistoryStorage()
ai = AINoteGenerator()
whisper_lock = threading.Lock()  # one transcription at a time
users_lock = threading.Lock()
USERS_FILE = os.path.join(OUTPUT_DIR, "users.json")

SESSION_SECRET = (
    os.environ.get("WAVESCRIBE_SESSION_SECRET")
    or os.environ.get("SECRET_KEY")
    or secrets.token_hex(32)
)
AUTH_USERNAME = (os.environ.get("WAVESCRIBE_USER") or "admin").strip()
AUTH_PASSWORD_PLAIN = os.environ.get("WAVESCRIBE_PASSWORD")
AUTH_PASSWORD_HASH = (os.environ.get("WAVESCRIBE_PASSWORD_HASH") or "").strip()


def _hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    iterations = 260_000
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
            iterations = int(parts[1])
            salt = bytes.fromhex(parts[2])
            expected_hex = parts[3]
            computed_hex = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), salt, iterations
            ).hex()
            return hmac.compare_digest(computed_hex, expected_hex)
        if len(parts) == 3 and parts[0] == "scrypt" and hasattr(hashlib, "scrypt"):
            salt = bytes.fromhex(parts[1])
            expected_hex = parts[2]
            computed_hex = hashlib.scrypt(
                password.encode("utf-8"), salt=salt, n=16384, r=8, p=1
            ).hex()
            return hmac.compare_digest(computed_hex, expected_hex)
        return False
    except Exception:
        return False


if AUTH_PASSWORD_HASH:
    _ACTIVE_PASSWORD_HASH = AUTH_PASSWORD_HASH
elif AUTH_PASSWORD_PLAIN:
    _ACTIVE_PASSWORD_HASH = _hash_password(AUTH_PASSWORD_PLAIN)
else:
    _ACTIVE_PASSWORD_HASH = _hash_password("wavescribe123")
    print(
        f"[auth] Using default dev credentials user={AUTH_USERNAME!r}, "
        "pass='wavescribe123'. Set WAVESCRIBE_USER and WAVESCRIBE_PASSWORD in .env for production."
    )


def _load_users() -> Dict[str, str]:
    if not os.path.exists(USERS_FILE):
        return {}
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _save_users(users: Dict[str, str]):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2, ensure_ascii=False)


def _lookup_password_hash(username: str) -> Optional[str]:
    if hmac.compare_digest(username, AUTH_USERNAME):
        return _ACTIVE_PASSWORD_HASH
    with users_lock:
        users = _load_users()
    for stored_user, pw_hash in users.items():
        if hmac.compare_digest(username, stored_user):
            return pw_hash
    return None


def _update_flashcards_in_storage(entry_id: str, flashcards: List[Dict], user: str):
    storage.update_flashcards(entry_id, flashcards, owner=user)


def require_auth(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return str(user)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Loading Whisper model...")
    transcriber.load_model()
    print("Whisper ready.")
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="wavescribe_session",
    same_site="lax",
    https_only=os.environ.get("HTTPS_ONLY", "").lower() in ("1", "true", "yes"),
    max_age=60 * 60 * 24 * 7,
)


def extract_topic_title(notes_md: str) -> str:
    for line in (notes_md or "").splitlines():
        m = re.match(r"^(?:#+\s*)?Topic\s*:\s*(.+)$", line.strip(), flags=re.IGNORECASE)
        if m:
            t = re.sub(r"^\[(.+)\]$", r"\1", m.group(1).strip())
            t = re.sub(r"\*\*(.*?)\*\*", r"\1", t)
            return re.sub(r"(?<!\*)\*(?!\*)", "", t).strip()
    return ""


def _probe_duration_seconds(path: str) -> int:
    try:
        from mutagen import File as MutagenFile  # type: ignore

        audio = MutagenFile(path)
        if audio and getattr(audio, "info", None) and getattr(audio.info, "length", 0):
            return max(0, int(round(float(audio.info.length))))
    except Exception:
        pass
    return 0


def _duration_seconds(duration_str: Optional[str]) -> int:
    try:
        parts = [int(p) for p in str(duration_str or "00:00").split(":")]
        if len(parts) == 2:
            return max(0, parts[0] * 60 + parts[1])
        if len(parts) == 3:
            return max(0, parts[0] * 3600 + parts[1] * 60 + parts[2])
    except ValueError:
        pass
    return 0


def _require_min_ai_duration(entry: dict):
    sec = _duration_seconds(entry.get("duration"))
    if sec < MIN_AI_DURATION_SECONDS:
        raise HTTPException(
            status_code=400,
            detail=f"Recording must be at least {MIN_AI_DURATION_SECONDS} seconds long to generate AI notes, flashcards, or quiz.",
        )


def _generate_flashcards_from_transcript(
    transcript: str, num_cards: int = 6
) -> List[Dict[str, str]]:
    if not transcript or transcript == "No speech detected.":
        raise RuntimeError("No transcript text available to create flashcards.")

    if hasattr(ai, "generate_flashcards"):
        cards = ai.generate_flashcards(transcript, num_cards)
        if isinstance(cards, list) and cards:
            return cards

    prompt = f"""Create {num_cards} concise study flashcards from this lecture transcript.
Focus on key concepts, definitions, mechanisms, and cause-and-effect connections.
Return ONLY a valid JSON array with this exact structure:
[
  {{
    "front": "Term, question, or concept prompt",
    "back": "Clear, concise answer or explanation"
  }}
]

Transcript:
\"\"\"
{transcript}
\"\"\"
"""
    raw = ai._call_with_retry(prompt, task="quiz", json_mode=True)
    if raw.startswith("```"):
        raw = raw.strip("`").replace("json", "", 1).strip()
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        raise RuntimeError("AI returned an invalid flashcard format.")
    cleaned: List[Dict[str, str]] = []
    for item in data:
        if isinstance(item, dict):
            front = str(item.get("front") or "").strip()
            back = str(item.get("back") or "").strip()
            if front and back:
                cleaned.append({"front": front, "back": back})
    if not cleaned:
        raise RuntimeError("AI returned empty flashcards.")
    return cleaned


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str


class RenameRequest(BaseModel):
    title: str


# ---------- Auth ----------

@app.get("/api/auth/session")
def auth_session(request: Request):
    user = request.session.get("user")
    return {"authenticated": bool(user), "username": user}


@app.post("/api/auth/register")
def register(req: RegisterRequest, request: Request):
    username = (req.username or "").strip()
    password = req.password or ""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-32 characters (letters, numbers, _, ., or -).",
        )
    if len(password) < 6:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 6 characters.",
        )

    with users_lock:
        users = _load_users()
        reserved_names = [AUTH_USERNAME] + list(users.keys())
        if any(name.lower() == username.lower() for name in reserved_names):
            raise HTTPException(status_code=409, detail="That username is already taken.")
        users[username] = _hash_password(password)
        _save_users(users)

    request.session["user"] = username
    return {"ok": True, "username": username}


@app.post("/api/auth/login")
def login(req: LoginRequest, request: Request):
    username = (req.username or "").strip()
    password = req.password or ""
    stored_hash = _lookup_password_hash(username)
    if not stored_hash or not _verify_password(password, stored_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    request.session["user"] = username
    return {"ok": True, "username": username}


@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/info")
def info(_user: str = Depends(require_auth)):
    return {
        "whisper_model": WHISPER_MODEL_SIZE,
        "whisper_device": WHISPER_DEVICE.upper(),
        "gemini_model": GEMINI_MODEL,
    }


def _has_custom_title(entry: dict) -> bool:
    return bool(entry.get("custom_title"))


def _set_title(entry_id: str, title: str, user: str, custom: bool = False):
    entry = storage.get_by_id(entry_id, owner=user)
    if entry:
        clean = (title or "").strip()
        if clean:
            entry["title"] = clean
            if custom:
                entry["custom_title"] = True
            storage._save()


def _get_or_404(entry_id: str, user: str) -> dict:
    entry = storage.get_by_id(entry_id, owner=user)
    if not entry:
        raise HTTPException(404, "Recording not found.")
    return entry


# ---------- Recordings ----------

@app.post("/api/recordings")
def upload_recording(
    file: UploadFile = File(...),
    duration: int = Form(0),
    user: str = Depends(require_auth),
):
    ext = os.path.splitext(file.filename or "")[1] or ".webm"
    path = os.path.splitext(storage.new_recording_path())[0] + ext
    with open(path, "wb") as f:
        f.write(file.file.read())

    resolved_duration = duration if duration and duration > 0 else _probe_duration_seconds(path)

    try:
        with whisper_lock:
            text = transcriber.transcribe(path)
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(500, f"Transcription failed: {type(e).__name__}: {e}")

    print(f"[upload] saved {path} ({os.path.getsize(path)} bytes) -> transcript: {text[:80]!r}")
    text = text or "No speech detected."
    entry = storage.add_entry(path, text, resolved_duration, owner=user)

    try:
        if _duration_seconds(entry.get("duration")) >= MIN_AI_DURATION_SECONDS:
            title = ai.generate_title(text)
            if title and title != "Untitled Recording" and not _has_custom_title(entry):
                _set_title(entry["id"], title, user=user, custom=False)
                entry["title"] = title
    except Exception as e:
        print(f"Title generation skipped: {e}")

    return entry


@app.get("/api/recordings")
def list_recordings(user: str = Depends(require_auth)):
    return storage.get_all(owner=user)


@app.get("/api/recordings/{entry_id}")
def get_recording(entry_id: str, user: str = Depends(require_auth)):
    return _get_or_404(entry_id, user)


@app.patch("/api/recordings/{entry_id}")
def rename_recording(entry_id: str, req: RenameRequest, user: str = Depends(require_auth)):
    _get_or_404(entry_id, user)
    cleaned = (req.title or "").strip()
    if not cleaned:
        raise HTTPException(400, "Title cannot be empty.")
    _set_title(entry_id, cleaned[:120], user=user, custom=True)
    return _get_or_404(entry_id, user)


@app.delete("/api/recordings/{entry_id}")
def delete_recording(entry_id: str, user: str = Depends(require_auth)):
    _get_or_404(entry_id, user)
    storage.delete_entry(entry_id, owner=user)
    return {"ok": True}


@app.get("/api/recordings/{entry_id}/audio")
def get_audio(entry_id: str, user: str = Depends(require_auth)):
    entry = _get_or_404(entry_id, user)
    path = entry.get("audio_path", "")
    if not path or not os.path.exists(path):
        raise HTTPException(404, "Audio file missing.")
    return FileResponse(path)


# ---------- AI features ----------

@app.post("/api/recordings/{entry_id}/notes")
def make_notes(entry_id: str, user: str = Depends(require_auth)):
    entry = _get_or_404(entry_id, user)
    _require_min_ai_duration(entry)
    try:
        notes = ai.generate_notes(entry["transcript"])
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    storage.update_notes(entry_id, notes, owner=user)
    topic = extract_topic_title(notes)
    if topic and not _has_custom_title(entry):
        _set_title(entry_id, topic, user=user, custom=False)
    refreshed = _get_or_404(entry_id, user)
    return {"notes": notes, "title": refreshed["title"], "model": ai.last_model_used}


@app.post("/api/recordings/{entry_id}/flashcards")
def make_flashcards(entry_id: str, num_cards: int = 6, user: str = Depends(require_auth)):
    entry = _get_or_404(entry_id, user)
    _require_min_ai_duration(entry)
    try:
        flashcards = _generate_flashcards_from_transcript(entry["transcript"], num_cards)
    except Exception as e:
        raise HTTPException(500, str(e))
    _update_flashcards_in_storage(entry_id, flashcards, user=user)
    return {"flashcards": flashcards, "model": ai.last_model_used}


@app.post("/api/recordings/{entry_id}/quiz")
def make_quiz(entry_id: str, num_questions: int = 5, user: str = Depends(require_auth)):
    entry = _get_or_404(entry_id, user)
    _require_min_ai_duration(entry)
    try:
        quiz = ai.generate_quiz(entry["transcript"], num_questions)
    except Exception as e:
        raise HTTPException(500, str(e))
    storage.update_quiz(entry_id, quiz, owner=user)
    return {"quiz": quiz, "model": ai.last_model_used}


class ChatRequest(BaseModel):
    question: str
    scope: str = "all"            # "all" or "selected"
    entry_id: Optional[str] = None


@app.post("/api/chat")
def chat(req: ChatRequest, user: str = Depends(require_auth)):
    try:
        answer = ai.ask_transcripts(
            req.question,
            storage.get_all(owner=user),
            scope_mode=req.scope,
            target_entry_id=req.entry_id,
        )
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    return {"answer": answer}


# Frontend (must be mounted last)
app.mount(
    "/",
    StaticFiles(directory=os.path.join(BASE_DIR, "static"), html=True),
    name="static",
)