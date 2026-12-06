import pytest

from src.services.ingestion import IngestionError, normalize_call, normalize_speaker, normalize_text


def test_normalizes_unicode_and_zero_width():
    assert normalize_text("ｒｉｓｋ\u200b-free   plan") == "risk-free plan"


def test_speaker_aliases():
    assert normalize_speaker("Assistant") == "agent" and normalize_speaker("USER") == "customer"


def test_unknown_speaker_rejected():
    with pytest.raises(IngestionError):
        normalize_call([{"speaker": "robot", "text": "hi"}])


def test_missing_text_rejected():
    with pytest.raises(IngestionError):
        normalize_call([{"speaker": "agent"}])


def test_non_list_rejected():
    with pytest.raises(IngestionError):
        normalize_call("not a list")


def test_oversized_turn_rejected():
    with pytest.raises(IngestionError):
        normalize_call([{"speaker": "agent", "text": "x" * 6000}])


def test_empty_transcript_flagged_not_error():
    n = normalize_call([{"speaker": "agent", "text": "   "}])
    assert n.empty and n.turns == []


def test_hash_is_stable_and_content_sensitive():
    a = normalize_call([{"speaker": "agent", "text": "hello"}]).transcript_hash
    assert a == normalize_call([{"speaker": "assistant", "text": " hello "}]).transcript_hash
    assert a != normalize_call([{"speaker": "agent", "text": "hello!"}]).transcript_hash
