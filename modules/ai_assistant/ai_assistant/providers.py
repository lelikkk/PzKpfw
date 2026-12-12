"""Chat APIs: Anthropic (Claude), OpenAI and OpenAI-compatible services.

Standard library only (urllib). Requests are built and parsed by plain
functions so they can be tested without the network. ``stream_chat`` yields
text pieces as the answer arrives (server-sent events).
"""
from __future__ import annotations

import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field

TIMEOUT = 120


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    base_url: str
    models: tuple[str, ...]
    key_url: str = ""
    needs_key: bool = True
    kind: str = "openai"          # wire format: 'anthropic' or 'openai'


PROVIDERS = {
    "anthropic": Provider(
        "anthropic", "Claude (Anthropic)", "https://api.anthropic.com/v1",
        ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"),
        "https://console.anthropic.com/settings/keys", kind="anthropic"),
    "openai": Provider(
        "openai", "OpenAI (ChatGPT)", "https://api.openai.com/v1",
        ("gpt-6.2-sol", "gpt-6.2-astra"),
        "https://platform.openai.com/api-keys"),
    "compatible": Provider(
        "compatible", "Совместимый с OpenAI (DeepSeek, OpenRouter, Ollama…)", "https://openrouter.ai/api/v1",
        (), "", needs_key=False),
}

@dataclass(frozen=True)
class Service:
    """A choice in «Сервис» on the setup page. base_url "" = found from the key (Claude, OpenAI)."""
    name: str
    base_url: str
    key_url: str = ""
    key_hint: str = ""            # how a key of this service looks
    steps: str = ""               # where to get the key, in two or three short sentences
    needs_key: bool = True


AUTO = "Определить по ключу"
SERVICES = (
    Service(AUTO, "", steps="Вставьте ключ любого сервиса из списка: программа сама определит, чей он, и покажет "
                            "модели. Если ключ куплен у посредника, вставьте сообщение продавца целиком."),
    Service("Groq — есть бесплатный тариф", "https://api.groq.com/openai/v1", "https://console.groq.com/keys",
            "gsk_…", "Войдите на console.groq.com (Google, GitHub или почта), откройте «API Keys» и нажмите "
                     "«Create API Key». Ключ показывается один раз: скопируйте его сразу. Бесплатный тариф "
                     "ограничен по числу запросов и токенов в минуту."),
    Service("OpenRouter — много моделей, есть бесплатные", "https://openrouter.ai/api/v1", "https://openrouter.ai/keys",
            "sk-or-…", "Войдите на openrouter.ai, откройте «Keys» и создайте ключ. Бесплатные модели помечены "
                       "«:free»; для остальных пополните баланс."),
    Service("DeepSeek", "https://api.deepseek.com/v1", "https://platform.deepseek.com/api_keys", "sk-…",
            "Зарегистрируйтесь на platform.deepseek.com, пополните баланс и создайте ключ в разделе «API keys»."),
    Service("Google Gemini — есть бесплатный тариф", "https://generativelanguage.googleapis.com/v1beta/openai",
            "https://aistudio.google.com/apikey", "AIza…",
            "Войдите в Google AI Studio (aistudio.google.com) и нажмите «Get API key» → «Create API key»."),
    Service("Claude (Anthropic)", "", "https://console.anthropic.com/settings/keys", "sk-ant-…",
            "Войдите в console.anthropic.com, пополните баланс и создайте ключ в «API keys»."),
    Service("OpenAI (ChatGPT)", "", "https://platform.openai.com/api-keys", "sk-…",
            "Войдите на platform.openai.com, пополните баланс и создайте ключ в «API keys». Подписка ChatGPT Plus "
            "к API не относится."),
    Service("xAI (Grok)", "https://api.x.ai/v1", "https://console.x.ai", "xai-…",
            "Войдите в console.x.ai, пополните баланс и создайте ключ в «API Keys»."),
    Service("Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/api-keys", "",
            "Войдите в console.mistral.ai и создайте ключ в «API keys»."),
    Service("Ollama — модель на этом компьютере", "http://localhost:11434/v1", "https://ollama.com/download", "",
            "Ключ не нужен. Установите Ollama, скачайте модель (например, в терминале: ollama pull qwen3) и "
            "нажмите «Проверить подключение». Ollama должна быть запущена.", needs_key=False),
    Service("LM Studio — модель на этом компьютере", "http://localhost:1234/v1", "https://lmstudio.ai", "",
            "Ключ не нужен. В LM Studio загрузите модель и включите сервер (вкладка «Developer» → «Start server»), "
            "затем нажмите «Проверить подключение».", needs_key=False),
    Service("Другой сервис или посредник", "", "", "",
            "Вставьте ключ и адрес из сообщения продавца или документации сервиса: строка «Base URL» "
            "(часто заканчивается на /v1). Подойдёт любой сервис, совместимый с OpenAI."),
)


