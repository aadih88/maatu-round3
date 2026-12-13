"""One idle-expiring local Whisper process. Only model weights survive between turns."""
import base64
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
from threading import Event, Lock, Thread, Timer

lock=Lock()
process=None
idle=None
ready=None
DECODE_SECONDS=8


def _close():
    global process,idle
    if idle:
        idle.cancel()
        idle=None
    if process:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=3)
        process.stdin.close()
        process.stdout.close()
        process=None


def release():
    with lock:
        _close()


def _expiry(proc):
    with lock:
        if process is proc:
            _close()


def _schedule(proc):
    global idle
    if idle:
        idle.cancel()
    idle=Timer(75,_expiry,args=(proc,))
    idle.daemon=True
    idle.start()


def _start():
    global process,ready
    if process is None or process.poll() is not None:
        _close()
        process=subprocess.Popen([os.environ.get("MAATU_ASR_PYTHON",sys.executable),"-B","-u",
                                  str(Path(__file__).with_name("whisper_worker.py")),"responses"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            env={**os.environ,"HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1"})
        ready=Event()
        def loaded(proc,event):
            try:
                if proc.stdout.readline(8).strip()==b"READY":
                    event.set()
            except (ValueError,OSError):
                pass
        Thread(target=loaded,args=(process,ready),daemon=True).start()
    _schedule(process)
    return process


def warm():
    with lock:
        _start()
        return ready.is_set()


def decode(wav,language):
    with lock:
        proc=_start()
        if not ready.wait(.3):
            raise RuntimeError("Worker is warming")
        reply=queue.Queue(maxsize=1)
        def exchange():
            try:
                proc.stdin.write(json.dumps({"lang":language,"wav":base64.b64encode(wav).decode("ascii")}).encode()+b"\n")
                proc.stdin.flush()
                reply.put(proc.stdout.readline(4096))
            except (ValueError,OSError):
                reply.put(b"")
        job=Thread(target=exchange,daemon=True)
        job.start()
        try:
            raw=reply.get(timeout=DECODE_SECONDS)
            return json.loads(raw)
        except (queue.Empty,ValueError) as exc:
            _close()
            raise RuntimeError("On-device recognition unavailable") from exc
