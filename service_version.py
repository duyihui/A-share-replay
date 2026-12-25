"""Fingerprint local server modules and the Vite entry point at startup."""
from pathlib import Path
import hashlib

ROOT = Path(__file__).resolve().parent
PORT = 8511
ENTRY = ROOT / "web/dist/index.html"


def build_id():
    digest = hashlib.sha256()
    for file in sorted(ROOT.glob("*.py")) + [ENTRY]:
        if file.is_file() and not file.name.startswith(("test_", "bench_")):
            digest.update(file.name.encode())
            digest.update(file.read_bytes())
    return digest.hexdigest()[:12]


VERSION = build_id()
