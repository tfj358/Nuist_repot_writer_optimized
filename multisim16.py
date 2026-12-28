"""Isolate NI automation from interactive sessions. Only host-generated decks."""

import os
import re
import subprocess
import threading
from pathlib import Path

from bench14 import require

LOCK = threading.Lock()
SCRIPT = Path(__file__).resolve().parent / "tools/ms16.ps1"


def helper():
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CLASSES_ROOT,
            r"MultisimInterface.MultisimApp\CLSID",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_32KEY,
        ) as k:
            clsid = winreg.QueryValue(k, None)
        with winreg.OpenKey(
            winreg.HKEY_CLASSES_ROOT,
            "CLSID\\" + clsid + "\\InprocServer32",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_32KEY,
        ) as k:
            if not Path(winreg.QueryValue(k, None)).is_file():
                return None
    except OSError:
        return None
    exe = (
        Path(os.environ["SystemRoot"])
        / "SysWOW64/WindowsPowerShell/v1.0/powershell.exe"
    )
    if exe.is_file():
        return exe


def read_raw(path, cols):
    from nonlinear import array

    np = array()
    require(
        path.is_file() and path.stat().st_size < 110_000_000,
        "Multisim 未返回有效采样文件",
    )
    text = path.read_text("ascii", errors="replace")
    head, sep, body = text.partition("Values:")
    require(
        sep and "Transient Analysis" in head and "Flags: real" in head,
        "Multisim 数据不是瞬态实数采样",
    )
    headers = []
    for line in head.split("Variables:\n")[-1].strip().splitlines():
        key = line.split()[-1].lower()
        if key.startswith("v("):
            key = key[2:-1]
        headers.append(key)
    require(set(cols) <= set(headers), "Multisim 缺少测量节点")
    rows = np.fromstring(body, sep=" ").reshape((-1, len(headers) + 1))
    require(
        len(rows) == int(re.search(r"No. Points:\s*(\d+)", head)[1])
        and np.all(rows[:, 0] == np.arange(len(rows))),
        "Multisim 记录截断",
    )
    return rows[:, [1 + headers.index(c) for c in cols]]


def execute(t, cwd, net, cols, exe, log):
    # NewFile and Connect on a private COM object, never OpenFile on user work.
    require(exe and exe == helper(), "未找到 Multisim 32 位接口")
    require(
        re.fullmatch(r"[A-Za-z]:\\[A-Za-z0-9_.\\-]+", str(cwd)),
        "Multisim 临时路径不兼容",
    )
    deck, cmd = net.split(".control\n")
    tran = next(x for x in cmd.splitlines() if x.startswith("tran "))
    deck = "* " + deck + "." + tran + "\n.end\n"
    (cwd / "network.cir").write_text(deck, "ascii")
    (cwd / "commands.txt").write_text(
        f"source {cwd}\\network.cir\nrun\nset filetype=ascii\nwrite {cwd}\\data.raw all\n",
        "ascii",
    )
    with LOCK:
        if t.run.cancel_requested:
            raise InterruptedError
        p = subprocess.run(
            [
                exe,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                SCRIPT.read_text("ascii"),
            ],
            cwd=cwd,
            capture_output=True,
            timeout=70,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        src = cwd / "simulation.log"
        out = src.read_bytes() if src.is_file() else b""
        log.write_bytes(p.stdout + p.stderr + out)
        if t.run.cancel_requested:
            raise InterruptedError
        require(
            not p.returncode
            and not re.search(rb"(?im)^\s*(error:|fatal|.*aborted)", out),
            "Multisim 执行失败，见日志",
        )
        data = read_raw(cwd / "data.raw", cols)
        from nonlinear import array

        array().savetxt(cwd / "data.txt", data, fmt="%.13g")
    return deck
