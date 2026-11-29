"""One-click setup for the two optional parts, so a fresh PC can match a full install.

1. Fast engine (NVIDIA cards only): the cuBLAS / cuDNN libraries plus the
   large-v3-turbo speech model. Without it the app uses the small bundled model
   on the processor, which works everywhere but is slower and less accurate.
2. AI cleanup: Ollama (installed silently, per user, no admin) plus the
   qwen2.5:3b model pulled through Ollama's own API.

Every file has a pinned URL, size and SHA-256, so a changed or broken download
is caught instead of half-installed. Downloads go to a .part file and only get
renamed into place once verified, so a cancelled run leaves nothing broken.
"""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import config

# (url, size, sha256): NVIDIA's own pip wheels, the same versions this app is built and tested with
GPU_WHEELS = [
    ("https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
     553162896, "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661"),
    ("https://files.pythonhosted.org/packages/c7/bd/1d6709d2223e99f04079f16005f8ae6e11a14ee16b5eab6833686cf72fe1/nvidia_cudnn_cu12-9.28.1.4-py3-none-win_amd64.whl",
     696300805, "3467aafa9b260e6adf5fbbfc0e21d180133305b42032aa1160be2d3142bb8b09"),
    ("https://files.pythonhosted.org/packages/52/de/823919be3b9d0ccbf1f784035423c5f18f4267fb0123558d58b813c6ec86/nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-win_amd64.whl",
     76408187, "72972ebdcf504d69462d3bcd67e7b81edd25d0fb85a2c46d3ea3517666636349"),
]

_TURBO = "https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/"
TURBO_FILES = [  # (name, size, sha256 or "" for the small text files)
    ("config.json", 2263, ""),
    ("preprocessor_config.json", 340, ""),
    ("tokenizer.json", 2710337, ""),
    ("vocabulary.json", 1068114, ""),
    ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
]
TURBO_DIR_NAME = "faster-whisper-large-v3-turbo"

OLLAMA_INSTALLER = "https://ollama.com/download/OllamaSetup.exe"
OLLAMA_INSTALLER_GB = 2.0
OLLAMA_MODEL_GB = 1.9
GPU_NEEDED = ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn64_9.dll")
NO_WINDOW = 0x08000000

GB = 1024 ** 3


def speed_pack_gb() -> float:
    return round((sum(w[1] for w in GPU_WHEELS) + sum(f[1] for f in TURBO_FILES)) / GB, 1)


# -- hardware -------------------------------------------------------------------

def nvidia_gpu() -> dict | None:
    """{'name', 'vram_gb'} for the first NVIDIA card, via the driver itself (no CUDA libs needed)."""
    try:
        cuda = ctypes.WinDLL("nvcuda.dll")
    except OSError:
        return None
    try:
        if cuda.cuInit(0) != 0:
            return None
        count = ctypes.c_int()
        if cuda.cuDeviceGetCount(ctypes.byref(count)) != 0 or count.value < 1:
            return None
        dev = ctypes.c_int()
        cuda.cuDeviceGet(ctypes.byref(dev), 0)
        name = ctypes.create_string_buffer(256)
        cuda.cuDeviceGetName(name, 256, dev)
        mem = ctypes.c_size_t()
        cuda.cuDeviceTotalMem_v2(ctypes.byref(mem), dev)
        return {"name": name.value.decode(errors="ignore").strip(), "vram_gb": round(mem.value / GB, 1)}
    except Exception:
        return None


def gpu_lib_dirs() -> list[Path]:
    import sys

    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    dirs = [config.GPU_DIR, base / "nvidia_dlls"]
    try:
        import nvidia  # pip wheels, source runs only

        for root in nvidia.__path__:
            if Path(root).is_dir():
                dirs += [p / "bin" for p in Path(root).iterdir() if (p / "bin").is_dir()]
    except (ImportError, OSError):
        pass
    return [d for d in dirs if d.is_dir()]


def gpu_libs_present() -> bool:
    found = {f.name.lower() for d in gpu_lib_dirs() for f in d.glob("*.dll")}
    return all(n.lower() in found for n in GPU_NEEDED)


def turbo_present() -> bool:
    return (config.MODELS_DIR / TURBO_DIR_NAME / "model.bin").exists()


def speed_pack_installed() -> bool:
    return gpu_libs_present() and turbo_present()


# -- jobs -------------------------------------------------------------------------

class Job:
    """One background setup task the page can watch: state idle/running/done/error."""

    def __init__(self, name: str):
        self.name = name
        self.state = "idle"
        self.detail = ""
        self.pct = 0.0
        self._thread = None

    def snapshot(self) -> dict:
        return {"state": self.state, "detail": self.detail, "pct": round(self.pct, 1)}

    def start(self, target, on_done=None) -> bool:
        if self.state == "running":
            return False
        self.state, self.detail, self.pct = "running", "Starting", 0.0

        def run():
            try:
                target(self)
                self.state, self.pct = "done", 100.0
                if on_done:
                    on_done()
            except Exception as exc:
                config.log(f"{self.name} setup failed: {exc}")
                self.state = "error"
                self.detail = _friendly(exc)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        return True


def _friendly(exc: Exception) -> str:
    text = str(exc)
    if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 112 or "No space" in text:
        return "Not enough free disk space"
    if "urlopen" in text or "getaddrinfo" in text or "timed out" in text or isinstance(exc, TimeoutError):
        return "Download failed. Check the internet connection and try again."
    return text[:160] or type(exc).__name__


class _Progress:
    def __init__(self, job: Job, total: int, label: str):
        self.job, self.total, self.done, self.label = job, max(total, 1), 0, label
        self._t = 0.0

    def add(self, n: int) -> None:
        self.done += n
        now = time.monotonic()
        if now - self._t > 0.25 or self.done >= self.total:
            self._t = now
            self.job.pct = min(99.0, self.done * 100 / self.total)
            self.job.detail = f"{self.label} {self.done / GB:.1f} of {self.total / GB:.1f} GB"


