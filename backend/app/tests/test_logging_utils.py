import logging

from uvicorn.logging import AccessFormatter

from app.core.logging_utils import RedactingFormatter


def test_redacting_formatter_preserves_uvicorn_access_fields_and_redacts_pii():
    formatter = RedactingFormatter(
        AccessFormatter(
            '%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s'
        )
    )
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/users/operator@example.com", "1.1", 200),
        None,
    )

    rendered = formatter.format(record)

    assert "INFO" in rendered
    assert "200" in rendered
    assert "[REDACTED_EMAIL]" in rendered
    assert "operator@example.com" not in rendered
