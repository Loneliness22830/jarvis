"""Модель на цьому комп'ютері: завантаження, вибір пристрою, запуск і зупинка llama.cpp."""
import hashlib, json, logging, os, secrets, shutil, socket, subprocess, threading, time, urllib.request, zipfile
from . import llm, models, paths, winapi

log = logging.getLogger("jarvis.local")
ENGINE = {"tag": "b13712", "url": "https://github.com/ggml-org/llama.cpp/releases/download/b13712/llama-b13712-bin-win-vulkan-x64.zip", "size": 31_192_005,
          "sha256": "af10159ab94a14ed420f0b47107d6e912bf9385e6729e8991a0d27692c9e865b"}
_HF = "https://huggingface.co/google/{0}/resolve/{1}/{2}"
MODELS = {
    "small": {"name": "Gemma 4 E2B", "file": "gemma-4-E2B_q4_0-it.gguf", "size": 3_349_516_256, "sha256": "fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634",
              "url": _HF.format("gemma-4-E2B-it-qat-q4_0-gguf", "675cff42a74c774d6cb76f76d8eacb49b48c9b93", "gemma-4-E2B_q4_0-it.gguf")},
    "medium": {"name": "Gemma 4 E4B", "file": "gemma-4-E4B_q4_0-it.gguf", "size": 5_154_941_280, "sha256": "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee",
               "url": _HF.format("gemma-4-E4B-it-qat-q4_0-gguf", "4b4a2c1d584be7264f87aac328a1bc739ce81b6c", "gemma-4-E4B_q4_0-it.gguf")},
}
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
        cmd = [str(self.exe), "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.ctx), "-np", "1", "--jinja", "--no-webui", "--slot-save-path", str(self.saved())]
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

    def saved(self):
        d = root() / "ready"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _post(self, path, body, timeout=600):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def prepare(self, system):
        """Читає сталу частину підказки заздалегідь і зберігає результат на диск: наступного разу це секунда, а не хвилина."""
        name = hashlib.sha256((self.model.name + self.device + str(self.ctx) + system).encode()).hexdigest()[:20] + ".bin"
        try:
            if (self.saved() / name).exists():
                self._post("/slots/0?action=restore", {"filename": name}, 60)
                return "restored"
        except (OSError, ValueError) as e:
            log.warning("slot restore: %s", e)
            (self.saved() / name).unlink(missing_ok=True)
        self._post("/v1/chat/completions", {"model": "local", "max_tokens": 1, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
                                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": "[now:"}]})
        try:
            for old in self.saved().glob("*.bin"):
                old.unlink()
            self._post("/slots/0?action=save", {"filename": name}, 60)
        except (OSError, ValueError) as e:
            log.warning("slot save: %s", e)
        return "read"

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
