"""the only place that talks to a model. plain openai sdk, any openai-compatible endpoint.

providers differ in what they accept, so nothing is assumed: structured output is asked for
in three ways (strict json schema, json mode, plain text), temperature and reasoning_effort are
dropped when the endpoint rejects them, and max_completion_tokens falls back to max_tokens.
what an endpoint turned down is remembered for the rest of the run.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import openai

from . import prompts
from .models import Reading, lenient_reading, reading_schema

DEFAULT_MODEL = "gpt-6-luna"
RUNGS = ("json_schema", "json_object", "text")
MAX_ATTEMPTS = 8
NOT_TAKEN = (400, 404, 422, 501)   # "i will not take this request as it is", as opposed to "try later"
READ_BUDGET = 4000        # output tokens for one reading
PAGE_BUDGET = 2500        # output tokens per transcribed page


class LLMError(Exception):
    """no usable answer from the model."""


class Rejected(LLMError):
    """the endpoint will not take this kind of request, however we phrase it."""


@dataclass
class Settings:
    api_key: str
    base_url: str | None = None
    model: str = DEFAULT_MODEL
    vision: bool = True
    cache: Path | None = None
    timeout: float = 60.0

    @classmethod
    def from_env(cls, env=None) -> Settings | None:
        env = os.environ if env is None else env
        get = lambda k: (env.get(k) or "").strip()
        if not get("LLM_API_KEY"):
            return None
        return cls(
            api_key=get("LLM_API_KEY"),
            base_url=get("LLM_BASE_URL") or None,
            model=get("LLM_MODEL") or DEFAULT_MODEL,
            vision=get("LLM_VISION").lower() not in ("off", "0", "no", "false"),
            cache=Path(get("LLM_CACHE")) if get("LLM_CACHE") else None,
            timeout=_seconds(get("LLM_TIMEOUT")),
        )


def _seconds(text: str, default: float = 60.0) -> float:
    try:
        return float(text) if float(text) > 0 else default
    except ValueError:  # "30s", "", "none"
        return default


class Client:
    def __init__(self, settings: Settings, http_client=None):
        self.settings = settings
        self.model = settings.model
        self.vision = settings.vision
        self.rung = 0
        self.params: dict = {"temperature": 0, "reasoning_effort": "none"}
        self.budget_key = "max_completion_tokens"
        self.usage = {"calls": 0, "cached": 0, "prompt_tokens": 0, "completion_tokens": 0}
        self._settled = False   # a structured call has gone through, so the rung is known to work
        self._looked_up = False
        self._sdk = openai.OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=openai.Timeout(settings.timeout, connect=5.0),
            max_retries=2,
            http_client=http_client,
        )

    # ---- what the pipeline calls ----

    def read(self, text: str | None = None, images: list[tuple[str, bytes]] | None = None, transcript: str | None = None) -> Reading:
        """one reading of the document, from exactly one of: its text, its page images, a transcription."""
        if images:
            user = [{"type": "text", "text": prompts.READ_IMAGES}] + [_image_part(m, b) for m, b in images]
        elif transcript is not None:
            user = prompts.READ_TRANSCRIPT.format(text=transcript)
        else:
            user = prompts.READ_TEXT.format(text=text)
        messages = [{"role": "system", "content": prompts.READ}, {"role": "user", "content": user}]
        error = None
        for _ in range(2):
            ask = messages if error is None else messages + [{"role": "user", "content": prompts.RETRY.format(error=error)}]
            reply = self._ask(ask, reading_schema(), READ_BUDGET)
            try:
                return lenient_reading(_json(reply))
            except ValueError as e:  # pydantic's ValidationError is one too
                error = str(e).splitlines()[0][:200]
        raise LLMError(f"the model did not return a usable reading: {error}")

    def transcribe(self, images: list[tuple[str, bytes]]) -> str:
        user = [{"type": "text", "text": prompts.TRANSCRIBE}] + [_image_part(m, b) for m, b in images]
        return self._ask([{"role": "user", "content": user}], None, min(PAGE_BUDGET * len(images), 12000)).strip()

    def signature_lines(self, images: list[tuple[str, bytes]]) -> str:
        user = [{"type": "text", "text": prompts.SIGNATURE_LINES}] + [_image_part(m, b) for m, b in images]
        return self._ask([{"role": "user", "content": user}], None, 400).strip()

    def describe(self) -> dict:
        return {
            "model": self.model,
            "output_mode": RUNGS[self.rung],
            "request_params": sorted(self.params) + [self.budget_key],
            **self.usage,
        }

    # ---- one request, adapted until the endpoint takes it ----

    def _ask(self, messages: list, schema: dict | None, budget: int) -> str:
        start, grown, empty = self.rung, False, False
        for _ in range(MAX_ATTEMPTS):
            kwargs = self._kwargs(messages, schema, budget * (4 if grown else 1))
            try:
                reply, finish = self._send(kwargs)
            except openai.AuthenticationError:
                raise LLMError("the endpoint rejected LLM_API_KEY") from None
            except openai.APITimeoutError:
                raise LLMError("the model timed out") from None
            except openai.APIConnectionError:
                raise LLMError("could not reach LLM_BASE_URL") from None
            except openai.APIStatusError as e:
                if e.status_code not in NOT_TAKEN:
                    raise LLMError(self._short(e)) from None
                if self._adapt(e, structured=schema is not None):
                    continue
                if not self._settled:
                    self.rung = start  # do not leave the ladder at the bottom because of an unrelated error
                raise Rejected(self._short(e)) from None
            except (openai.OpenAIError, ValueError) as e:  # an answer the sdk could not make sense of
                raise LLMError(f"the endpoint's answer could not be used: {type(e).__name__}") from None
            if finish == "length":
                if grown:
                    raise LLMError("the answer was cut off")
                grown = True  # a model that reasons out loud ate the budget; give it room once
                continue
            if not reply.strip():
                if empty:
                    raise LLMError("the model returned nothing")
                empty = True
                continue
            if schema is not None:
                self._settled = True
            return reply
        raise LLMError("gave up adapting the request to this endpoint")

    def _kwargs(self, messages: list, schema: dict | None, budget: int) -> dict:
        kwargs = {"model": self.model, "messages": messages, self.budget_key: budget, **self.params}
        if schema is None:
            return kwargs
        rung = RUNGS[self.rung]
        if rung == "json_schema":
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "reading", "strict": True, "schema": schema}}
            return kwargs
        if rung == "json_object":
            kwargs["response_format"] = {"type": "json_object"}
        hint = prompts.SCHEMA_HINT.format(schema=json.dumps(schema, separators=(",", ":")))
        head, *rest = messages
        kwargs["messages"] = [{**head, "content": f"{head['content']}\n\n{hint}"}, *rest]
        return kwargs

    def _adapt(self, error: openai.APIStatusError, structured: bool) -> bool:
        """change one thing the endpoint complained about. False: nothing left to try."""
        said = f"{getattr(error, 'param', None) or ''} {error}".lower()
        # a parameter named in the complaint goes first: "unknown parameter x for model y" is about x
        for name in list(self.params):
            if name in said:
                del self.params[name]
                return True
        if self.budget_key == "max_completion_tokens" and self.budget_key in said:
            self.budget_key = "max_tokens"
            return True
        if not self._looked_up and "model" in said and re.search(r"not found|does not exist|not a valid|unknown|no such", said):
            return self._find_model()
        if error.status_code == 404:
            return False if self._looked_up else self._find_model()
        names_format = re.search(r"response_format|json_schema|json_object|structured|schema", said)
        if structured and self.rung < len(RUNGS) - 1 and (names_format or not self._settled):
            self.rung += 1
            return True
        return False

    def _find_model(self) -> bool:
        """gateways prefix model ids (openai/gpt-...). accept an exact suffix match, nothing looser."""
        self._looked_up = True
        try:
            ids = [m.id for m in self._sdk.models.list()]
        except openai.OpenAIError:
            return False
        hits = [i for i in ids if i.endswith("/" + self.model)]
        if len(hits) != 1:
            return False
        self.model = hits[0]
        return True

    def _send(self, kwargs: dict) -> tuple[str, str | None]:
        path = self._cache_path(kwargs)
        hit = _cached(path)
        if hit:
            self.usage["cached"] += 1
            return hit
        resp = self._sdk.chat.completions.create(**kwargs)
        self.usage["calls"] += 1
        try:  # a gateway can answer 200 with something that is not a chat completion at all
            if resp.usage:
                self.usage["prompt_tokens"] += resp.usage.prompt_tokens or 0
                self.usage["completion_tokens"] += resp.usage.completion_tokens or 0
            if not resp.choices:
                return "", None
            choice = resp.choices[0]
            refused, finish, reply = getattr(choice.message, "refusal", None), choice.finish_reason, choice.message.content or ""
            if isinstance(reply, list):  # content as a list of parts
                reply = "".join(part.get("text", "") if isinstance(part, dict) else getattr(part, "text", "") for part in reply)
            reply = str(reply)
        except (AttributeError, TypeError, IndexError, KeyError):
            raise LLMError("the endpoint did not answer like a chat completions api") from None
        if refused:
            raise LLMError("the model refused to read the document")
        if finish == "content_filter":
            raise LLMError("the provider's content filter blocked the answer")
        if path and reply.strip() and finish != "length":
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")  # two runs may share the folder: never leave half a file
            tmp.write_text(json.dumps({"reply": reply, "finish": finish}))
            os.replace(tmp, path)
        return reply, finish

    def _short(self, e: openai.APIStatusError) -> str:
        """the provider's message, cut short. some repeat the key in it, and this text ends up in the output."""
        said = " ".join(str(getattr(e, "message", e)).split())
        if len(self.settings.api_key) >= 8:  # "local" and the like are not secrets, and are words too
            said = said.replace(self.settings.api_key, "[key]")
        return f"{e.status_code}: {_SECRET.sub('[redacted]', said)[:200]}"

    def _cache_path(self, kwargs: dict) -> Path | None:
        if self.settings.cache is None:
            return None
        blob = json.dumps([self.settings.base_url, kwargs], sort_keys=True).encode()
        return self.settings.cache / f"{hashlib.sha256(blob).hexdigest()[:32]}.json"


def _image_part(mime: str, data: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}


_SECRET = re.compile(r"\b(?:sk|pk|rk|key|token)[-_][\w-]{6,}|\b[\w-]{40,}\b")


def _cached(path: Path | None) -> tuple[str, str | None] | None:
    if path is None:  # no cache asked for
        return None
    try:
        hit = json.loads(path.read_text())
        return hit["reply"], hit["finish"]
    except (OSError, ValueError, KeyError, TypeError):  # not asked before, or a broken file
        return None


def _json(reply: str) -> dict:
    """pull one json object out of a reply that may come wrapped in prose or a code fence."""
    s = reply.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", s, re.S)
    if fence:
        s = fence.group(1).strip()
    if not s.startswith("{"):
        a, b = s.find("{"), s.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("no json object in the reply")
        s = s[a : b + 1]
    try:
        data = json.loads(s)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid json: {e.msg}") from None
    if not isinstance(data, dict):
        raise ValueError("the reply is not a json object")
    return data
