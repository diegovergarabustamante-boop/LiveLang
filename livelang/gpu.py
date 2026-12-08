"""GPU detection: which display adapters exist and which ONNX Runtime providers can use them."""
from __future__ import annotations

from dataclasses import dataclass

import onnxruntime as ort

# Adapters that are not real GPUs.
_VIRTUAL = ("basic display", "basic render", "remote", "parsec", "virtual", "idd", "mirage", "citrix")


@dataclass
class GpuInfo:
    adapters: list[str]
    providers: list[str]  # ONNX Runtime providers usable for acceleration, best first

    @property
    def has_gpu(self) -> bool:
        return bool(self.adapters)

    @property
    def vendor(self) -> str:
        names = " ".join(self.adapters).lower()
        for key, label in (("nvidia", "NVIDIA"), ("radeon", "AMD"), ("amd", "AMD"), ("intel", "Intel")):
            if key in names:
                return label
        return ""

    @property
    def fingerprint(self) -> str:
        return f"{'|'.join(self.adapters)}#{ort.__version__}#{'|'.join(self.providers)}"


def list_adapters() -> list[str]:
    try:
        import win32com.client

        wmi = win32com.client.GetObject("winmgmts:")
        names = [str(v.Name) for v in wmi.ExecQuery("SELECT Name FROM Win32_VideoController")]
    except Exception:
        return []
    return [n for n in names if not any(x in n.lower() for x in _VIRTUAL)]


def detect() -> GpuInfo:
    available = ort.get_available_providers()
    gpu_providers = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in available]
    return GpuInfo(adapters=list_adapters(), providers=gpu_providers)


PROVIDER_LABELS = {
    "CUDAExecutionProvider": "CUDA",
    "DmlExecutionProvider": "DirectML",
    "CPUExecutionProvider": "CPU",
}
