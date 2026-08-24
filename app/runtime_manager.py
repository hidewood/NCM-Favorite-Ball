from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

import psutil
import requests

from .config import Config, DATA_DIR, project_root


API_PROCESS_FILE = DATA_DIR / "api_server.json"
API_LOG_MAX_BYTES = 5 * 1024 * 1024
API_LOG_BACKUPS = 2
_COOKIE_QUERY_RE = re.compile(
    rb"([?&]cookie=)[^&\r\n]*",
    flags=re.IGNORECASE,
)


class ApiServerManager:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.process: subprocess.Popen | None = None
        self.owned_pid: int | None = None
        self.log_handle = None

        # Local readiness checks must never be routed through a system proxy.
        self.http = requests.Session()
        self.http.trust_env = False

    @property
    def node_exe(self) -> Path:
        return project_root() / ".runtime" / "node" / "node.exe"

    @property
    def api_dir(self) -> Path:
        return project_root() / "vendor" / "api-enhanced"

    def online(self) -> bool:
        try:
            response = self.http.get(
                f"{self.config.api_base_url}/login/status",
                timeout=1.2,
            )
            return response.status_code < 500
        except Exception:
            return False

    @staticmethod
    def _path_key(path: str | Path) -> str:
        try:
            return str(Path(path).resolve()).casefold()
        except Exception:
            return str(path).casefold()

    def _server_fingerprint(self) -> str:
        digest = hashlib.sha256()
        for name in ("app.js", "server.js", "package.json"):
            path = self.api_dir / name
            digest.update(name.encode("ascii"))
            try:
                digest.update(path.read_bytes())
            except OSError:
                digest.update(b"missing")
        return digest.hexdigest()

    def _process_matches_project(self, pid: int) -> bool:
        try:
            process = psutil.Process(int(pid))
            if self._path_key(process.exe()) != self._path_key(self.node_exe):
                return False
            if self._path_key(process.cwd()) != self._path_key(self.api_dir):
                return False
            return any(
                Path(str(arg)).name.casefold() == "app.js"
                for arg in process.cmdline()[1:]
            )
        except (psutil.Error, OSError, ValueError):
            return False

    def _listener_pid(self) -> int | None:
        try:
            for connection in psutil.net_connections(kind="tcp"):
                if connection.status != psutil.CONN_LISTEN or not connection.laddr:
                    continue
                if int(connection.laddr.port) != int(self.config.api_port):
                    continue
                if connection.pid:
                    return int(connection.pid)
        except (psutil.Error, OSError, ValueError):
            return None
        return None

    @staticmethod
    def _read_process_file() -> dict:
        try:
            payload = json.loads(API_PROCESS_FILE.read_text(encoding="utf-8"))
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}

    def _write_process_file(self, pid: int) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "pid": int(pid),
            "node": str(self.node_exe),
            "api_dir": str(self.api_dir),
            "fingerprint": self._server_fingerprint(),
            "started_at": time.time(),
        }
        temporary = API_PROCESS_FILE.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, API_PROCESS_FILE)

    @staticmethod
    def _remove_process_file(pid: int | None = None) -> None:
        if pid is not None:
            payload = ApiServerManager._read_process_file()
            try:
                if int(payload.get("pid") or 0) not in (0, int(pid)):
                    return
            except (TypeError, ValueError):
                return
        try:
            API_PROCESS_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    @staticmethod
    def _terminate_pid(pid: int) -> None:
        try:
            process = psutil.Process(int(pid))
            process.terminate()
            try:
                process.wait(timeout=3.0)
            except psutil.TimeoutExpired:
                process.kill()
                process.wait(timeout=2.0)
        except psutil.NoSuchProcess:
            pass

    @staticmethod
    def _sanitize_log(path: Path) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            return
        sanitized = _COOKIE_QUERY_RE.sub(rb"\1[REDACTED]", data)
        if sanitized == data:
            return

        temporary = path.with_name(path.name + ".sanitize.tmp")
        try:
            temporary.write_bytes(sanitized)
            os.replace(temporary, path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @classmethod
    def _maintain_logs(cls, log_path: Path) -> None:
        for index in range(API_LOG_BACKUPS, 0, -1):
            cls._sanitize_log(log_path.with_name(f"{log_path.name}.{index}"))
        cls._sanitize_log(log_path)

        try:
            if not log_path.is_file() or log_path.stat().st_size < API_LOG_MAX_BYTES:
                return
        except OSError:
            return

        oldest = log_path.with_name(f"{log_path.name}.{API_LOG_BACKUPS}")
        try:
            oldest.unlink(missing_ok=True)
        except OSError:
            pass

        for index in range(API_LOG_BACKUPS - 1, 0, -1):
            source = log_path.with_name(f"{log_path.name}.{index}")
            target = log_path.with_name(f"{log_path.name}.{index + 1}")
            try:
                if source.is_file():
                    os.replace(source, target)
            except OSError:
                pass

        try:
            os.replace(log_path, log_path.with_name(f"{log_path.name}.1"))
        except OSError:
            pass

    def _prepare_existing_server(self) -> bool:
        listener_pid = self._listener_pid()
        if listener_pid is None:
            marker = self._read_process_file()
            try:
                marker_pid = int(marker.get("pid") or 0)
            except (TypeError, ValueError):
                marker_pid = 0
            if marker_pid and self._process_matches_project(marker_pid):
                # The configured port changed, or a previous start never
                # reached the listening state. Do not leave that sidecar
                # orphaned while spawning another one.
                self._terminate_pid(marker_pid)
                self._remove_process_file(marker_pid)
            elif marker_pid and not psutil.pid_exists(marker_pid):
                self._remove_process_file(marker_pid)
            return False

        if not self._process_matches_project(listener_pid):
            raise RuntimeError(
                f"本地端口 {self.config.api_port} 已被其他程序占用，"
                "未启动网易云收藏服务。"
            )

        marker = self._read_process_file()
        try:
            marker_pid = int(marker.get("pid") or 0)
        except (TypeError, ValueError):
            marker_pid = 0
        same_version = (
            marker_pid == listener_pid
            and str(marker.get("fingerprint") or "") == self._server_fingerprint()
        )
        if same_version and self.online():
            self.owned_pid = listener_pid
            return True

        # Exact executable/cwd/command validation above makes this either a
        # legacy instance or an older build of our own sidecar.
        self._terminate_pid(listener_pid)
        self._remove_process_file(listener_pid)
        return False

    def start(self, timeout: float = 60.0) -> None:
        if not self.node_exe.is_file():
            raise RuntimeError("便携 Node.js 不存在，请重新运行启动器修复依赖。")
        if not (self.api_dir / "app.js").is_file():
            raise RuntimeError("网易云 API 项目不存在，请重新运行启动器修复依赖。")

        if self._prepare_existing_server():
            return

        self.stop()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_path = DATA_DIR / "api.log"
        self._maintain_logs(log_path)
        self.log_handle = open(log_path, "ab", buffering=0)

        env = os.environ.copy()
        env["PORT"] = str(self.config.api_port)
        env["HOST"] = "127.0.0.1"

        for key in ("NO_PROXY", "no_proxy"):
            current = str(env.get(key) or "")
            local = "127.0.0.1,localhost"
            env[key] = f"{local},{current}" if current else local

        self.process = subprocess.Popen(
            [str(self.node_exe), "app.js"],
            cwd=str(self.api_dir),
            env=env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.owned_pid = int(self.process.pid)
        self._write_process_file(self.owned_pid)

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

        return_code = self.process.poll() if self.process is not None else None
        self.stop()

        detail = ""
        if return_code is not None:
            detail += f"\nNode 进程退出码：{return_code}"
        if tail:
            detail += f"\n\n最后日志：\n{tail}"
        raise RuntimeError("本地网易云收藏服务启动失败。" + detail)

    def stop(self) -> None:
        process = self.process
        pid = self.owned_pid
        self.process = None
        self.owned_pid = None

        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=3)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
        elif pid is not None and self._process_matches_project(pid):
            self._terminate_pid(pid)

        if pid is not None:
            self._remove_process_file(pid)

        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except Exception:
                pass
            self.log_handle = None
