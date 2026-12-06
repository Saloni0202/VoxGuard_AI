import logging

from src.services.pii_detector import detect_pii, mask_text, mask_turns
from src.utils.logging_utils import PIIRedactingFilter


def test_email_phone_pan_aadhaar_masked():
    t, f = mask_text("Mail a.b@x.com, call 9876543210, PAN ABCDE1234F, Aadhaar 1234 5678 9012")
    assert "[EMAIL]" in t and "[PHONE]" in t and "[PAN]" in t and "[AADHAAR]" in t
    for raw in ("a.b@x.com", "9876543210", "ABCDE1234F", "1234 5678 9012"):
        assert raw not in t


def test_card_requires_luhn():
    assert [x.type for x in detect_pii("card 4111 1111 1111 1111")] == ["CARD"]
    assert detect_pii("number 1234 5678 9012 3456") == [] or all(x.type != "CARD" for x in detect_pii("number 1234 5678 9012 3456"))


def test_account_number_context():
    t, _ = mask_text("My account number is 123456789012")
    assert "123456789012" not in t


def test_mask_turns_counts_without_raw_values():
    masked, counts = mask_turns([{"idx": 0, "speaker": "customer", "text": "PAN ABCDE1234F"}])
    assert counts == {"PAN": 1} and "ABCDE1234F" not in str(masked) + str(counts)


def test_no_pii_text_unchanged():
    assert mask_text("Your balance is fine.")[0] == "Your balance is fine."


def test_log_filter_redacts():
    rec = logging.LogRecord("x", logging.INFO, "", 0, "user ABCDE1234F said %s", ("a@b.com",), None)
    PIIRedactingFilter().filter(rec)
    assert "ABCDE1234F" not in rec.getMessage() and "a@b.com" not in rec.getMessage()
