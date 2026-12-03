"""
AI / RAG Engine for UOL AI-Based Admission & Scholarship Guidance System.

Retrieves verified official UOL chunks from SQLite (`rag_chunks`) using hybrid
TF-IDF + keyword/chunk-type scoring, and generates strictly grounded answers
via Groq LLM with automatic deterministic fallback when offline or rate-limited.

Strict Grounding Rules:
- Uses ONLY official UOL data stored in SQLite.
- Never invents fees, marks, dates, or scholarship percentages.
- Marks unavailable information with:
  "Official information not available. Please contact the UOL Admission Office."
- Always includes official source URLs and session metadata.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import requests
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from modules.database_manager import (
    DEFAULT_DB_PATH,
    get_connection,
    get_rag_chunks_for_department,
)

UNAVAILABLE_MSG = "Official information not available. Please contact the UOL Admission Office."
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
FALLBACK_GROQ_MODEL = "openai/gpt-oss-20b"
TERTIARY_GROQ_MODEL = "qwen/qwen3.8-27b"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(BASE_DIR)


def _load_env_file(path: str) -> None:
    """Minimal .env / .env.txt loader without external dependency."""
    try:
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


def load_groq_api_key() -> str:
    """Load GROQ_API_KEY from environment, .env, or .env.txt."""
    for env_path in (
        os.path.join(BASE_DIR, ".env"),
        os.path.join(BASE_DIR, ".env.txt"),
        os.path.join(PARENT_DIR, ".env"),
        os.path.join(PARENT_DIR, ".env.txt"),
    ):
        if os.path.exists(env_path):
            _load_env_file(env_path)
    return os.environ.get("GROQ_API_KEY", "").strip()


CHUNK_TYPE_KEYWORDS: Dict[str, tuple[str, ...]] = {
    "admission_criteria": (
        "eligib", "marks", "percentage", "cgpa", "gpa", "fsc", "fa", "ics", "a-level",
        "ibcc", "entry test", "test", "interview", "lat", "gat", "nts", "mdcat",
        "qualif", "previous", "duration", "semester", "timing", "morning", "evening",
        "program", "degree", "bs", "ms", "mphil", "phd", "adp",
    ),
    "fee_structure": (
        "fee", "cost", "tuition", "credit", "semester", "registration", "total",
        "pkr", "rs", "installment", "instalment", "summer", "exam", "enrollment", "lab",
    ),
    "merit_scholarship": (
        "merit", "scholarship", "waiver", "discount", "slab", "high achiever",
        "position", "alumni", "kinship",
    ),
    "merit_scholarship_general_rules": (
        "merit", "high achiever", "renewal", "cgpa", "exclusion", "ucmd", "self-finance",
    ),
    "sports_scholarship": ("sport", "game", "hec", "trial", "athlete", "cricket", "football"),
    "need_based_scholarship": (
        "need", "financial", "aid", "hardship", "income", "sap", "orphan", "disability",
        "kinship", "zakat",
    ),
    "documents_and_procedure": (
        "document", "cnic", "b-form", "photo", "transcript", "equivalence", "apply",
        "procedure", "process", "portal", "step", "deadline", "contact", "office",
        "address", "phone", "uan", "whatsapp", "email", "merit list",
    ),
}


def _load_all_chunks(db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("SELECT * FROM rag_chunks").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def retrieve_relevant_chunks(
    question: str,
    department_name: Optional[str] = None,
    top_k: int = 8,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Retrieve the most relevant official RAG chunks for a question."""
    if department_name:
        chunks = get_rag_chunks_for_department(department_name, db_path=db_path)
    else:
        chunks = _load_all_chunks(db_path=db_path)

    if not chunks:
        return []

    q_clean = re.sub(r"\s+", " ", question.lower()).strip()
    docs = [f"{c.get('title', '')}\n{c.get('content', '')}".lower() for c in chunks]

    vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
    try:
        mat = vec.fit_transform(docs)
        q_vec = vec.transform([q_clean])
        sims = cosine_similarity(q_vec, mat)[0]
    except ValueError:
        sims = [0.0] * len(chunks)

    scored: List[tuple[float, Dict[str, Any]]] = []
    for idx, ch in enumerate(chunks):
        score = float(sims[idx]) * 100.0
        ctype = ch.get("chunk_type", "")

        # Boost overview chunk when scoped to a department
        if department_name and ctype == "overview":
            score += 12.0

        # Boost by intent keyword match on chunk_type
        kws = CHUNK_TYPE_KEYWORDS.get(ctype, ())
        kw_hits = sum(1 for kw in kws if kw in q_clean)
        score += min(kw_hits * 8.0, 28.0)

        # Boost exact token overlap with title
        title_low = (ch.get("title") or "").lower()
        for tok in re.findall(r"[a-z0-9]{3,}", q_clean):
            if tok in title_low:
                score += 6.0

        item = dict(ch)
        item["relevance_score"] = round(score, 2)
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [item for _, item in scored[:top_k]]

    # Always ensure department overview is present if department_name is set
    if department_name and not any(c.get("chunk_type") == "overview" for c in selected):
        for _, item in scored:
            if item.get("chunk_type") == "overview":
                selected = [item] + selected[:-1]
                break

    return selected


