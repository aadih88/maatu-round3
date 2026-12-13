"""Recognize a single, opt-in feedback turn with the installed English Windows grammar."""
import os
import subprocess
from threading import BoundedSemaphore

from fastapi import HTTPException
from app import studio_audio

COMMANDS = ("remembered", "need help", "repeat", "skip", "stop")
CAPACITY = BoundedSemaphore(1)
PROGRAM = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$info=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
 Where-Object {$_.Culture.TwoLetterISOLanguageName -eq 'en'} | Select-Object -First 1
if (!$info) {exit 2}
$r=New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
$inputWave=New-Object IO.MemoryStream
try {
 [Console]::OpenStandardInput().CopyTo($inputWave)
 $inputWave.Position=0
 $words=New-Object System.Speech.Recognition.Choices
 $words.Add([string[]]@('remembered','need help','repeat','skip','stop'))
 $gb=New-Object System.Speech.Recognition.GrammarBuilder
 $gb.Culture=$info.Culture
 $gb.Append($words)
 $r.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
 $r.SetInputToWaveStream($inputWave)
 $result=$r.Recognize()
 if ($result -and $result.Confidence -ge 0.80 -and !($r.Recognize())) {
   [Console]::Write($result.Text.ToLowerInvariant())
 }
} finally {$r.Dispose();$inputWave.Dispose()}
"""


def recognize(data, mime):
    if os.name != "nt" or not CAPACITY.acquire(blocking=False):
        raise HTTPException(503, "Voice commands unavailable. Use the feedback buttons.")
    try:
        pcm = studio_audio.normalize(data, mime, max_seconds=4)
        result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",PROGRAM],
                                input=studio_audio.wav_bytes(pcm),capture_output=True,timeout=7)
        if result.returncode:
            raise OSError()
        word = result.stdout.decode("ascii",errors="ignore").strip()
        return {"command":word if word in COMMANDS else None}
    except (OSError,subprocess.TimeoutExpired):
        raise HTTPException(503, "Local recognizer unavailable. Use the feedback buttons.")
    finally:
        CAPACITY.release()
