"""The server's log keeps real errors visible: Windows' harmless connection-reset tracebacks are dropped (2 Dec 2026)."""
import logging

from marketstrategyboard.__main__ import QuietConnectionResets


def _record(msg, exc):
    try:
        raise exc
    except Exception as e:
        return logging.LogRecord("asyncio", logging.ERROR, __file__, 1, msg, None, (type(e), e, e.__traceback__))


def test_connection_resets_are_dropped_and_real_errors_kept():
    f = QuietConnectionResets()
    assert not f.filter(_record("Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
                                ConnectionResetError(10054, "forcibly closed")))
    assert f.filter(_record("Exception in callback something_else()", ConnectionResetError(10054, "x")))
    assert f.filter(_record("Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
                            ValueError("a real bug")))
    assert f.filter(logging.LogRecord("asyncio", logging.WARNING, __file__, 1, "no exception", None, None))


def test_every_log_line_has_its_time():
    """Kept #284 (2 Dec 2026): old errors in logs\\server.log couldn't be told from new ones."""
    import io
    import logging
    import re
    import warnings
    from marketstrategyboard.__main__ import setup_logging, uvicorn_log_config
    root = logging.getLogger()
    before = root.handlers[:], root.level
    out = io.StringIO()
    try:
        setup_logging(out)
        logging.getLogger("marketstrategyboard.test").warning("something went wrong")
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.warn("divide by zero")
    finally:
        logging.captureWarnings(False)
        root.handlers[:] = before[0]
        root.setLevel(before[1])
    lines = [x for x in out.getvalue().splitlines() if x.strip()]
    stamp = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} WARNING ")
    # each record's own line starts with the time (a warning's second line repeats its source line, as always)
    assert any(stamp.match(x) and "something went wrong" in x for x in lines)
    assert any(stamp.match(x) and "py.warnings" in x and "divide by zero" in x for x in lines)
    assert all(f["fmt"].startswith("%(asctime)s ") for f in uvicorn_log_config()["formatters"].values())

