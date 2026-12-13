"""Ephemeral, opt-in vocabulary checks. Persist only confirmed, evidence-backed outcomes."""
from array import array
from contextlib import closing
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import subprocess
import time
import unicodedata

from fastapi import HTTPException
from app import learning_units, review, studio_audio, voice_compiler

KEY = secrets.token_bytes(32)
MESSAGES = {
    "match": "The words I heard match the reviewed answer.",
    "alternative": "I heard a reviewed alternative for this expression.",
    "partial": "I heard part of the reviewed expression.",
    "bridge": "I heard the familiar wording. Compare it with the reviewed Kannada alternative.",
    "different": "I heard a different reviewed word. Compare it with the reference.",
    "related": "That may be a related word form. Compare it with the reference.",
    "uncertain": "I could not reliably assess those words. You can compare for yourself.",
}


def normalize(value):
    value = unicodedata.normalize("NFC", value or "").casefold()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in value).split())


def eligible(row):
    target = normalize(row.get("transcript"))
    return bool(row.get("source_id") and target and len(target.split()) <= 6 and row.get("unit_kind") != "context")


def classify(text, row, others):
    heard = normalize(text)
    target = normalize(row.get("transcript"))
    if not heard or not eligible(row):
        return "uncertain"
    if heard in (target, normalize(row.get("roman"))):
        return "match"
    equivalent = normalize(row.get("equivalent"))
    if heard == equivalent:
        if row.get("unit_kind") == "bridge":
            return "bridge"
        if any("\u0c80" <= c <= "\u0cff" for c in equivalent):
            return "alternative"
    if heard in {normalize(v) for v in row.get("reviewed_forms", [])}:
        return "alternative"
    # A contiguous subset, with word boundaries. No prefix guessing for short words.
    if len(heard.split()) < len(target.split()) and f" {heard} " in f" {target} ":
        return "partial"
    other_words=[r for r in others if eligible(r) and r["id"]!=row["id"] and normalize(r.get("transcript"))==heard]
    gloss=normalize(row.get("meaning_en"))
    other_glosses={normalize(r.get("meaning_en")) for r in other_words}
    # Ambiguous senses or a shared reviewed gloss/concept cannot support a difference.
    if (gloss and len(other_glosses)==1 and "" not in other_glosses and gloss not in other_glosses
            and not any(row.get("concept") and r.get("concept")==row["concept"] for r in other_words)):
        return "different"
    return "uncertain"


def recognize(wav,language):
    from app.response_worker import decode
    return decode(wav,language)


def possible_form(heard, target):
    # Ask for a lemma only for a near surface match. A model-only link is a hint,
    # never a durable success or failure. No teaching text is sent to the model.
    if len(heard.split()) != 1 or len(target.split()) != 1 or len(target)<3 or heard[:3]!=target[:3]:
        return False
    port = int(os.environ.get("MAATU_OLLAMA_PORT","11434"))
    if not 0 < port < 65536:
        return False
    from app.response_worker import release
    release()
    reply=voice_compiler.post_json(f"http://127.0.0.1:{port}/api/chat",{
        "model":voice_compiler.MODEL,"stream":False,"think":False,"keep_alive":"30m",
        "options":{"num_ctx":8192,"num_predict":32,"temperature":0},
        "format":{"type":"object","properties":{"lemma":{"type":"string"}},"required":["lemma"]},
        "messages":[{"role":"system","content":"Give the Kannada dictionary form of the supplied word, or an empty string if uncertain."},
                    {"role":"user","content":heard}]},timeout=2.0)
    return normalize(json.loads(reply["message"]["content"])["lemma"])==target


def speech_window(pcm):
    samples=array("h",pcm)
    levels=[sum(abs(v) for v in samples[i:i+320])/320 for i in range(0,len(samples)-319,320)]
    if not levels:return None
    floor=sorted(levels)[len(levels)//10]
    peak=max(levels)
    if peak<45 or peak<floor*1.8:return None
    voiced=[i for i,e in enumerate(levels) if e>max(18,min(peak*.18,floor*2+18))]
    if len(voiced)<6:return None
    return pcm[max(0,voiced[0]-7)*640:(voiced[-1]+11)*640]


def evaluate(data, mime, row, others, language="target"):
    if not voice_compiler.BUSY.acquire(blocking=False):
        return "uncertain",""
    try:
        pcm=speech_window(studio_audio.normalize(data,mime,max_seconds=8))
        if not pcm:return "uncertain",""
        target=row.get("transcript","")
        lang="kn" if any("\u0c80"<=c<="\u0cff" for c in target) else "hi" if any("\u0900"<=c<="\u097f" for c in target) else "en"
        if language=="familiar" and row.get("unit_kind")=="bridge":
            lang="hi" if any("\u0900"<=c<="\u097f" for c in row.get("equivalent","")) else "en"
        result=recognize(studio_audio.wav_bytes(pcm),lang)
        heard=result["text"].strip()[:180]
        if not heard or not (result["clear"] or result.get("stable")):
            return "uncertain",""
        outcome=classify(heard,row,others)
        if not result["clear"] and outcome not in ("match","alternative","bridge"):
            return "uncertain",""
        if outcome=="uncertain" and possible_form(normalize(heard),normalize(row["transcript"])):
            outcome="related"
        return outcome,heard
    except HTTPException as e:
        if e.status_code==422:
            return "uncertain",""
        raise
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired):
        return "uncertain",""
    finally:
        voice_compiler.BUSY.release()


def open_turn(root, row, attempt):
    with closing(sqlite3.connect(root/"review.sqlite3")) as db:
        check=db.execute("SELECT 1 FROM review WHERE attempt=? AND lesson=? AND version=? AND revealed IS NULL",
                         (attempt,row["id"],row["version"])).fetchone()
    if not check or not eligible(row):
        raise HTTPException(409,"Start a fresh vocabulary recall before revealing the answer.")


def ticket(row,attempt,outcome,expires):
    payload=json.dumps([row["id"],row["version"],attempt,outcome,expires]).encode()
    return hmac.new(KEY,payload,hashlib.sha256).hexdigest()


def respond(root,row,attempt,outcome,text):
    open_turn(root,row,attempt)
    expires=int(time.time())+120
    return {"outcome":outcome,"message":MESSAGES[outcome],"heard":learning_units.romanize(text),
            "expires":expires,"ticket":ticket(row,attempt,outcome,expires) if outcome not in ("uncertain","related") else None}


def confirm(root,row,attempt,body):
    code,expiry=body.get("outcome"),body.get("expires")
    signature=body.get("ticket")
    if not isinstance(code,str) or code not in MESSAGES or code in ("uncertain","related") or type(expiry)!=int or expiry<time.time() or not isinstance(signature,str) or not signature.isascii() or not hmac.compare_digest(
            ticket(row,attempt,code,expiry),signature):
        raise HTTPException(409,"This response can no longer be confirmed.")
    with closing(sqlite3.connect(root/"review.sqlite3")) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM review WHERE attempt=? AND lesson=? AND version=? AND revealed IS NULL",
                          (attempt,row["id"],row["version"])).fetchone():
            raise HTTPException(409,"This recall has ended.")
        db.execute("INSERT OR IGNORE INTO spoken_assessment VALUES(?,?,?,?,?)",(attempt,row["id"],row["version"],code,review.clock().isoformat()))
        if db.execute("SELECT outcome FROM spoken_assessment WHERE attempt=?",(attempt,)).fetchone()!=(code,):
            raise HTTPException(409,"A different response was already confirmed for this recall.")
    return {"saved":True}
