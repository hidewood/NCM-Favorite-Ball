from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import requests

from .config import Config, DATA_DIR, project_root


class ApiServerManager:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.process: subprocess.Popen | None = None
        self.log_handle = None

    @property
    def node_exe(self) -> Path:
        return project_root() / ".runtime" / "node" / "node.exe"

    @property
    def api_dir(self) -> Path:
        return project_root() / "vendor" / "api-enhanced"

    def online(self) -> bool:
        try:
            response = requests.get(
                f"{self.config.api_base_url}/login/status",
                timeout=1.2,
            )
            return response.status_code < 500
        except Exception:
            return False

    def start(self, timeout: float = 35.0) -> None:
        if self.online():
            return

        if not self.node_exe.is_file():
            raise RuntimeError("便携 Node.js 不存在，请重新运行启动器修复依赖。")
        if not (self.api_dir / "app.js").is_file():
            raise RuntimeError("网易云 API 项目不存在，请重新运行启动器修复依赖。")

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_path = DATA_DIR / "api.log"
        self.log_handle = open(log_path, "ab", buffering=0)

        env = os.environ.copy()
        env["PORT"] = str(self.config.api_port)
        env["HOST"] = "127.0.0.1"
        env.setdefault("NO_PROXY", "127.0.0.1,localhost")

        self.process = subprocess.Popen(
            [str(self.node_exe), "app.js"],
            cwd=str(self.api_dir),
            env=env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.online():
                return
            if self.process.poll() is not None:
                break
            time.sleep(0.35)

        tail = ""
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
            tail = "\n".join(text.splitlines()[-12:])
        except Exception:
            pass

        raise RuntimeError(
            "本地网易云收藏服务启动失败。"
            + (f"\n\n最后日志：\n{tail}" if tail else "")
        )

    def stop(self) -> None:
        process = self.process
        self.process = None

        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=3)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except Exception:
                pass
            self.log_handle = None
