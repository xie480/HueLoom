"""Local ComfyUI health and explicitly requested recovery; never auto-restart."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import threading
import time

import requests
from bridge import HOME, ROOT, URL

LOCK = threading.Lock()
LAUNCH = None
LAUNCHED_AT = 0.0
START_GRACE = 120
EXE = ROOT.parent / "python_embeded/python.exe"
OBSERVED_OUTPUT = None


def port_open():
    """Probe only the configured local ComfyUI port."""
    try:
        with socket.create_connection(("127.0.0.1", 8188), timeout=0.3):
            return True
    except OSError:
        return False


def health():
    """Report actual API response without storing prompts or system metadata."""
    global OBSERVED_OUTPUT
    checked = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        response = requests.get(URL + "/system_stats", timeout=(0.8, 1.5), allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        system = data.get("system")
        if not isinstance(system, dict) or "devices" not in data:
            raise ValueError("Unexpected service response")
        argv = system.get("argv", [])
        if "--output-directory" in argv:
            index = argv.index("--output-directory") + 1
            if index < len(argv) and Path(argv[index]).is_absolute():
                OBSERVED_OUTPUT = Path(argv[index])
        return dict(state="connected", checked=checked, version=system.get("comfyui_version", ""), can_restart=False)
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        if LAUNCH is not None and LAUNCH.poll() is None and time.monotonic() - LAUNCHED_AT < START_GRACE:
            state = "starting"
        else:
            state = "unresponsive" if port_open() else "offline"
        return dict(state=state, checked=checked, can_restart=state != "starting")


def processes():
    """Inspect only matching portable ComfyUI Python processes; never launch or kill by name."""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
         "Select-Object ProcessId,ExecutablePath,CommandLine,CreationDate | ConvertTo-Json -Compress"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True,
    )
    rows = json.loads(result.stdout) if result.stdout.strip() else []
    rows = rows if isinstance(rows, list) else [rows]
    return [
        (int(row["ProcessId"]), str(row.get("CreationDate")))
        for row in rows if row.get("ExecutablePath")
        and Path(row["ExecutablePath"]).resolve() == EXE.resolve()
        and re.search(r"ComfyUI[\\/]main\.py", row.get("CommandLine") or "", re.I)
    ]


def port_owners():
    """Identify any listening PID on 8188; refuse ambiguous or unrelated listeners."""
    result = subprocess.run(
        ["netstat.exe", "-ano", "-p", "tcp"], capture_output=True,
        timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True,
    )
    # The launcher enables PYTHONUTF8, but localized netstat emits OEM/ANSI
    # bytes. Only ASCII TCP addresses, states and PIDs are used here.
    if not result.stdout or not result.stdout.strip():
        raise ValueError("Unable to verify the owners of port 8188")
    output = result.stdout.decode("ascii", errors="replace")
    return {
        int(fields[-1]) for line in output.splitlines()
        if len(fields := line.split()) >= 5 and fields[0] == "TCP"
        and fields[1].endswith(":8188") and fields[-2] == "LISTENING"
    }


def output_directory():
    """Preserve the configured or last observed output directory, never change it silently."""
    value = os.getenv("HUE_COMFY_OUTPUT_DIR")
    legacy = Path(r"D:\Codex\ComicStudio\output")
    default = legacy if legacy.is_dir() else ROOT / "output"
    path = Path(value) if value else OBSERVED_OUTPUT or default
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("\u8bf7\u6838\u5bf9 HUE_COMFY_OUTPUT_DIR \u6216\u539f ComfyUI \u8f93\u51fa\u76ee\u5f55")
    return path


def recover(confirmed, start_only=False):
    """Start on request; only an explicit recovery action may terminate an existing process."""
    global LAUNCH, LAUNCHED_AT
    if confirmed is not True:
        raise ValueError("\u8bf7\u5148\u786e\u8ba4\u6062\u590d ComfyUI")
    with LOCK:
        status = health()
        if status["state"] in ("connected", "starting"):
            return status
        if not EXE.is_file() or not (ROOT / "main.py").is_file():
            raise ValueError("\u672a\u627e\u5230\u4fbf\u643a\u7248 ComfyUI \u6267\u884c\u7a0b\u5e8f")
        output = output_directory()
        matches = processes()
        owners = port_owners()
        if len(matches) > 1 or (owners and (not matches or owners != {matches[0][0]})):
            raise ValueError("8188 \u7aef\u53e3\u88ab\u5176\u4ed6\u8fdb\u7a0b\u6216\u591a\u4e2a ComfyUI \u5360\u7528\uff0c\u8bf7\u624b\u52a8\u6838\u5bf9")
        if port_open() and not owners:
            raise ValueError("\u7aef\u53e3\u5df2\u6253\u5f00\u4f46\u6700\u7ec8\u6240\u6709\u8005\u4e0d\u660e\uff0c\u4e0d\u6267\u884c\u91cd\u542f")
        if matches and start_only:
            # Launcher auto-start never terminates another process, even if it is not ready.
            return dict(status, detail="Existing ComfyUI process left running")
        if matches:
            # A late successful response always wins over a restart request.
            if health()["state"] == "connected":
                return health()
            if processes() != matches:
                raise ValueError("ComfyUI \u8fdb\u7a0b\u5df2\u53d8\u66f4\uff0c\u8bf7\u91cd\u65b0\u68c0\u6d4b")
            os.kill(matches[0][0], signal.SIGTERM)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if not processes() and not port_open():
                    break
                time.sleep(0.3)
            else:
                raise ValueError("\u539f ComfyUI \u8fdb\u7a0b\u672a\u9000\u51fa\uff0c\u4e0d\u91cd\u590d\u542f\u52a8")
        if port_open() or processes():
            raise ValueError("\u5df2\u6709 ComfyUI \u6216 8188 \u76d1\u542c\u8fdb\u7a0b\uff0c\u4e0d\u91cd\u590d\u542f\u52a8")
        logs = HOME / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "comfyui-recovery.log").open("ab") as log:
            LAUNCH = subprocess.Popen(
                [str(EXE), "-s", str(ROOT / "main.py"), "--windows-standalone-build",
                 "--disable-auto-launch", "--output-directory", str(output)],
                cwd=str(ROOT.parent), stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            LAUNCHED_AT = time.monotonic()
        return dict(state="starting", checked=datetime.now().astimezone().isoformat(timespec="seconds"),
                    can_restart=False)


def queue_idle():
    """Unknown or malformed queue state is never treated as idle."""
    try:
        response = requests.get(URL + "/queue", timeout=(0.8, 1.5), allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        return (isinstance(data, dict) and data.get("queue_running") == []
                and data.get("queue_pending") == [])
    except (requests.RequestException, ValueError, TypeError):
        return False


def stop_when_idle():
    """Stop only the verified portable ComfyUI listener after its queue drains."""
    with LOCK:
        matches = processes()
        owners = port_owners()
        if not matches and not owners:
            return not port_open()
        if len(matches) != 1 or owners != {matches[0][0]} or not queue_idle():
            return False
        # Recheck creation identity, port ownership and actual queue immediately before termination.
        if processes() != matches or port_owners() != owners or not queue_idle():
            return False
        os.kill(matches[0][0], signal.SIGTERM)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if not processes() and not port_open():
                return True
            time.sleep(0.3)
        return False
