"""I10: sensitive personal data must not appear in application logs."""
import logging

from ..services.pii_detector import mask_text


class PIIRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        record.msg = mask_text(msg)[0]
        record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if not any(isinstance(f, PIIRedactingFilter) for f in root.filters):
        root.addFilter(PIIRedactingFilter())
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for h in root.handlers:
        if not any(isinstance(f, PIIRedactingFilter) for f in h.filters):
            h.addFilter(PIIRedactingFilter())
