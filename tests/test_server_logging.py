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
