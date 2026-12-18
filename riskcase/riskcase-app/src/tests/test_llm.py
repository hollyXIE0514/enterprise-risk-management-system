# src/tests/test_llm.py
import json, hashlib
from src.lib.llm import chat, record_call

class FakeCompletions:
    def create(self, **kw):
        self.kw = kw
        return type("R", (), {"choices": [type("C", (), {"message": type("M", (), {"content": "回复文本"})()})()]})()

class FakeClient:
    def __init__(self):
        self.chat = type("Chat", (), {"completions": FakeCompletions()})()

def test_chat_pins_temperature_and_model():
    fc = FakeClient()
    out = chat([{"role": "user", "content": "hi"}], client=fc)
    assert out == "回复文本"
    assert fc.chat.completions.kw["temperature"] == 0.0
    assert fc.chat.completions.kw["model"] == "deepseek-chat"

def test_record_call_writes_hashed_ledger(tmp_path):
    p = tmp_path / "ledger.jsonl"
    record_call("test_node", "prompt-x", "output-y", 123, path=str(p))
    line = json.loads(p.read_text(encoding="utf-8").splitlines()[-1])
    assert line["node"] == "test_node"
    assert line["prompt_sha256"] == hashlib.sha256("prompt-x".encode()).hexdigest()
    assert line["output_sha256"] == hashlib.sha256("output-y".encode()).hexdigest()
    assert line["latency_ms"] == 123 and "prompt" not in line
