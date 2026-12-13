"""Local Windows English facilitator. Never sends text off-device or synthesizes a target."""
import os
import subprocess
from threading import BoundedSemaphore

from fastapi import HTTPException

CAPACITY=BoundedSemaphore(1)
# Only fixed application instructions may be reused. No contribution text is cached.
PUBLIC_PROMPTS=("I am the Maatu AI practice guide. Listen, then try saying it.","Your turn. Say the expression aloud.",
                "Listen to the reference, then repeat at your own pace.","Your next activity follows your saved practice history.")
GUIDE={
    "understand":"Listen to the speaker. What does it mean?",
    "reference":"Now listen and compare.",
    "context":"You will hear the original wording in its sentence.",
    "feedback":"Choose remembered or need help. You can also repeat, skip or stop.",
    "feedback-short":"How did that feel?",
    "finished":"Practice complete. You can return home or explore.",
    "help-context":"You asked for help. Listen to this related example.",
    "studio-start":"I am the Maatu AI guide. Choose the speaker and confirm the recording permissions.",
    "studio-consent":"Record the speaker granting the permissions selected on screen. Then listen back and confirm.",
    "studio-capture":"Record one speaker or import an approved recording, then choose create lesson.",
    "studio-review":"Listen to each expression and its proposed meaning. Correct or exclude anything uncertain, then approve the material you reviewed.",
    "studio-publish":"Check the audience and approved material. Confirm before publishing."
}
PROMPT_AUDIO={}
PROGRAM=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$text=[System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$m=New-Object IO.MemoryStream
try {
 $voice=$s.GetInstalledVoices() | Where-Object {$_.Enabled -and $_.VoiceInfo.Name.StartsWith('Microsoft ') -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en'} | Select-Object -First 1
 if (-not $voice) {throw 'English voice unavailable'}
 $s.SelectVoice($voice.VoiceInfo.Name)
 $s.SetOutputToWaveStream($m)
 $s.Speak($text)
 $s.SetOutputToNull()
 $bytes=$m.ToArray()
 [Console]::OpenStandardOutput().Write($bytes,0,$bytes.Length)
} finally {$s.Dispose(); $m.Dispose()}
"""


# Fixed guide turns only. Contribution meanings remain in their approved language.
HINDI = dict(zip(PUBLIC_PROMPTS, (
    "नमस्ते, मैं मातु की ए.आई. अभ्यास गाइड हूँ। मैं एक कंप्यूटर आवाज़ हूँ। सुनिए, फिर कहिए।",
    "अब आपकी बारी है। बोलकर अभ्यास कीजिए।", "सुनिए, फिर अपने समय पर दोहराइए।",
    "अगला अभ्यास आपके पिछले अभ्यास पर आधारित है।")))
HINDI_PROGRAM = r"""
$ErrorActionPreference='Stop'
$text=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$cat=New-Object -ComObject SAPI.SpObjectTokenCategory
$cat.SetId('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices',$false)
$token=$cat.EnumerateTokens() | Where-Object { $_.GetAttribute('Language') -eq '439' -and $_.GetAttribute('Vendor') -eq 'Microsoft' } | Select-Object -First 1
if (!$token) { throw 'Hindi voice unavailable' }
$voice=New-Object -ComObject SAPI.SpVoice
$voice.Voice=$token
$stream=New-Object -ComObject SAPI.SpMemoryStream
$format=New-Object -ComObject SAPI.SpAudioFormat
$format.Type=22
$stream.Format=$format
$voice.AudioOutputStream=$stream
[void]$voice.Speak($text,16)
[byte[]]$bytes=$stream.GetData()
[Console]::OpenStandardOutput().Write($bytes,0,$bytes.Length)
"""


def synthesize(text):
    import base64
    hindi = text in HINDI and os.environ.get("MAATU_GUIDE_LANGUAGE") == "hi"
    cache_key = ("hi",text) if hindi else text
    if cache_key in PROMPT_AUDIO:
        return PROMPT_AUDIO[cache_key]
    # A browser can cancel playback while SAPI is still rendering the previous turn.
    if os.name!="nt" or not CAPACITY.acquire(timeout=12):
        raise HTTPException(503,"English facilitator unavailable. Use the on-screen cue.")
    try:
        if cache_key in PROMPT_AUDIO:
            return PROMPT_AUDIO[cache_key]
        if hindi:
            import io
            import wave
            try:
                rendered = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",HINDI_PROGRAM],
                    input=base64.b64encode(HINDI[text].encode()),capture_output=True,timeout=10)
                if rendered.returncode == 0 and len(rendered.stdout) > 100:
                    audio = io.BytesIO()
                    with wave.open(audio, "wb") as writer:
                        writer.setparams((1,2,22050,0,"NONE",""))
                        writer.writeframes(rendered.stdout)
                    PROMPT_AUDIO[cache_key] = audio.getvalue()
                    return PROMPT_AUDIO[cache_key]
            except (OSError,subprocess.TimeoutExpired):
                pass
        data=text.replace("Maatu","Maa-too")[:400].encode()
        result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",PROGRAM],
            input=base64.b64encode(data),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
        if result.returncode or not result.stdout.startswith(b"RIFF"):
            raise ValueError()
        if text in PUBLIC_PROMPTS or text in GUIDE.values():
            PROMPT_AUDIO[text]=result.stdout
        return result.stdout
    except (ValueError,OSError,subprocess.TimeoutExpired):
        raise HTTPException(503,"Local speech unavailable. Read the cue or play the human recording.")
    finally:
        CAPACITY.release()
