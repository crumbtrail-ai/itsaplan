"""What the outside services of this instance answer: chat apps, webhook receivers, an AI model, a release feed."""
import hashlib, json
from dataclasses import dataclass


@dataclass
class Ask:
    method: str
    host: str
    path: str
    query: dict
    headers: dict
    raw: bytes

    def json(self):
        try:
            return json.loads(self.raw or b"{}")
        except ValueError:
            return {}


def number(*parts, below=10**9):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16) % below


def js(value, status=200):
    return status, "application/json", json.dumps(value, ensure_ascii=False).encode()


def model(ask):
    body = ask.json()
    if ask.path.endswith("/models"):
        return js({"object": "list", "data": [{"id": "studio-large", "object": "model", "owned_by": "studio"},
                                              {"id": "studio-small", "object": "model", "owned_by": "studio"}]})
    asked = ""
    for m in body.get("messages", []):
        if m.get("role") == "user":
            c = m.get("content")
            asked = c if isinstance(c, str) else " ".join(p.get("text", "") for p in c or [] if isinstance(p, dict))
    text = "Here is what I found: " + (asked.strip().split("\n")[-1][:80] or "nothing was asked") + ". Two items need an owner."
    usage = {"prompt_tokens": 40 + len(ask.raw) // 40, "completion_tokens": len(text) // 4}
    usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    ident, name = "chatcmpl-%d" % number(asked), body.get("model", "studio-small")
    if not body.get("stream"):
        return js({"id": ident, "object": "chat.completion", "created": 1767200000, "model": name, "usage": usage,
                   "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]})
    base = {"id": ident, "object": "chat.completion.chunk", "created": 1767200000, "model": name}
    words = text.split(" ")
    out = [{**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}]
    out += [{**base, "choices": [{"index": 0, "delta": {"content": w + " "}, "finish_reason": None}]} for w in words]
    out += [{**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}, {**base, "choices": [], "usage": usage}]
    return 200, "text/event-stream", ("".join("data: " + json.dumps(c) + "\n\n" for c in out) + "data: [DONE]\n\n").encode()


FEED = """<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>r2</id><updated>2026-12-28T10:00:00Z</updated><link rel="alternate" type="text/html" href="https://github.com/releases/tag/v2.2.1"/>
<title>v2.2.1</title><content type="html">&lt;p&gt;Small fixes.&lt;/p&gt;</content></entry>
<entry><id>r1</id><updated>2026-12-20T10:00:00Z</updated><link rel="alternate" type="text/html" href="https://github.com/releases/tag/v2.2.0"/>
<title>v2.2.0</title><content type="html">&lt;p&gt;Internal comments.&lt;/p&gt;</content></entry></feed>"""


def answer(ask):
    host, path = ask.host, ask.path
    if host.startswith("ai."):
        return model(ask)
    if host == "github.com" and path.endswith("releases.atom"):
        return 200, "application/atom+xml", FEED.encode()
    if host == "api.telegram.org":
        what = path.rsplit("/", 1)[-1]
        if what == "getMe":
            return js({"ok": True, "result": {"id": 700100200, "is_bot": True, "first_name": "Plan", "username": "studio_plan_bot"}})
        if what == "getUpdates":
            return js({"ok": True, "result": []})
        return js({"ok": True, "result": {"message_id": number(ask.raw, below=10**6), "date": 1767200000, "chat": {"id": 1}}})
    if host == "slack.com":
        return js({"ok": True, "channel": "C01", "ts": "1767200000.000100", "team": "Studio", "user": "plan", "user_id": "U1", "bot_id": "B1", "team_id": "T1"})
    if host == "discord.com":
        return js({"id": str(number(path, ask.raw)), "username": "plan", "name": "general", "type": 0, "token": "t"})
    if host.startswith("hooks."):
        if path.startswith("/gone"):
            return js({"error": "no such receiver"}, 410)
        return js({"received": True, "id": number(ask.raw)})
    return js({"error": "nothing here"}, 404)