def service_by_name(name: str) -> Service:
    return next((s for s in SERVICES if s.name == name), SERVICES[0])


def service_for_url(base_url: str) -> Service:
    """The listed service a saved address belongs to (for showing the right choice again)."""
    base = (base_url or "").rstrip("/")
    for service in SERVICES:
        if service.base_url and base == service.base_url.rstrip("/"):
            return service
    return SERVICES[-1] if base else SERVICES[0]


COMPATIBLE_PRESETS = {
    "Groq": "https://api.groq.com/openai/v1",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "DeepSeek": "https://api.deepseek.com/v1",
    "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "xAI (Grok)": "https://api.x.ai/v1",
    "Mistral": "https://api.mistral.ai/v1",
    "Ollama (на этом компьютере)": "http://localhost:11434/v1",
    "LM Studio (на этом компьютере)": "http://localhost:1234/v1",
}


class ChatError(RuntimeError):
    """A message for the user (already in Russian)."""


@dataclass
class ChatRequest:
    provider: Provider
    model: str
    system: str
    messages: list[dict] = field(default_factory=list)   # [{'role': 'user'|'assistant', 'content': str}]
    api_key: str = ""
    base_url: str = ""
    max_tokens: int = 4096
    temperature: float | None = 0.3


def build_http_request(req: ChatRequest, *, stream: bool) -> urllib.request.Request:
    base = (req.base_url or req.provider.base_url).rstrip("/")
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream" if stream else "application/json",
               "User-Agent": "PzKpfw-ai-assistant"}
    if req.provider.kind == "anthropic":
        url = base + "/messages"
        headers["x-api-key"] = req.api_key
        headers["anthropic-version"] = "2023-06-01"
        body = {"model": req.model, "max_tokens": req.max_tokens, "system": req.system,
                "messages": [{"role": m["role"], "content": m["content"]} for m in req.messages]}
        if req.temperature is not None:
            body["temperature"] = req.temperature
    else:
        url = base + "/chat/completions"
        if req.api_key:
            headers["Authorization"] = "Bearer " + req.api_key
        body = {"model": req.model,
                "messages": [{"role": "system", "content": req.system}] +
                            [{"role": m["role"], "content": m["content"]} for m in req.messages]}
        if req.provider.key == "openai":
            body["max_completion_tokens"] = req.max_tokens
        else:
            body["max_tokens"] = req.max_tokens
    if stream:
        body["stream"] = True
    return urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")


def build_models_request(provider: Provider, api_key: str, base_url: str = "") -> urllib.request.Request:
    base = (base_url or provider.base_url).rstrip("/")
    headers = {"User-Agent": "PzKpfw-ai-assistant"}
    if provider.kind == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    elif api_key:
        headers["Authorization"] = "Bearer " + api_key
    return urllib.request.Request(base + "/models", headers=headers)


def parse_models(payload: dict) -> list[str]:
    items = payload.get("data") or payload.get("models") or []
    names = []
    for item in items:
        if isinstance(item, dict):
            name = item.get("id") or item.get("name")
            if isinstance(name, str):
                names.append(name)
    return sorted(set(names))


