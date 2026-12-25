"""Модель на цьому комп'ютері: завантаження, вибір пристрою, запуск і зупинка llama.cpp."""
import json, logging, os, secrets, shutil, socket, subprocess, threading, time, urllib.request, zipfile
from . import llm, models, paths, winapi

log = logging.getLogger("jarvis.local")
ENGINE = {"tag": "b13712", "url": "https://github.com/ggml-org/llama.cpp/releases/download/b13712/llama-b13712-bin-win-vulkan-x64.zip", "size": 31_192_005, "sha256": ""}
MODELS = {}
IDLE = 15 * 60                     # с без розмов, після яких модель звільняє пам'ять


def root():
    return paths.LOCAL / "ai"


def engine_dir():
    return root() / ("llama-" + ENGINE["tag"])


class Server:
    """Окремий процес llama-server, доступний лише з цього комп'ютера і лише з одноразовим ключем."""

    def __init__(self, exe, model, device="auto", ctx=8192):
        self.exe, self.model, self.device, self.ctx = exe, model, device, ctx
        self.proc = self.job = None

    def start(self, timeout=180):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]
        self.key = secrets.token_hex(16)
        cmd = [str(self.exe), "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.ctx), "-np", "1", "--jinja", "--no-webui"]
        if self.device == "cpu":
            cmd += ["--device", "none"]
        self.log = open(paths.LOCAL / "ai.log", "wb")
        kw = {"creationflags": 0x08000000 | 0x00004000} if winapi.WINDOWS else {}      # без вікна, нижчий пріоритет: ігри важливіші
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT, cwd=str(self.exe.parent),
                                     env={**os.environ, "LLAMA_API_KEY": self.key}, **kw)
        self.job = winapi.bind_child(self.proc) if winapi.WINDOWS else None
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise llm.LLMError("Модель не запустилася")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        return self
            except OSError:
                pass
            time.sleep(.2)
        self.stop()
        raise llm.LLMError("Модель завантажується надто довго")

    @property
    def config(self):
        return {"kind": "openai", "base": f"http://127.0.0.1:{self.port}/v1", "key": self.key, "model": "local", "local": True}

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc:
            self.log.close()
        self.proc = self.job = None