def _dedupe_sources(chunks: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    seen = set()
    sources: List[Dict[str, str]] = []
    for ch in chunks:
        url = (ch.get("source_url") or "").strip()
        if not url or url == UNAVAILABLE_MSG or url in seen:
            continue
        seen.add(url)
        sources.append(
            {
                "title": ch.get("title") or "Official UOL Document",
                "source_url": url,
                "session": ch.get("session") or "Fall 2026 / 2026-2027",
                "last_verified": ch.get("last_verified") or "",
            }
        )
    return sources


def _build_context_block(chunks: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for i, ch in enumerate(chunks, start=1):
        parts.append(
            f"[Source {i}: {ch.get('title', 'UOL Official Record')} | "
            f"Department: {ch.get('department_name', '')} | "
            f"Session: {ch.get('session', 'Fall 2026 / 2026-2027')} | "
            f"URL: {ch.get('source_url', 'https://uol.edu.pk/admissions/')}]\n"
            f"{ch.get('content', '')}"
        )
    return "\n\n---\n\n".join(parts)


def _deterministic_fallback(
    question: str,
    chunks: List[Dict[str, Any]],
    department_name: Optional[str],
    reason: str = "",
) -> str:
    if not chunks:
        return (
            f"{UNAVAILABLE_MSG}\n\n"
            "No matching official records were found in the local verified UOL database."
        )

    lines: List[str] = []
    header_scope = f" for **{department_name}**" if department_name else ""
    lines.append(f"### Verified Official UOL Information{header_scope}")
    if reason:
        lines.append(f"_Showing direct verified database records ({reason})._\n")

    for ch in chunks[:4]:
        title = ch.get("title", "Official Record")
        url = ch.get("source_url", "https://uol.edu.pk/admissions/")
        session = ch.get("session", "Fall 2026 / 2026-2027")
        content = (ch.get("content") or "").strip()
        if len(content) > 1200:
            content = content[:1200].rsplit("\n", 1)[0] + "\n..."
        lines.append(f"**{title}** _(Session: {session})_")
        lines.append(content)
        lines.append(f"Official Source: {url}\n")

    return "\n".join(lines)


def answer_question(
    question: str,
    department_name: Optional[str] = None,
    chat_history: Optional[List[Dict[str, str]]] = None,
    top_k: int = 8,
    db_path: str = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Answer a student's question strictly grounded in verified UOL data."""
    chunks = retrieve_relevant_chunks(
        question=question,
        department_name=department_name,
        top_k=top_k,
        db_path=db_path,
    )
    sources = _dedupe_sources(chunks)

    if not chunks:
        return {
            "answer": UNAVAILABLE_MSG,
            "sources": [],
            "used_llm": False,
            "model": "none",
            "retrieved_chunks": [],
        }

    api_key = load_groq_api_key()
    if not api_key:
        return {
            "answer": _deterministic_fallback(
                question, chunks, department_name, reason="AI key not configured"
            ),
            "sources": sources,
            "used_llm": False,
            "model": "extractive-fallback",
            "retrieved_chunks": chunks,
        }

    system_prompt = (
        "You are the Official University of Lahore (UOL) Admission & Scholarship Guidance AI.\n"
        "STRICT RULES:\n"
        "1. Answer ONLY using the verified official UOL context provided in the prompt.\n"
        "2. NEVER invent, guess, estimate, or extrapolate fees, marks, percentages, dates, seats, or rules.\n"
        "3. If a detail is not in the provided context or is marked unavailable, say exactly: "
        f'"{UNAVAILABLE_MSG}"\n'
        "4. Do NOT ask the student for their personal marks, family income, or sports achievements; "
        "present the complete official slabs, eligibility criteria, and policies directly.\n"
        "5. Always cite the official UOL source URL(s) and session (Fall 2026 / 2026-2027) included in the context.\n"
        "6. Format clearly using concise bullet points or tables where helpful."
    )

    context_block = _build_context_block(chunks)
    scope_note = (
        f"Selected Department: {department_name}"
        if department_name
        else "Scope: University of Lahore (All Departments & Policies)"
    )

    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if chat_history:
        for turn in chat_history[-4:]:
            role = turn.get("role")
            content = turn.get("content", "")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content[:1500]})

    messages.append(
        {
            "role": "user",
            "content": (
                f"{scope_note}\n\n"
                f"OFFICIAL VERIFIED UOL CONTEXT:\n{context_block}\n\n"
                f"STUDENT QUESTION:\n{question}"
            ),
        }
    )

    for model_name in (DEFAULT_GROQ_MODEL, FALLBACK_GROQ_MODEL, TERTIARY_GROQ_MODEL):
        text = _call_groq_chat(api_key=api_key, model_name=model_name, messages=messages)
        if text:
            return {
                "answer": text,
                "sources": sources,
                "used_llm": True,
                "model": model_name,
                "retrieved_chunks": chunks,
            }

    return {
        "answer": _deterministic_fallback(
            question, chunks, department_name, reason="LLM service unreachable"
        ),
        "sources": sources,
        "used_llm": False,
        "model": "extractive-fallback",
        "retrieved_chunks": chunks,
    }


def _call_groq_chat(api_key: str, model_name: str, messages: List[Dict[str, str]]) -> str:
    """Call Groq chat completions via SDK if installed, otherwise HTTPS REST."""
    try:
        from groq import Groq  # type: ignore

        client = Groq(api_key=api_key, timeout=20.0)
        resp = client.chat.completions.create(
            model=model_name,
            messages=messages,
            temperature=0.1,
            max_tokens=1200,
        )
        return (resp.choices[0].message.content or "").strip()
    except ImportError:
        pass
    except Exception:
        return ""

    try:
        resp = requests.post(
            GROQ_CHAT_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0",
            },
            json={
                "model": model_name,
                "messages": messages,
                "temperature": 0.1,
                "max_tokens": 1200,
            },
            timeout=20.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                return (choices[0].get("message", {}).get("content") or "").strip()
    except Exception:
        return ""
    return ""


def get_suggested_questions(department_name: str) -> List[str]:
    """Return helpful department-specific starter questions for the AI assistant."""
    return [
        f"What are the eligibility criteria and entry test requirements for {department_name}?",
        f"Summarize semester-wise fees and total degree cost for programs in {department_name}.",
        f"What merit, sports, and need-based scholarships apply to {department_name}?",
        "What documents are required and what is the step-by-step admission procedure?",
    ]
