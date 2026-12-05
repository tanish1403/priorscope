"""RAM detection without extra dependencies, and model-size guidance."""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
from pathlib import Path


def total_ram_gb() -> float | None:
    try:
        system = platform.system()
        if system == "Linux":
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024 / 1024, 1)
        elif system == "Darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            return round(int(out.stdout.strip()) / 1024 ** 3, 1)
        elif system == "Windows":
            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
            return round(m.ullTotalPhys / 1024 ** 3, 1)
    except Exception:  # noqa: BLE001
        return None
    return None


def has_nvidia_gpu() -> bool:
    return shutil.which("nvidia-smi") is not None


def gpu_label() -> str:
    """A short description of the acceleration a local model server could use, or ''."""
    if has_nvidia_gpu():
        return "NVIDIA GPU"
    if platform.system() == "Darwin" and platform.machine() in ("arm64", "aarch64"):
        return "Apple Silicon GPU (memory is shared with the CPU)"
    if shutil.which("rocm-smi"):
        return "AMD GPU (ROCm)"
    return ""


def disk_free_gb(path: Path) -> float:
    return round(shutil.disk_usage(path).free / 1024 ** 3, 1)


# Rough guide for 4-bit quantised models running on CPU or modest GPUs. Not a promise:
# the model check on the Models page is the real test.
def guidance(ram_gb: float | None, gpu: bool) -> dict:
    if ram_gb is None:
        return {"tier": "unknown", "suggestion": "Could not detect memory. Start with a small model "
                "(about 3B parameters) and run the model check.", "judging_ok": None}
    if ram_gb < 6:
        return {"tier": "too_small", "judging_ok": False,
                "suggestion": "Under 6 GB of RAM is too little for reliable local judging. Use search-only "
                              "mode, or point the app at a remote OpenAI-compatible or Claude endpoint "
                              "(your idea text and paper excerpts then leave this machine)."}
    if ram_gb < 10:
        return {"tier": "small", "judging_ok": True,
                "suggestion": "Try a 3B to 4B model (for example qwen2.5:3b or llama3.2:3b). Expect it to "
                              "pass the JSON checks but be weaker on judging; judge fewer papers (top 10)."}
    if ram_gb < 20:
        return {"tier": "medium", "judging_ok": True,
                "suggestion": "Try a 7B to 8B model (for example qwen2.5:7b or llama3.1:8b)."}
    return {"tier": "large", "judging_ok": True,
            "suggestion": "Try a 14B model, or a 7B to 8B model if you want speed. "
                          + ("A GPU was detected, which will speed generation up a lot." if gpu else "")}


def snapshot(data_dir: Path) -> dict:
    ram = total_ram_gb()
    gpu = has_nvidia_gpu()
    label = gpu_label()
    return {"ram_gb": ram, "nvidia_gpu": gpu, "gpu": label, "cpus": os.cpu_count(),
            "disk_free_gb": disk_free_gb(data_dir), "guidance": guidance(ram, bool(label))}
