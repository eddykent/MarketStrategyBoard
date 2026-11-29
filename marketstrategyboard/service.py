"""Start the board when you log on, in the background, with no window (Windows).

    python -m marketstrategyboard service install [--port 8765] [--dev-key]
    python -m marketstrategyboard service status
    python -m marketstrategyboard service start | stop | remove

`install` writes a small launcher (launcher.pyw in the data folder) and a Task Scheduler task that runs it with
pythonw.exe 1 minute after logon (or a Startup-folder shortcut if Task Scheduler says no). The launcher:
  * runs in the folder you installed from, so a settings.toml there is used (as when you run it by hand),
  * sends output to logs/server.log in the data folder (pythonw has no console),
  * never opens a browser.
`--dev-key` (development only) also unlocks the backtest add-on's development licence in the launcher.
Closing the browser page never stops the server; `service stop` (or logging off) does.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

TASK = "MarketStrategyBoard"
DEFAULT_PORT = 8765

LAUNCHER = '''# Written by "python -m marketstrategyboard service install". Safe to delete (then run install again).
import os, sys
from pathlib import Path
os.chdir({cwd!r})
{dev}# The guard matters: the finder's worker processes re-import this file on Windows; without it each would
# start another server (2026-11-29, Kept #78).
if __name__ == "__main__":
    log = Path({log!r})
    log.parent.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    from marketstrategyboard.__main__ import main
    sys.exit(main(["serve", "--port", "{port}", "--no-browser"]))
'''


def _data_dir() -> Path:
    from marketstrategyboard.config import load_settings
    try:
        return Path(load_settings().cache_folder)
    except Exception:
        from platformdirs import user_data_dir
        return Path(user_data_dir("MarketStrategyBoard", appauthor=False))


def launcher_path() -> Path:
    return _data_dir() / "launcher.pyw"


def log_path() -> Path:
    return _data_dir() / "logs" / "server.log"


def _pythonw() -> Path:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def write_launcher(port: int, dev_key: bool, cwd: Path | None = None) -> Path:
    p = launcher_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    dev = 'os.environ.setdefault("MARKETSTRATEGYBOARD_BACKTEST_DEV_KEY", "dev")\n' if dev_key else ""
    p.write_text(LAUNCHER.format(cwd=str(cwd or Path.cwd()), dev=dev, log=str(log_path()), port=port),
                 encoding="utf-8")
    return p


def command() -> str:
    return f'"{_pythonw()}" "{launcher_path()}"'


def _run(args: list[str]) -> tuple[int, str]:
    r = subprocess.run(args, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def _windows_only() -> None:
    if os.name != "nt":
        raise SystemExit("The service command uses Windows. Elsewhere use cron or systemd with: "
                         "python -m marketstrategyboard serve --no-browser")


def startup_shortcut() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "MarketStrategyBoard.lnk"


def _make_shortcut() -> Path:
    lnk = startup_shortcut()
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
          "$s.TargetPath=$env:EXE;$s.Arguments=$env:ARGS;$s.WindowStyle=7;$s.Save()")
    env = {**os.environ, "LNK": str(lnk), "EXE": str(_pythonw()), "ARGS": f'"{launcher_path()}"'}
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, env=env)
    if r.returncode != 0 or not lnk.exists():
        raise SystemExit(f"Couldn't make the Startup shortcut: {(r.stderr or r.stdout).strip()}")
    return lnk


def install(port: int = DEFAULT_PORT, dev_key: bool = False) -> str:
    _windows_only()
    write_launcher(port, dev_key)
    code, out = _run(["schtasks", "/Create", "/TN", TASK, "/SC", "ONLOGON", "/DELAY", "0001:00",
                      "/TR", command(), "/RL", "LIMITED", "/F"])
    where = (f"  launcher: {launcher_path()} (runs in {Path.cwd()})\n  log:      {log_path()}"
             + ("\n  backtest add-on: development key on" if dev_key else ""))
    if code == 0:
        return f"Task '{TASK}' created: the board starts 1 minute after you log on, without a window.\n{where}"
    lnk = _make_shortcut()
    return (f"Task Scheduler said no ({out.splitlines()[-1] if out else 'access denied'}), so a Startup shortcut "
            f"was made instead:\n  {lnk}\n{where}")


def remove() -> str:
    _windows_only()
    msgs = []
    if _run(["schtasks", "/Delete", "/TN", TASK, "/F"])[0] == 0:
        msgs.append(f"Task '{TASK}' removed.")
    if startup_shortcut().exists():
        startup_shortcut().unlink()
        msgs.append("Startup shortcut removed.")
    return " ".join(msgs) or "Nothing to remove."


def listening(port: int = DEFAULT_PORT) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _server_pids() -> list[int]:
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' or Name='pythonw.exe'\" | "
          "Where-Object { $_.CommandLine -like '*marketstrategyboard*serve*' -or $_.CommandLine -like '*launcher.pyw*' } | "
          "ForEach-Object { $_.ProcessId }")
    code, out = _run(["powershell", "-NoProfile", "-Command", ps])
    return [int(x) for x in out.split() if x.isdigit() and int(x) != os.getpid()] if code == 0 else []


def status(port: int = DEFAULT_PORT) -> str:
    _windows_only()
    code, out = _run(["schtasks", "/Query", "/TN", TASK, "/V", "/FO", "LIST"])
    if code == 0:
        info = {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in out.splitlines())}
        how = f"Task '{TASK}': {info.get('Status', '?')}, last run {info.get('Last Run Time', '?')}"
    elif startup_shortcut().exists():
        how = f"Starts at logon via the Startup shortcut: {startup_shortcut()}"
    else:
        how = "Doesn't start at logon yet. Set it up with: python -m marketstrategyboard service install"
    now = f"Server running now on http://127.0.0.1:{port}" if listening(port) else f"No server on port {port} now."
    return f"{how}\n{now}"


def start(port: int = DEFAULT_PORT) -> str:
    _windows_only()
    if listening(port):
        return f"Already running at http://127.0.0.1:{port}."
    if not launcher_path().exists():
        raise SystemExit("Not installed yet: python -m marketstrategyboard service install")
    subprocess.Popen([str(_pythonw()), str(launcher_path())],
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    return f"Started. The dashboard is at http://127.0.0.1:{port} in about half a minute (it loads the candles first)."


def stop() -> str:
    _windows_only()
    pids = _server_pids()
    if not pids:
        return "No server is running."
    for pid in pids:
        _run(["taskkill", "/PID", str(pid), "/F"])
    return f"Stopped the server (process {', '.join(map(str, pids))})."