def parse_reply(provider: Provider, payload: dict) -> str:
    if provider.kind == "anthropic":
        return "".join(part.get("text", "") for part in payload.get("content", []) if part.get("type") == "text")
    choices = payload.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


def parse_stream_event(provider: Provider, data: str) -> str | None:
    """Text of one server-sent event (the part after 'data: '); None at the end."""
    data = data.strip()
    if not data:
        return ""
    if data == "[DONE]":
        return None
    try:
        event = json.loads(data)
    except ValueError:
        return ""
    if provider.kind == "anthropic":
        kind = event.get("type")
        if kind == "content_block_delta":
            delta = event.get("delta") or {}
            return delta.get("text", "") if delta.get("type") in (None, "text_delta") else ""
        if kind == "message_stop":
            return None
        if kind == "error":
            raise ChatError(_error_text(event.get("error") or {}))
        return ""
    if "error" in event:
        raise ChatError(_error_text(event["error"]))
    choices = event.get("choices") or []
    if not choices:
        return ""
    delta = choices[0].get("delta") or {}
    return delta.get("content") or ""


def _error_text(error) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or error.get("type") or error)
    return str(error)


def key_problem(service: str, key: str, base_url: str = "") -> str:
    """A hint when the key obviously belongs to another service ('' when it looks fine)."""
    key = key.strip()
    if service == "anthropic" and key and not key.startswith("sk-ant-"):
        if key.startswith("sk-or-"):
            return "Это ключ OpenRouter: выберите «Другой сервис» → OpenRouter."
        return ("Это не ключ Anthropic: ключи Claude начинаются с «sk-ant-». "
                "Ключ вида «sk-…» выдают OpenAI или сервисы-посредники — выберите «ChatGPT (OpenAI)» "
                "или «Другой сервис» с адресом того сайта, где вы получили ключ.")
    if service == "openai" and key.startswith("sk-ant-"):
        return "Это ключ Anthropic: выберите «Claude»."
    if service == "openai" and key.startswith("sk-or-"):
        return "Это ключ OpenRouter: выберите «Другой сервис» → OpenRouter."
    if service == "compatible" and key.startswith("sk-ant-"):
        return "Это ключ Anthropic: выберите «Claude»."
    return ""


def explain_http_error(status: int, body: str, provider: Provider) -> str:
    detail = ""
    try:
        payload = json.loads(body)
        detail = _error_text(payload.get("error", payload))
    except ValueError:
        detail = body.strip()[:300]
    if status == 401:
        return ("Ключ API не принят (401): сервис его не знает. Проверьте, что ключ скопирован целиком, "
                "не отозван и выдан именно этим сервисом." + (f"\n{detail}" if detail else ""))
    if status == 403:
        return "Доступ запрещён (403): у ключа нет прав на эту модель или сервис недоступен из вашей страны." + (f"\n{detail}" if detail else "")
    if status == 404:
        return f"Модель или адрес не найдены (404). Проверьте имя модели.\n{detail}"
    if status == 413:
        return ("Запрос слишком большой для этой модели или для лимита тарифа (413). На бесплатных тарифах "
                "(Groq и др.) снимите в настройках галочку «Передавать открытый проект помощнику» или выберите "
                "модель с большим лимитом." + (f"\n{detail}" if detail else ""))
    if status == 429:
        return "Слишком много запросов или закончился баланс (429). Подождите или пополните счёт." + (f"\n{detail}" if detail else "")
    if status >= 500:
        return f"Сервис {provider.label} временно недоступен ({status}). Попробуйте позже."
    return f"Ошибка {status}: {detail}"


