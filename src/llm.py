"""
Thin LLM layer for CVSyncAI 2.0.

All structured LLM calls go through generate_json(), which:
- asks Gemini for JSON matching a pydantic schema (structured output),
- validates the reply with that schema,
- retries transient failures with backoff,
- caches replies on disk by a hash of (model, prompt, schema), so benchmarks
  and repeat requests don't pay twice.

Tests swap in FakeLLM with set_llm(); nothing in tests should hit the network.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Callable, Optional, Protocol, Type, TypeVar

from pydantic import BaseModel, ValidationError

DEFAULT_MODEL = "gemini-2.5-flash"
CACHE_DIR = Path(os.environ.get("CVSYNC_LLM_CACHE", os.path.join("data", "cache", "llm")))
MAX_ATTEMPTS = 3
RATE_LIMIT_ATTEMPTS = 6
MAX_BACKOFF_SECONDS = 60.0
_RETRY_DELAY_RE = re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s")

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Raised when the LLM cannot produce a valid reply."""


class LLMBillingError(LLMError):
    """Raised when the API refuses the call for billing reasons (e.g. prepaid credits depleted)."""


def _is_billing_error(e: Exception) -> bool:
    """True for HTTP 402 errors, which Gemini also labels RESOURCE_EXHAUSTED but never clear on retry."""
    return getattr(e, "code", None) == 402


def _is_rate_limit(e: Exception) -> bool:
    """True for HTTP 429 errors from the Gemini SDK (only these clear by waiting)."""
    code = getattr(e, "code", None)
    if code is not None:
        return code == 429
    return "429" in str(e) and "RESOURCE_EXHAUSTED" in str(e)


def _backoff_seconds(e: Exception, attempt: int) -> float:
    """Server-suggested retry delay when present, else exponential backoff; capped."""
    m = _RETRY_DELAY_RE.search(str(e))
    delay = float(m.group(1)) if m else 2.0 ** (attempt + 1)
    return min(MAX_BACKOFF_SECONDS, delay)


class LLM(Protocol):
    def generate_json(self, prompt: str, schema: Type[T], *, temperature: float = 0.0) -> T: ...


def _model_name() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


def _cache_key(model: str, prompt: str, schema: Type[BaseModel], temperature: float) -> str:
    schema_json = json.dumps(schema.model_json_schema(), sort_keys=True)
    raw = f"{model}\n{temperature}\n{schema_json}\n{prompt}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class GeminiLLM:
    """Gemini-backed implementation using the shared client from src.generation."""

    def __init__(self, model: Optional[str] = None, cache_dir: Optional[Path] = CACHE_DIR):
        self.model = model or _model_name()
        self.cache_dir = cache_dir

    def _cache_path(self, key: str) -> Optional[Path]:
        if self.cache_dir is None:
            return None
        return self.cache_dir / key[:2] / f"{key}.json"

    @staticmethod
    def _write_cache(path: Optional[Path], result: BaseModel) -> None:
        """Best-effort cache write: an unwritable cache must never fail the call."""
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(result.model_dump_json(), encoding="utf-8")
        except OSError:
            pass

    def generate_json(self, prompt: str, schema: Type[T], *, temperature: float = 0.0) -> T:
        key = _cache_key(self.model, prompt, schema, temperature)
        path = self._cache_path(key)
        if path is not None and path.exists():
            try:
                return schema.model_validate_json(path.read_text(encoding="utf-8"))
            except ValidationError:
                path.unlink(missing_ok=True)

        from google.genai import types
        from src.generation import get_gemini_client

        try:
            client = get_gemini_client()
        except RuntimeError as e:
            raise LLMError(str(e)) from e

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=temperature,
        )
        last_error: Optional[Exception] = None
        attempts = errors = rate_limits = 0
        # Ordinary failures get MAX_ATTEMPTS tries; rate limits get RATE_LIMIT_ATTEMPTS
        # with longer, server-guided waits, since they clear on their own.
        while errors < MAX_ATTEMPTS and rate_limits < RATE_LIMIT_ATTEMPTS:
            attempts += 1
            try:
                response = client.models.generate_content(model=self.model, contents=prompt, config=config)
                if not response.text:
                    raise LLMError("LLM returned no text")
                result = schema.model_validate_json(response.text)
                self._write_cache(path, result)
                return result
            except (ValidationError, LLMError) as e:
                last_error = e  # malformed reply: retry immediately
                errors += 1
            except Exception as e:  # network / quota / server errors
                last_error = e
                if _is_billing_error(e):
                    raise LLMBillingError(f"LLM call refused for billing reasons: {e}") from e
                if _is_rate_limit(e):
                    time.sleep(_backoff_seconds(e, rate_limits))
                    rate_limits += 1
                else:
                    errors += 1
                    time.sleep(2 ** errors)
        raise LLMError(f"LLM call failed after {attempts} attempts: {last_error}") from last_error


class FakeLLM:
    """
    Test double. `responder(prompt, schema)` returns a pydantic instance, a dict,
    or a JSON string for the schema. Calls are recorded in `.calls`.
    """

    def __init__(self, responder: Callable[[str, Type[BaseModel]], object]):
        self.responder = responder
        self.calls: list[tuple[str, Type[BaseModel]]] = []

    def generate_json(self, prompt: str, schema: Type[T], *, temperature: float = 0.0) -> T:
        self.calls.append((prompt, schema))
        out = self.responder(prompt, schema)
        if isinstance(out, schema):
            return out
        if isinstance(out, str):
            return schema.model_validate_json(out)
        return schema.model_validate(out)


_llm: Optional[LLM] = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = GeminiLLM()
    return _llm


def set_llm(llm: Optional[LLM]) -> None:
    """Override the process-wide LLM (tests, benchmarks). Pass None to reset."""
    global _llm
    _llm = llm


def llm_available() -> bool:
    """True when a real LLM is configured (or a test double was installed)."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    return _llm is not None or (bool(key) and key != "your-api-key-here")  # .env.example placeholder
