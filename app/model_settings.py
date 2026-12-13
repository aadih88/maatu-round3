"""Shared model budgets and local configuration. Never serialise the environment."""
import os
import re
from pathlib import Path
import sys
import json
import urllib.request
import importlib.util


def gemini_key():
    return os.getenv("GEMINI_API_KEY") or os.getenv("MAATU_GEMINI_KEY") or ""


def gemini_configured():
    return bool(gemini_key() and re.fullmatch(r"[A-Za-z0-9.-]+",os.getenv("MAATU_GEMINI_MODEL","")))


def budget():
    try:
        return max(30,min(240,int(os.getenv("MAATU_COMPILER_SECONDS","120"))))
    except ValueError:
        return 120


def local_asr_status():
    worker=Path(os.getenv("MAATU_ASR_PYTHON",sys.executable))
    if not worker.is_file():
        return "Whisper worker missing"
    if worker.resolve()==Path(sys.executable).resolve():
        if importlib.util.find_spec("faster_whisper") is None:
            return "Whisper missing from worker environment"
    elif os.name=="nt":
        packages=worker.parent.parent/"Lib/site-packages"
        if not (packages/"faster_whisper").is_dir() or not (packages/"ctranslate2").is_dir():
            return "Whisper dependencies missing"
        if not (packages/"nvidia/cublas/bin/cublas64_12.dll").is_file():
            return "Worker cuBLAS missing"
    hub=Path(os.getenv("HF_HUB_CACHE",Path.home()/".cache/huggingface/hub"))
    model=os.getenv("MAATU_WHISPER_MODEL")
    candidates=[Path(model)] if model else (hub/"models--Systran--faster-whisper-large-v3/snapshots").glob("*")
    if not any(all((p/f).is_file() for f in ("model.bin","config.json","tokenizer.json")) for p in candidates):
        return "Whisper weights missing"
    return "configured"


def local_model_status():
    status=local_asr_status()
    if status!="configured":
        return status
    try:
        port=int(os.getenv("MAATU_OLLAMA_PORT","11434"))
        if not 1<=port<=65535:
            return "Invalid Ollama port"
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args):
                return None
        client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with client.open(f"http://127.0.0.1:{port}/api/tags",timeout=1.5) as reply:
            if not any(m.get("name")=="gemma4:e4b" for m in json.loads(reply.read(200000))["models"]):
                return "gemma4:e4b missing"
    except (OSError,ValueError,KeyError):
        return "Ollama unavailable"
    return "configured"

def report_phase(phase):
    filename=os.getenv("MAATU_JOB_PHASE")
    if filename and phase in ("asr","semantic","gemini"):
        try:
            Path(filename).write_text(phase,encoding="ascii")
        except OSError:
            pass
