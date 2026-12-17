"""Test unitari offline per enrichment/extractor.py e enrichment/prefetch.py."""
from unittest.mock import MagicMock

from enrichment import background, extractor
from enrichment.prefetch import PrefetchBuffer


def test_llm_extract_truncates_and_uses_json_options(monkeypatch):
    captured = {}

    class FakeClient:
        def chat(self, **kwargs):
            captured.update(kwargs)
            return {"message": {"content": '{"key_points": ["Python", "SQL"]}'}}

    monkeypatch.setattr(extractor, "get_ollama_client", lambda: FakeClient())
    monkeypatch.setattr(extractor, "_load_config", lambda: {"ollama": {"model": "qwen2.5"}, "enrichment": {"key_points_count": 6}})

    long_desc = "X" * 3500
    res = extractor._llm_extract("Data Scientist", "Acme", long_desc)

    assert res == {"key_points": ["Python", "SQL"]}
    assert captured["format"] == "json"
    assert captured["options"] == {"num_predict": 220, "temperature": 0}
    prompt = captured["messages"][0]["content"]
    assert "X" * 2200 in prompt
    assert "X" * 2201 not in prompt


def test_llm_extract_returns_none_on_malformed_json(monkeypatch):
    class FakeClient:
        def chat(self, **kwargs):
            return {"message": {"content": "{not valid json"}}

    monkeypatch.setattr(extractor, "get_ollama_client", lambda: FakeClient())
    monkeypatch.setattr(extractor, "_load_config", lambda: {"ollama": {"model": "qwen2.5"}, "enrichment": {"key_points_count": 6}})

    assert extractor._llm_extract("Role", "Co", "Some description") is None


def test_prefetch_buffer_start_and_advance(monkeypatch):
    enqueued = []
    monkeypatch.setattr("enrichment.prefetch.enrich_in_background", lambda ids: enqueued.append(list(ids)) or list(ids))

    buf = PrefetchBuffer(job_ids=[10, 20, 30, 40], buffer_size=2, initial_sync=2)
    buf.start()
    buf.advance(1)  # target = 1 + 2 - 1 = 2 -> job 30
    buf.advance(3)  # target = 4 -> fuori range, nessuna chiamata

    assert enqueued == [[10, 20], [30]]


def test_background_enrich_deduplicates_pending(monkeypatch):
    started_threads = []

    class FakeThread:
        def __init__(self, target, args, daemon):
            started_threads.append(args[0])

        def start(self):
            pass

    monkeypatch.setattr(background.threading, "Thread", FakeThread)
    background._PENDING.clear()

    first = background.enrich_in_background([101, 102, 101])
    second = background.enrich_in_background([102, 103])

    assert first == [101, 102]
    assert second == [103]
    assert started_threads == [101, 102, 103]
    background._PENDING.clear()