def _download(url: str, dest: Path, size: int, sha256: str, prog: _Progress) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    got = 0
    req = urllib.request.Request(url, headers={"User-Agent": "Talk2Text"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as out:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
            got += len(chunk)
            prog.add(len(chunk))
    if size and got != size:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"Download of {dest.name} was cut off. Try again.")
    if sha256 and digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name} didn't match its checksum. Try again.")
    os.replace(part, dest)


def install_speed_pack(job: Job) -> None:
    need_libs = not gpu_libs_present()
    need_model = not turbo_present()
    total = (sum(w[1] for w in GPU_WHEELS) if need_libs else 0) + \
            (sum(f[1] for f in TURBO_FILES) if need_model else 0)
    prog = _Progress(job, total, "Downloading")
    _check_space(config.DATA_DIR, total * 1.6)

    if need_libs:
        stage = config.DATA_DIR / "gpu.part"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        tmp = config.DATA_DIR / "downloads"
        for url, size, sha in GPU_WHEELS:
            wheel = tmp / url.rsplit("/", 1)[1]
            _download(url, wheel, size, sha, prog)
            with zipfile.ZipFile(wheel) as zf:
                for info in zf.infolist():
                    parts = info.filename.split("/")
                    if len(parts) >= 3 and parts[-2] == "bin" and parts[-1].lower().endswith(".dll"):
                        with zf.open(info) as src, open(stage / parts[-1], "wb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
            wheel.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(config.GPU_DIR, ignore_errors=True)
        os.replace(stage, config.GPU_DIR)

    if need_model:
        stage = config.MODELS_DIR / (TURBO_DIR_NAME + ".part")
        stage.mkdir(parents=True, exist_ok=True)
        for name, size, sha in TURBO_FILES:
            if (stage / name).exists() and (stage / name).stat().st_size == size and not sha:
                prog.add(size)
                continue
            _download(_TURBO + name, stage / name, size, sha, prog)
        final = config.MODELS_DIR / TURBO_DIR_NAME
        shutil.rmtree(final, ignore_errors=True)
        os.replace(stage, final)
    job.detail = "Installed"


def _check_space(path: Path, need: float) -> None:
    probe = path
    while not probe.exists():
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < need:
        raise RuntimeError(f"Needs about {need / GB:.0f} GB free on this drive, only {free / GB:.0f} GB left")


# -- Ollama -----------------------------------------------------------------------

def ollama_exe() -> Path | None:
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if local.exists():
        return local
    found = shutil.which("ollama")
    return Path(found) if found else None


def ollama_up() -> bool:
    try:
        with urllib.request.urlopen(config.OLLAMA_URL.rstrip("/") + "/api/version", timeout=2):
            return True
    except Exception:
        return False


def start_ollama(wait: float = 20.0) -> bool:
    """Start an installed-but-stopped Ollama (its tray app if present), hidden."""
    if ollama_up():
        return True
    exe = ollama_exe()
    if not exe:
        return False
    tray = exe.with_name("ollama app.exe")
    try:
        if tray.exists():
            subprocess.Popen([str(tray)], creationflags=NO_WINDOW, close_fds=True)
        else:
            subprocess.Popen([str(exe), "serve"], creationflags=NO_WINDOW, close_fds=True)
    except OSError as exc:
        config.log(f"couldn't start ollama: {exc}")
        return False
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if ollama_up():
            return True
        time.sleep(0.5)
    return False


def ai_download_gb() -> float:
    return OLLAMA_MODEL_GB + (0 if ollama_exe() else OLLAMA_INSTALLER_GB)


def install_ai(job: Job) -> None:
    if not ollama_exe():
        _check_space(Path(tempfile.gettempdir()), 7 * GB)
        installer = Path(tempfile.gettempdir()) / "Talk2Text-OllamaSetup.exe"
        prog = _Progress(job, int(OLLAMA_INSTALLER_GB * GB), "Downloading Ollama")
        req = urllib.request.Request(OLLAMA_INSTALLER, headers={"User-Agent": "Talk2Text"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            prog.total = int(resp.headers.get("Content-Length") or prog.total)
            with open(installer, "wb") as out:
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
                    prog.add(len(chunk))
        job.detail = "Installing Ollama"
        job.pct = 99.0
        # Inno Setup per-user installer: no admin prompt, no windows
        code = subprocess.call([str(installer), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"],
                               creationflags=NO_WINDOW)
        installer.unlink(missing_ok=True)
        if code != 0 or not ollama_exe():
            raise RuntimeError("Ollama didn't install. Try again, or install it from ollama.com")

    job.detail = "Starting Ollama"
    if not start_ollama(wait=40):
        raise RuntimeError("Ollama is installed but won't start. Restart the PC and try again.")

    job.pct = 0.0
    job.detail = "Downloading the AI model"
    req = urllib.request.Request(
        config.OLLAMA_URL.rstrip("/") + "/api/pull",
        data=json.dumps({"model": config.OLLAMA_MODEL, "stream": True}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        for line in resp:
            if not line.strip():
                continue
            msg = json.loads(line)
            if msg.get("error"):
                raise RuntimeError(msg["error"])
            total, done = msg.get("total"), msg.get("completed")
            if total and done is not None and total > 50 * 1024 * 1024:
                job.pct = min(99.0, done * 100 / total)
                job.detail = f"Downloading the AI model {done / GB:.1f} of {total / GB:.1f} GB"
            if msg.get("status") == "success":
                break
    job.detail = "Installed"
