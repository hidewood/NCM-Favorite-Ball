from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def main() -> int:
    root_text = str(ROOT)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)

    from app.cloudmusic_control import is_cdp_ready, launch_with_cdp
    from app.config import Config
    from app.process_watcher import is_netease_running

    config = Config()

    # The integrated shortcut is designed for the common case where the user
    # is opening CloudMusic now. If it is not running, launch it correctly from
    # the very beginning, so there is no visible close/reopen cycle.
    if not is_netease_running() and not is_cdp_ready(config.cdp_port):
        try:
            launch_with_cdp(config)
        except Exception:
            # The normal app UI will surface any remaining recognition error.
            pass

    pythonw = ROOT / '.runtime' / 'python' / 'pythonw.exe'
    launcher = ROOT / 'launcher.py'

    subprocess.Popen(
        [str(pythonw), str(launcher)],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
