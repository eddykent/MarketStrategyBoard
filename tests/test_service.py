"""The logon launcher: runs serve without a browser, logs to a file, dev key only when asked."""

import ast

from marketstrategyboard import service


def test_launcher_contents(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_data_dir", lambda: tmp_path)
    p = service.write_launcher(8765, dev_key=False, cwd=tmp_path)
    text = p.read_text(encoding="utf-8")
    ast.parse(text)                                                   # valid Python
    assert '"--no-browser"' in text and '"8765"' in text and "server.log" in text
    assert "DEV_KEY" not in text
    assert "DEV_KEY" in service.write_launcher(8765, dev_key=True, cwd=tmp_path).read_text(encoding="utf-8")
