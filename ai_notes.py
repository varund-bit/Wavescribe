import json
import os
import re
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError

from config import BASE_DIR, GEMINI_MODEL

ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(dotenv_path=ENV_PATH)

TASK_MODEL_CHAINS = {
    "notes": [
        GEMINI_MODEL,
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ],
    "title": [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        GEMINI_MODEL,
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ],
    "quiz": [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        GEMINI_MODEL,
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ],
    "chat": [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        GEMINI_MODEL,
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ],
}


class AINoteGenerator:
    def __init__(self):
        self._client = None
        self._exhausted_models = set()
        self.last_model_used = None

    def _get_client(self):
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError(
                f"GEMINI_API_KEY not found. Expected a .env file at: {ENV_PATH}"
            )
        if self._client is None:
            self._client = genai.Client(api_key=api_key)
        return self._client

    @staticmethod
    def _is_quota_error(exc: Exception) -> bool:
        msg = str(exc).upper()
        code = getattr(exc, "code", None)
        return code == 429 or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg

    def _models_for_task(self, task: str) -> list:
        raw_chain = TASK_MODEL_CHAINS.get(task, [GEMINI_MODEL, "gemini-3.5-flash-lite"])
        ordered = []
        for m in raw_chain:
            if m and m not in ordered:
                ordered.append(m)

        available = [m for m in ordered if m not in self._exhausted_models]
        return available if available else ordered

    def _call_with_retry(self, prompt: str, task: str = "notes", json_mode: bool = False) -> str:
        client = self._get_client()
        config = (
            types.GenerateContentConfig(response_mime_type="application/json")
            if json_mode
            else None
        )

        candidates = self._models_for_task(task)
        last_error = None

        for model_name in candidates:
            max_retries = 2
            for attempt in range(max_retries):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config,
                    )
                    self.last_model_used = model_name
                    return (response.text or "").strip()
                except APIError as e:
                    last_error = e
                    if self._is_quota_error(e):
                        self._exhausted_models.add(model_name)
                        break
                    if e.code == 503 and attempt < max_retries - 1:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    break
                except Exception as e:
                    last_error = e
                    if self._is_quota_error(e):
                        self._exhausted_models.add(model_name)
                    break

        if last_error is not None and self._is_quota_error(last_error):
            raise RuntimeError(
                "Daily Gemini API quota exhausted across available fallback models. "
                "Try again after quota reset or switch models in AI Studio."
            )
        if isinstance(last_error, APIError) and last_error.code == 503:
            raise RuntimeError("Gemini servers are currently overloaded (503). Please try again.")
        raise RuntimeError(str(last_error) if last_error else "Gemini request failed.")

    @staticmethod
    def _normalize_notes_markdown(raw_notes: str, transcript: str) -> str:
        text = (raw_notes or "").strip()
        if not text:
            raise RuntimeError("AI returned empty study notes.")

        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        text = re.sub(
            r"^#{1,4}\s*(Topic\s*:)",
            r"### \1",
            text,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        text = re.sub(
            r"^#{1,4}\s*(The Big Picture)\b",
            r"### \1",
            text,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        text = re.sub(
            r"^#{1,4}\s*(Connected Breakdown)\b",
            r"### \1",
            text,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        text = re.sub(
            r"^#{1,4}\s*(How It All Works Together)\b",
            r"### \1",
            text,
            flags=re.IGNORECASE | re.MULTILINE,
        )

        if "### The Big Picture" not in text:
            first_para = text.split("\n\n", 1)[0].strip()
            summary_seed = (
                first_para[:400]
                if first_para
                else "Key concepts and takeaways from the lecture."
            )
            text = (
                f"### The Big Picture\n- {summary_seed}\n\n"
                f"### Connected Breakdown\n{text}"
            )

        clean_t = re.sub(r"\s+", " ", (transcript or "").strip())
        clean_n = re.sub(r"\s+", " ", text.strip())
        if (
            clean_t
            and len(clean_t) > 60
            and clean_t in clean_n
            and "### Connected Breakdown" not in raw_notes
        ):
            raise RuntimeError("AI returned raw transcript instead of structured study notes.")

        return text

    def generate_title(self, transcript: str) -> str:
        if not transcript or transcript == "No speech detected.":
            return "Untitled Recording"

        prompt = f"""Create a concise, specific title (3 to 6 words) for this audio transcript.
Rules:
- Output ONLY the title text.
- No quotes, no markdown, no prefixes like "Title:", and no emojis.
- Capture the main topic or event clearly.

Transcript:
\"\"\"
{transcript[:6000]}
\"\"\"
"""
        raw = self._call_with_retry(prompt, task="title", json_mode=False)
        cleaned = re.sub(r'^["\'`#*\s]+|["\'`#*\s]+$', "", raw.splitlines()[0] if raw else "")
        cleaned = re.sub(r"^(Title|Topic)\s*:\s*", "", cleaned, flags=re.IGNORECASE).strip()
        return cleaned[:70] if cleaned else "Untitled Recording"

    def generate_notes(self, transcript: str) -> str:
        if not transcript or transcript == "No speech detected.":
            raise RuntimeError("No transcript text available to analyze.")

        prompt = f"""You are an expert tutor and systems thinker.
Synthesize and restructure the following audio transcript into concise, high-signal study notes and a big-picture summary. Do NOT copy or paste raw transcript blocks.

Rules:
- Do NOT include any introductory or conversational text (e.g., "Here are your notes..."). Start immediately with "### Topic: ...".
- Summarize and synthesize ideas in your own words rather than quoting long transcript passages.
- Let the length and depth of the transcript determine how many bullet points and sections you write.
- Ignore any unrelated ads or sponsor reads if they interrupt the lecture, unless they serve as a clear transition.
- Preserve exact numbers, depths, temperatures, speeds, measurements, formulas, or key definitions mentioned in the transcript.
- Always include a space after colons (e.g., "**Connects to:** ...").

Use this exact Markdown structure:

### Topic: [Clear, specific title]

### The Big Picture
- Summarize the overarching thesis, main subject, and why the topic matters as a whole.

### Connected Breakdown
Create as many connected bullet groups as needed to cover every major section, concept, or mechanism:
- **[Concept / Section Name]:** Clear synthesis of what happens, how it works, and any specific numbers or definitions mentioned.
  - **Key Details & Mechanics:** Specific facts, processes, or examples from this part of the lecture.
  - **Connects to:** How this concept links to earlier or later ideas or contrasts with other concepts.
  - **Big-Picture Role:** Why this piece matters to the overall topic.

---

### How It All Works Together
- Trace the chain of cause-and-effect or how the major concepts fit together into one unified picture.

Transcript:
\"\"\"
{transcript}
\"\"\"
"""
        raw = self._call_with_retry(prompt, task="notes", json_mode=False)
        return self._normalize_notes_markdown(raw, transcript)

    def generate_quiz(self, transcript: str, num_questions: int = 5) -> list:
        if not transcript or transcript == "No speech detected.":
            raise RuntimeError("No transcript text available to quiz on.")

        prompt = f"""You are an expert tutor. Create a {num_questions}-question multiple-choice quiz based on the following transcript.
Test real understanding and how concepts connect, not just trivial memorization.
Keep each answer option concise (under 14 words).

Return ONLY a valid JSON array with this exact structure:
[
  {{
    "question": "Clear question text?",
    "options": ["Option A", "Option B", "Option C", "Option D"],
    "answer_index": 0,
    "explanation": "1-2 sentences explaining why the correct answer is right."
  }}
]

Transcript:
\"\"\"
{transcript}
\"\"\"
"""
        raw = self._call_with_retry(prompt, task="quiz", json_mode=True)
        if raw.startswith("```"):
            raw = raw.strip("`").replace("json", "", 1).strip()

        quiz_data = json.loads(raw)
        if not isinstance(quiz_data, list) or not quiz_data:
            raise RuntimeError("AI returned an invalid quiz format. Try again.")
        return quiz_data

    def ask_transcripts(
        self,
        question: str,
        entries: list,
        scope_mode: str = "all",
        target_entry_id: str = None,
    ) -> str:
        question = (question or "").strip()
        if not question:
            raise RuntimeError("Please enter a question.")

        usable = [
            e for e in (entries or [])
            if (e.get("transcript") or "").strip()
            and (e.get("transcript") or "").strip() != "No speech detected."
        ]
        if not usable:
            raise RuntimeError("No transcripts available to answer questions from.")

        if scope_mode == "selected" and target_entry_id:
            filtered = [e for e in usable if e.get("id") == target_entry_id]
            if filtered:
                usable = filtered

        blocks = []
        for idx, e in enumerate(usable[:12], 1):
            title = e.get("title", f"Recording {idx}")
            duration = e.get("duration", "00:00")
            text = (e.get("transcript") or "").strip()
            if len(text) > 12000:
                text = text[:12000] + "\n...[truncated]..."
            blocks.append(f"[Transcript {idx}: {title} ({duration})]\n{text}")

        corpus = "\n\n---\n\n".join(blocks)
        prompt = f"""You are a concise, accurate study assistant. Answer the user's question using ONLY the provided transcript(s).
When multiple transcripts are provided, clearly note which recording(s) each detail comes from.
If the answer is not found in the provided transcripts, state clearly that the transcripts do not contain that information.
Use clean plain text or simple bullet lines without Markdown asterisks or emojis.

Transcripts:
{corpus}

Question:
{question}
"""
        return self._call_with_retry(prompt, task="chat", json_mode=False)