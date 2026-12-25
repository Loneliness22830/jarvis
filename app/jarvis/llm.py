"""Спілкування з мовною моделлю: на цьому комп'ютері або через сервіс в інтернеті. Лише текст, частинами."""
import json, logging, re, socket, ssl, urllib.error, urllib.request

log = logging.getLogger("jarvis.llm")

# Готові сервіси. Модель можна вписати свою: назви змінюються часто
SERVICES = {
    "claude": {"name": "Claude", "base": "https://api.anthropic.com/v1", "model": "claude-haiku-5-5", "keys": "https://platform.claude.com/settings/keys"},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3.5-flash-lite", "keys": "https://aistudio.google.com/apikey"},
    "other": {"name": "Інший сервіс", "base": "", "model": "", "keys": ""},
}


_live = set()


def abort():
    """Обриває всі запити негайно, навіть якщо модель ще мовчить."""
    for r in list(_live):
        try:
            r.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass


class LLMError(RuntimeError):
    """Текст можна показати користувачу."""


def _explain(code, body):
    if code in (401, 403):
        return "Сервіс не прийняв ключ. Перевір його в налаштуваннях"
    if code == 404:
        return "Сервіс не знає такої моделі. Перевір її назву в налаштуваннях"
    if code == 402 or "credit" in body or "billing" in body or "insufficient" in body:
        return "На рахунку сервісу скінчилися кошти"
    if code == 429:
        return "Сервіс просить зачекати: забагато запитів"
    if code >= 500:
        return "Сервіс тимчасово не працює"
    return f"Сервіс відповів помилкою {code}"


def _open(url, payload, headers, timeout):
    if not (url.startswith("https://") or re.match(r"http://(127\.0\.0\.1|localhost|\[::1\])[:/]", url)):
        raise LLMError("Адреса сервісу має починатися з https://")      # ключ не повинен піти відкритим текстом
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json", "User-Agent": "Jarvis-Desktop", **headers})
    try:
        ctx = ssl.create_default_context() if url.startswith("https") else None
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    except urllib.error.HTTPError as e:
        body = e.read(2000).decode("utf-8", "replace").lower()
        log.warning("llm %s: %s", e.code, body[:300])
        raise LLMError(_explain(e.code, body))
    except (socket.timeout, TimeoutError):
        raise LLMError("Модель не відповіла вчасно")
    except (OSError, ValueError) as e:
        log.warning("llm: %r", e)
        raise LLMError("Немає зв'язку з моделлю")


def _events(resp, stop):
    """Рядки «data: …» із потоку подій."""
    _live.add(resp)
    try:
        for raw in resp:
            if stop():
                return
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("data:"):
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    yield json.loads(data)
                except ValueError:
                    continue
    except (OSError, ValueError) as e:
        if not stop():
            log.warning("llm stream: %r", e)
            raise LLMError("Зв'язок з моделлю обірвався")
    finally:
        _live.discard(resp)
        resp.close()


def stream(cfg, system, messages, max_tokens=500, temperature=.7, schema=None, stop=lambda: False, timeout=120):
    """cfg: {'kind': 'claude'|'openai', 'base', 'key', 'model'} -> шматки тексту"""
    if cfg["kind"] == "claude":
        yield from _claude(cfg, system, messages, max_tokens, stop, timeout)
    else:
        yield from _openai(cfg, system, messages, max_tokens, temperature, schema, stop, timeout)


def _claude(cfg, system, messages, max_tokens, stop, timeout):
    body = {"model": cfg["model"], "max_tokens": max_tokens, "stream": True, "messages": messages,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]}
    r = _open(cfg["base"] + "/messages", body, {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"}, timeout)
    for e in _events(r, stop):
        if e.get("type") == "content_block_delta" and e["delta"].get("type") == "text_delta":
            yield e["delta"]["text"]
        elif e.get("type") == "error":
            raise LLMError("Сервіс тимчасово не працює")


def _openai(cfg, system, messages, max_tokens, temperature, schema, stop, timeout):
    body = {"model": cfg["model"], "stream": True, "messages": [{"role": "system", "content": system}] + messages}
    local = cfg.get("local")
    if local:
        body.update(max_tokens=max_tokens, temperature=temperature, top_p=.95, top_k=64, cache_prompt=True, chat_template_kwargs={"enable_thinking": False})
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    elif "googleapis" in cfg["base"]:
        body.update(reasoning_effort="minimal", max_tokens=max_tokens + 1200)      # міркування теж рахуються у відповідь
    else:
        body.update(max_tokens=max_tokens)
    r = _open(cfg["base"] + "/chat/completions", body, {"Authorization": f"Bearer {cfg['key']}"} if cfg["key"] else {}, timeout)
    for e in _events(r, stop):
        if e.get("error"):
            raise LLMError("Сервіс відповів помилкою")
        for c in e.get("choices") or []:
            if t := (c.get("delta") or {}).get("content"):
                yield t


def ask(cfg, system, text, **kw):
    return "".join(stream(cfg, system, [{"role": "user", "content": text}], **kw))


def extract_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m[0]) if m else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}
