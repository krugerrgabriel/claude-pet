"""Traz para frente a janela do terminal onde a sessão do Claude Code está rodando
(Linux: X11 + wmctrl; Windows: ver winsys.focus_session).

No Wayland o wmctrl só enxerga janelas XWayland. Se o Claude roda no terminal de uma IDE JetBrains
(nativa Wayland), chama o lançador da IDE com a pasta do projeto: ela traz a janela daquele projeto pra frente."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def _ancestors(pid: int) -> list[int]:
    chain = []
    while pid > 1 and len(chain) < 30:
        chain.append(pid)
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


JETBRAINS = ("rubymine", "idea", "pycharm", "webstorm", "goland", "phpstorm", "clion", "datagrip", "rider",
             "rustrover", "android-studio", "studio")


def _jetbrains_focus(chain: list[int]) -> bool:
    """Ancestral é uma IDE JetBrains? Roda `<ide> <raiz do projeto>`, que foca a janela já aberta."""
    if not chain:
        return False
    try:
        cwd = Path(f"/proc/{chain[0]}/cwd").resolve()
    except OSError:
        return False
    root = next((d for d in (cwd, *cwd.parents) if (d / ".idea").is_dir()), None)
    if root is None:   # sem .idea: o lançador abriria um projeto novo em vez de focar
        return False
    for pid in chain[1:]:
        try:
            exe = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0].decode()
        except (OSError, UnicodeDecodeError):
            continue
        if Path(exe).name in JETBRAINS and Path(exe).is_file():
            try:
                subprocess.Popen([exe, str(root)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
                return True
            except OSError:
                return False
    return False


def focus_session(claude_pid: int, project: str = "") -> bool:
    if os.name == "nt":
        from .winsys import focus_session as win_focus
        return win_focus(claude_pid, project)
    if claude_pid <= 0:
        return False
    chain = _ancestors(claude_pid)
    if not shutil.which("wmctrl"):
        return _jetbrains_focus(chain)
    try:
        out = subprocess.run(["wmctrl", "-lp"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return _jetbrains_focus(chain)

    rank = {pid: i for i, pid in enumerate(chain)}  # mais perto do claude = melhor
    candidates = []
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4:
            continue
        win_id, _desk, pid_s = parts[0], parts[1], parts[2]
        title = parts[4] if len(parts) > 4 else ""
        try:
            pid = int(pid_s)
        except ValueError:
            continue
        if pid in rank:
            title_bonus = 0 if project and project.lower() in title.lower() else 1
            candidates.append((rank[pid], title_bonus, win_id))
    if not candidates:
        return _jetbrains_focus(chain)
    candidates.sort()
    try:
        subprocess.run(["wmctrl", "-ia", candidates[0][2]], timeout=2)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
