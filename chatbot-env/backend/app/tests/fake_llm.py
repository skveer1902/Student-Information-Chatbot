"""Async stand-in for the OpenAI client: no key, no network, optional delay."""

import asyncio
import re


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Msg(content)


class _Completion:
    def __init__(self, content):
        self.choices = [_Choice(content)]


def route(system: str, question: str) -> str:
    """Keyword routing that mimics what the model is asked to do."""
    q = question.lower()
    endpoints = re.findall(r"^- (\S+)$", system, flags=re.M)
    mentioned = re.search(r"\bID\d{4}\b", question)

    def pick(word):
        for ep in endpoints:
            if word in ep:
                return "CALL API: " + ep.replace("{student_id}", mentioned.group(0) if mentioned else "ID0001")
        return None

    for words, key in [(("tuition", "fee"), "tuition"), (("id card",), "id_card"),
                       (("attendance",), "attendance"), (("grade", "record"), "academic"),
                       (("calendar", "event"), "calendar"), (("job",), "job"),
                       (("emergency",), "emergency"), (("my info", "profile"), "get_info"),
                       (("gpa", "student info", "address"), "student_info")]:
        if any(w in q for w in words):
            hit = pick(key)
            if hit:
                return hit
    return "NONE"


class _Completions:
    def __init__(self, delay, override):
        self.delay, self.override, self.calls = delay, override, 0

    async def create(self, model, messages, **kwargs):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.override is not None:
            return _Completion(self.override)
        return _Completion(route(messages[0]["content"], messages[1]["content"]))


class FakeLLM:
    def __init__(self, delay: float = 0.0, override: str = None):
        self.chat = type("Chat", (), {})()
        self.chat.completions = _Completions(delay, override)