def _open(request, timeout=TIMEOUT):
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace") if exc.fp else ""
        raise ChatError(explain_http_error(exc.code, body, _provider_of(request))) from None
    except (urllib.error.URLError, socket.timeout, ssl.SSLError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ChatError(f"Нет связи с сервисом: {reason}. Проверьте интернет, прокси или адрес сервиса.") from None


def _provider_of(request):
    url = request.full_url
    for provider in PROVIDERS.values():
        if url.startswith(provider.base_url):
            return provider
    return PROVIDERS["compatible"]


def list_models(provider: Provider, api_key: str, base_url: str = "") -> list[str]:
    with _open(build_models_request(provider, api_key, base_url), timeout=30) as response:
        return parse_models(json.loads(response.read().decode("utf-8")))


def chat(req: ChatRequest) -> str:
    with _open(build_http_request(req, stream=False)) as response:
        return parse_reply(req.provider, json.loads(response.read().decode("utf-8")))


def stream_chat(req: ChatRequest, cancelled=lambda: False):
    """Yield pieces of the answer. Stops early when cancelled() is true."""
    response = _open(build_http_request(req, stream=True))
    try:
        content_type = response.headers.get("Content-Type", "")
        if "event-stream" not in content_type:
            # Some compatible servers ignore stream=true: one JSON answer.
            yield parse_reply(req.provider, json.loads(response.read().decode("utf-8")))
            return
        for raw in response:
            if cancelled():
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if not line.startswith("data:"):
                continue
            piece = parse_stream_event(req.provider, line[5:])
            if piece is None:
                return
            if piece:
                yield piece
    finally:
        response.close()


# ---- connecting by key alone ------------------------------------------------------------------------

@dataclass
class Detected:
    """Where a key works: the service, its address and the models the key may use."""
    provider: Provider
    base_url: str                 # '' for the service's own address
    models: list[str]
    title: str                    # for the user: "OpenAI", "example.site" …


_KEY_RE = re.compile(r"(?<![A-Za-z0-9_-])((?:sk-|gsk_|xai-|AIza)[A-Za-z0-9_\-]{16,})")
_URL_RE = re.compile(r"https?://[^\s\"'<>«»]+")


def parse_credentials(text: str) -> tuple[str, str]:
    """Key and service address from what the user pasted: a bare key or a whole seller message.

    The address is the OpenAI-compatible one when the message lists several
    ("OpenAI Base URL: …/v1"); pages like a balance portal are skipped."""
    text = text or ""
    key_match = _KEY_RE.search(text)
    key = key_match.group(1) if key_match else (text.strip() if text.strip() and " " not in text.strip() else "")
    best, best_score = "", -1
    for line in text.splitlines() or [text]:
        for url in _URL_RE.findall(line):
            url = url.rstrip(".,;)")
            lower, label = url.lower(), line.lower()
            if "#" in url or "/portal" in lower or "/dashboard" in lower or "t.me/" in lower:
                continue
            score = 1
            if lower.rstrip("/").endswith("/v1"):
                score += 2
            if "openai" in label:
                score += 3
            if "anthropic" in label:
                score += 1
            if score > best_score:
                best, best_score = url.rstrip("/"), score
    return key, best


def _service_name(url: str) -> str:
    host = re.sub(r"^https?://", "", url).split("/")[0]
    return host or url


def _candidates(key: str, base_url: str):
    """(provider, base_url, title) to try in order."""
    base = base_url.strip().rstrip("/")
    compatible = PROVIDERS["compatible"]
    if base:
        if not base.startswith(("http://", "https://")):
            base = "https://" + base
        name = _service_name(base)
        bases = [base] if base.endswith("/v1") else [base + "/v1", base]
        result = [(compatible, b, name) for b in bases]
        result += [(PROVIDERS["anthropic"], b, name + " (формат Anthropic)") for b in bases if b.endswith("/v1")]
        return result
    if key.startswith("sk-ant-"):
        return [(PROVIDERS["anthropic"], "", "Claude (Anthropic)")]
    if key.startswith("sk-or-"):
        return [(compatible, "https://openrouter.ai/api/v1", "OpenRouter")]
    if key.startswith("gsk_"):
        return [(compatible, "https://api.groq.com/openai/v1", "Groq")]
    if key.startswith("xai-"):
        return [(compatible, "https://api.x.ai/v1", "xAI (Grok)")]
    if key.startswith("AIza"):
        return [(compatible, "https://generativelanguage.googleapis.com/v1beta/openai", "Google Gemini")]
    result = [(PROVIDERS["openai"], "", "OpenAI (ChatGPT)")]
    if re.fullmatch(r"sk-[0-9a-f]{32}", key):
        result.insert(0, (compatible, "https://api.deepseek.com/v1", "DeepSeek"))
    return result


class _Attempt(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _try_models(provider: Provider, key: str, base_url: str) -> list[str]:
    request = build_models_request(provider, key, base_url)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace") if exc.fp else ""
        raise _Attempt(exc.code, explain_http_error(exc.code, body, provider)) from None
    except (urllib.error.URLError, socket.timeout, ssl.SSLError, ConnectionError, OSError) as exc:
        raise _Attempt(0, f"нет связи: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise _Attempt(-1, "сервис ответил не в формате API") from None
    if not isinstance(payload, dict):
        raise _Attempt(-1, "сервис ответил не в формате API")
    return parse_models(payload)


def detect_connection(key: str, base_url: str = "", attempt=None) -> Detected:
    """Find the service a key belongs to and the models it can use.

    Raises ChatError with an explanation for the user when nothing works."""
    key = key.strip()
    if not key and not base_url.strip():
        raise ChatError("Вставьте ключ API.")
    if any(ch.isspace() for ch in key):
        raise ChatError("В ключе есть пробелы или переносы строк: скопируйте только сам ключ.")
    attempt = attempt or _try_models
    failures = []
    for provider, base, title in _candidates(key, base_url):
        try:
            models = attempt(provider, key, base)
        except _Attempt as exc:
            failures.append((title, exc.status, str(exc)))
            continue
        return Detected(provider, base, models, title)
    statuses = {status for _t, status, _m in failures}
    if base_url.strip():
        where = _service_name(base_url.strip())
        if statuses & {401, 403}:
            raise ChatError(f"Сервис {where} не принял ключ. Проверьте, что ключ скопирован целиком и не закончился "
                            f"пакет на сайте продавца.")
        if statuses <= {0}:
            raise ChatError(f"Не удалось связаться с {where}. Проверьте адрес, интернет и VPN.")
        raise ChatError(f"По адресу {where} не найден API. Обычно нужен адрес из строки «OpenAI Base URL» "
                        f"(часто заканчивается на /v1).\n" + "\n".join(f"• {t}: {m}" for t, _s, m in failures))
    if 403 in statuses and any("OpenAI" in t for t, s, _m in failures if s == 403):
        raise ChatError("OpenAI отклонил запрос (403): обычно это значит, что сервис недоступен из вашей страны. "
                        "Нужен VPN или ключ посредника с его адресом.")
    if statuses & {401}:
        raise ChatError("Ключ не подошёл к " + ", ".join(t for t, _s, _m in failures) + ". "
                        "Если ключ куплен у посредника (FunPay, Telegram-бот и т. п.), вставьте в поле «Адрес» "
                        "его адрес — в сообщении продавца это строка «Base URL». Можно вставить сообщение "
                        "продавца целиком в поле ключа: адрес найдётся сам.")
    if statuses <= {0}:
        raise ChatError("Нет связи с сервисом. Проверьте интернет, прокси или VPN.")
    raise ChatError("Не удалось подключиться:\n" + "\n".join(f"• {t}: {m}" for t, _s, m in failures))


def pick_model(models: list[str], provider: Provider) -> str:
    """A sensible default: a current Claude Sonnet, then GPT, then the first chat model."""
    if not models:
        return provider.models[0] if provider.models else ""
    if provider.models and provider.models[0] in models:
        return provider.models[0]
    chat = [m for m in models if not re.search(r"embed|whisper|tts|dall|image|audio|moderation|rerank|vision-preview",
                                                m, re.I)] or models
    for pattern in (r"claude.*sonnet", r"sonnet", r"claude.*opus", r"^gpt-?\d", r"gpt-oss-120b",
                    r"llama-3\.3-70b", r"gpt", r"deepseek-chat", r"gemini.*pro", r"gemini.*flash", r"claude"):
        matches = sorted((m for m in chat if re.search(pattern, m, re.I)), reverse=True)
        if matches:
            return matches[0]
    return chat[0]
