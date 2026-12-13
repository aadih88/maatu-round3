"""Bounded local microphone decode and deterministic pause proposals."""
from array import array
from io import BytesIO
import sys
import wave

import av
from fastapi import HTTPException

RATE = 16000
MAX_SECONDS = 60
TYPES = {"audio/webm": "matroska", "audio/ogg": "ogg", "audio/wav": "wav",
         "audio/mpeg": "mp3", "audio/mp4": "mov"}


def normalize(data, mime, max_seconds=MAX_SECONDS):
    fmt = TYPES.get(mime.split(";")[0].lower())
    if not fmt:
        raise HTTPException(415, "Choose PCM WAV, MP3, AAC/M4A, WebM/Opus or Ogg audio.")
    pcm = bytearray()
    try:
        with av.open(BytesIO(data), format=fmt, options={"protocol_whitelist": "pipe", "enable_drefs": "0"}) as src:
            if len(src.streams) != 1 or len(src.streams.audio) != 1:
                raise ValueError()
            stream = src.streams.audio[0]
            if stream.codec_context.name not in ("pcm_s16le", "pcm_f32le", "opus", "vorbis", "aac", "mp3", "mp3float"):
                raise ValueError()
            converter = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            def append(frames):
                for frame in frames:
                    pcm.extend(bytes(frame.planes[0])[:frame.samples * 2])
                    if len(pcm) > max_seconds * RATE * 2:
                        raise HTTPException(413, f"Keep this recording within {max_seconds} seconds.")
            for frame in src.decode(stream):
                if not 8000 <= frame.sample_rate <= 96000 or len(frame.layout.channels) > 2:
                    raise ValueError()
                append(converter.resample(frame))
            append(converter.resample(None))
        # Use exact millisecond boundaries for every subsequent cut.
        del pcm[len(pcm) // 32 * 32:]
        if len(pcm) < RATE // 5 * 2 or not any(pcm):
            raise ValueError()
    except (ValueError, IndexError, av.error.FFmpegError, EOFError):
        raise HTTPException(422, "Could not decode this take. Record it again.")
    return pcm


def check_permission_signal(pcm):
    # Detect empty/near-flat evidence only. An operator must interpret the actual words.
    samples=array("h",pcm)
    if sys.byteorder=="big":
        samples.byteswap()
    frames=(samples[i:i+320] for i in range(0,len(samples),320))
    if sum(max(f)-min(f)>=16 for f in frames)<10:
        raise HTTPException(422,"No audible permission statement detected. Check the microphone and record it again.")


def wav_bytes(pcm):
    buf = BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes(pcm)
    return buf.getvalue()


def proposals(pcm):
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder == "big":
        samples.byteswap()
    duration = len(samples) // 16
    block = RATE // 50
    levels = [sum(abs(v) for v in samples[i:i+block]) / block
              for i in range(0, len(samples), block)]
    # Estimate background from the quieter frames. Bound the threshold for
    # continuous speech; bridge short pauses, drop isolated transients, pad edges.
    floor = sorted(levels)[len(levels)//5]
    threshold = max(18, min(floor * 2.5 + 12, max(levels) * .22))
    regions = []
    for i, energy in enumerate(levels):
        if energy < threshold:
            continue
        t = i * 20
        if regions and t - regions[-1][1] <= 320:
            regions[-1][1] = t + 20
            regions[-1][2] += 20
        else:
            regions.append([t, t+20, 20])
    spans = [[max(0,s-80), min(duration,e+80)] for s,e,voiced in regions if voiced >= 160]
    # Always offer a recoverable whole-source option in the editor.
    return spans if 0 < len(spans) <= 32 else [[0,duration]]


def excerpts(path, spans, gap_ms=0):
    with wave.open(str(path), "rb") as source:
        pcm = bytearray()
        for start, end in spans:
            if pcm and gap_ms: pcm.extend(bytes(gap_ms*32))
            source.setpos(start * 16)
            pcm.extend(source.readframes((end - start) * 16))
        return wav_bytes(pcm)
