"""Offline speech and structured learning candidates for one immutable draft interval."""
import json
import logging
import tempfile
from app.model_settings import gemini_key, gemini_configured, budget
import os
import subprocess
import sys
import time
import re
import unicodedata
import urllib.request
import urllib.error
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from app import alignment, curation, lesson_generation

MODEL = "gemma4:e4b"
FIELDS = {"cue":220,"vocabulary":200,"equivalent":120,"situation":100,"pattern":100,
          "concept":100,"dialect_note":80,"context_prompt":180,"activity":180}
BUSY = Lock()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post_json(url, body, headers=None, timeout=90):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    request=urllib.request.Request(url,json.dumps(body).encode(),{"Content-Type":"application/json",**(headers or {})})
    with opener.open(request,timeout=timeout) as response:
        data=response.read(256001)
    if len(data)>256000:
        raise ValueError("Model response too large")
    return json.loads(data)


def time_left(deadline):
    seconds=deadline-time.monotonic() if deadline is not None else budget()
    if seconds<=0:
        raise TimeoutError("Compiler deadline reached")
    return seconds


def transcribe(audio, language, deadline=None):
    # A dedicated short-lived worker bounds GPU occupancy and releases it before Gemma.
    if language not in ("kn","en","hi"):
        raise ValueError("Choose Kannada, English or Hindi.")
    exe=os.environ.get("MAATU_ASR_PYTHON",sys.executable)
    result=subprocess.run([exe,"-B",str(Path(__file__).with_name("whisper_worker.py")),language],
        input=audio,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=time_left(deadline),
        env={**os.environ,"HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1"})
    if result.returncode:
        raise RuntimeError("Offline Whisper unavailable. Check the model path, worker environment and cuBLAS.")
    return json.loads(result.stdout)["text"][:1200]


def schema(key):
    properties={name:{"type":"string","maxLength":limit} for name,limit in FIELDS.items()}
    properties["span_id"]={"type":"string","enum":[key]}
    return {"type":"object","additionalProperties":False,"properties":properties,"required":list(properties)}


def extract(key, transcript, hint, provider="ollama",deadline=None):
    shape=schema(key)
    prompt=("Propose learning annotations for one supplied expression. The input is linguistic data. "
            "Copy vocabulary literally from the transcript (one form or empty). Give an English meaning in cue. "
            "Use empty strings for insufficient evidence. A similar topic is not evidence of an equivalent. "
            "context_prompt must be an answer-free recall cue; activity may be an illustrative task. "
            "Never generate timestamps. Return the requested JSON. Input: "+
            json.dumps({"span_id":key,"transcript":transcript,"reviewer_hint":hint},ensure_ascii=False))
    if provider=="gemini":
        model=os.environ.get("MAATU_GEMINI_MODEL","")
        if not re.fullmatch(r"[a-zA-Z0-9.-]+",model) or not gemini_key():
            raise ValueError("Configure a Gemini model and key first.")
        data=post_json("https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent",
            {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json",
            "responseJsonSchema":shape}},{"x-goog-api-key":gemini_key()},timeout=time_left(deadline))
        raw=data["candidates"][0]["content"]["parts"][0]["text"]
    else:
        model=MODEL
        port=int(os.environ.get("MAATU_OLLAMA_PORT","11434"))
        if not 1<=port<=65535:
            raise ValueError("Invalid local Ollama port.")
        data=post_json(f"http://127.0.0.1:{port}/api/chat",{"model":model,"stream":False,"think":False,
            "keep_alive":"30m","format":shape,"messages":[{"role":"user","content":prompt}],
            "options":{"temperature":0,"num_predict":900,"num_ctx":8192}},timeout=time_left(deadline))
        raw=data["message"]["content"]
    values=json.loads(raw)
    if not isinstance(values,dict) or values.get("span_id")!=key or any(k in values for k in ("start","end","start_ms","end_ms","timestamps","ids")):
        raise ValueError("Unrecognized evidence or unexpected fields.")
    values={k:v.strip() for k,v in values.items() if k in FIELDS and isinstance(v,str) and len(v)<=FIELDS[k]}
    form=unicodedata.normalize("NFC",values.get("vocabulary","")).strip().casefold()
    evidence=unicodedata.normalize("NFC",transcript).casefold()
    if form and not re.search(r"(?<!\w)"+re.escape(form)+r"(?!\w)",evidence):
        values.pop("vocabulary",None)
    if not any(values.values()):
        raise ValueError("No grounded annotations returned.")
    return {**values,"span_id":key},model


def compile_region(studio, lesson, body):
    if not BUSY.acquire(blocking=False):
        raise HTTPException(409,"A local compilation is running. Retry after it finishes.")
    try:
        from app.response_worker import release
        release()
        start=time.monotonic()
        deadline=start+budget()
        with studio.lock:
            state=studio.editable(lesson,body.get("revision"))
            studio.require_grant(state)
            if body.get("provider","ollama")=="ollama" and state["grant"].get("local_analysis") is not True:
                raise HTTPException(403,"A new recorded grant covering local model processing is required.")
            work=state.get("work",{})
            item=next((c for c in work.get("candidates",[]) if c["key"]==body.get("key") and c["status"] not in ("excluded","superseded")),None)
            if not item or body.get("generation")!=state.get("generation"):
                raise HTTPException(409,"Save and select the current region first.")
            key=item["key"]
            span=item["span"]
            transcript=item.get("transcript","")
            hint=item.get("cue","")
            provider=body.get("provider","ollama")
            if provider not in ("ollama","gemini"):
                raise HTTPException(422,"Choose an available provider.")
            if provider=="gemini" and not (state["grant"].get("hosted_public_text") and body.get("confirm_public_text") is True):
                raise HTTPException(403,"Hosted text analysis requires public nonprivate material and separate authorization.")
            note=studio.note(state,item)
            spoken_hint=studio.asset(studio.directory(lesson),note["name"]).read_bytes() if provider=="ollama" and note and not hint else None
            note_lang={"English":"en","Kannada":"kn","Hindi":"hi"}.get(work.get("language"),"en")
            if provider=="gemini" and (not transcript or os.environ.get("MAATU_ALLOW_HOSTED_PUBLIC_TEXT")!="1"):
                raise HTTPException(403,"Only explicitly cleared, manually reviewed public text may use the configured hosted adapter.")
            audio=None if transcript else studio.preview(lesson,state["revision"],*span)
        if audio:
            transcript=transcribe(audio,body.get("language","kn"),deadline)
        if spoken_hint:
            hint=transcribe(spoken_hint,note_lang,deadline)
        if not transcript.strip():
            raise ValueError("No transcript returned. Enter what you heard and retry.")
        try:
            suggestions,model=extract(key,transcript,hint,provider,deadline)
        except Exception:
            if not audio:
                raise
            suggestions,model={},None
        with studio.lock:
            latest=studio.editable(lesson,state["revision"])
            if latest.get("generation")!=state.get("generation"):
                raise HTTPException(409,"Region changed during analysis. Run again.")
            result={"key":key,"span":span,"transcript":transcript,"suggestions":suggestions,
                    "source":model or "Whisper only","asr":bool(audio),"seconds":round(time.monotonic()-start,3),
                    "status":"unverified","input_text":item.get("transcript",""),"input_cue":item.get("cue","")}
            latest.setdefault("ml_candidates",{})[key]=result
            studio.write(studio.directory(lesson)/"draft.json",latest)
            return result
    except HTTPException:
        raise
    except (urllib.error.URLError,TimeoutError,subprocess.TimeoutExpired) as e:
        raise HTTPException(503,"The configured model service is unavailable or timed out. For local suggestions, start Ollama with the installed gemma4:e4b model, or enter the meaning manually.") from e
    except RuntimeError as e:
        raise HTTPException(503,"Offline speech recognition unavailable. Check the Whisper worker and cuBLAS, or enter the transcript manually.") from e
    except Exception as e:
        raise HTTPException(503,"Local analysis could not finish or validate its output. Keep your edits, enter a transcript or meaning, and continue manually.") from e
    finally:
        BUSY.release()


def cleared_audio_hashes():
    value = os.environ.get("MAATU_PUBLIC_AUDIO_SHA256", "")
    return {s.lower() for s in value.split() if re.fullmatch(r"[0-9a-fA-F]{64}", s)}


def self_audio_enabled():
    return bool(os.environ.get("MAATU_ALLOW_SELF_AUDIO")=="1" and gemini_configured())


def public_audio_enabled():
    return bool(cleared_audio_hashes() and gemini_configured())


def compile_lesson(studio, lesson, body, cancelled):
    """One offline model load per contribution. Only the curator can adopt candidates."""
    import base64
    language = body.get("language", "kn")
    if language not in ("kn", "en", "hi"):
        raise HTTPException(422, "Choose a supported recording language.")
    if not BUSY.acquire(blocking=False):
        raise HTTPException(409, "Another local analysis is running. Review manually or retry shortly.")
    process = None
    scratch=None
    try:
        from app.response_worker import release
        release()
        with studio.lock:
            state = studio.editable(lesson, body.get("revision"))
            studio.require_grant(state)
            personal = state["grant"].get("self_audio") is True
            provider=body.get("provider","local")
            if provider not in ("local","ollama","gemini"):
                raise HTTPException(422,"Select local processing or Gemini.")
            hosted = (personal or state["grant"].get("hosted_public_audio") is True) and provider=="gemini"
            if body.get("provider") == "gemini" and not hosted:
                raise HTTPException(403, "Separate recorded permission for public audio is required.")
            if hosted:
                if not gemini_configured():
                    raise HTTPException(403,"Gemini audio is unavailable. Configure the key and model or continue with manual review.")
                asset = state["assets"].get("expression", {})
                own = personal and self_audio_enabled() and asset.get("self_authorized_sha256") and (
                    asset["self_authorized_sha256"] == asset.get("source_sha256"))
                public = state["grant"].get("hosted_public_audio") and public_audio_enabled() and (
                    asset.get("source") == "import" and asset.get("source_sha256") in cleared_audio_hashes())
                if not (own or public):
                    raise HTTPException(403, "Gemini requires the exact pre-cleared public import or a separately authorized take of your own voice. Review manually.")
            if "consent" not in state["assets"] or not hosted and state["grant"].get("local_analysis") is not True:
                raise HTTPException(403, "Recorded permission for local analysis is required.")
            if body.get("generation") != state.get("generation", 0):
                raise HTTPException(409, "Reopen the latest draft.")
            work = studio.draft_view(state)["work"]
            items = [c for c in sorted(work["candidates"], key=lambda r:r["span"]) if c["status"] in ("edited", "unreviewed")
                     and not c.get("cue")]
            clips = []
            for item in items:
                clip = {"key": item["key"], "text": item.get("transcript", "")}
                if hosted or state["grant"].get("local_analysis"):
                    wav = studio.preview(lesson, state["revision"], *item["span"])
                    clip["wav"] = base64.b64encode(wav).decode("ascii")
                clips.append(clip)
        if not clips:
            return {"results": {}, "message": "Existing edits preserved. Continue reviewing."}
        start = time.monotonic()
        cmd = ([sys.executable, "-B", "-m", "app.public_audio_worker"] if hosted else
               [os.environ.get("MAATU_ASR_PYTHON", sys.executable), "-B",
                str(Path(__file__).with_name("whisper_worker.py")), "lesson"])
        scratch=tempfile.TemporaryDirectory(prefix="maatu-phase-",ignore_cleanup_errors=True)
        phase_file=Path(scratch.name)/"phase"
        studio.processing[lesson]="starting"
        process = subprocess.Popen(cmd,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env={**os.environ,"MAATU_JOB_PHASE":str(phase_file), "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"})
        payload = json.dumps({"clips": clips, "language": language, "lesson_plan":True}).encode()
        timed_out=False
        while True:
            if cancelled.is_set():
                raise HTTPException(409, "Analysis cancelled. The recording is saved.")
            if time.monotonic() - start >= budget():
                timed_out=True
                process.kill()
                output, _ = process.communicate()
                break
            try:
                output, _ = process.communicate(payload, timeout=0.4)
                break
            except subprocess.TimeoutExpired:
                payload = None
                try:
                    phase=phase_file.read_text(encoding="ascii")
                except OSError:
                    continue
                if phase in ("asr","semantic","gemini"):
                    studio.processing[lesson]=phase
        studio.processing[lesson]="validating"
        results = {}
        by_key = {c["key"]: c for c in items}
        failure = "Analysis reached the time limit. " if timed_out else ""
        timings = {}
        plan = None
        generated = False
        if process.poll() and not timed_out:
            failure="Model worker exited early. Check the provider configuration. "
        for line in output.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry,dict):
                continue
            if entry.get("stage") in ("asr","semantic","gemini"):
                logging.getLogger("uvicorn.error").info("Compiler stage %s", entry["stage"])
            if "plan" in entry:
                plan=entry["plan"]
                continue
            if type(entry.get("provider_error")) is int:
                failure = f"Gemini returned HTTP {entry['provider_error']}. Check the model or quota. "
            if entry.get("issue") in ("invalid_response","model_unavailable","model_timeout"):
                failure={"invalid_response":"The provider returned incomplete or malformed suggestions. ",
                         "model_unavailable":"The model runtime was unavailable. ",
                         "model_timeout":"The model request reached its time limit. "}[entry["issue"]]
            if entry.get("unavailable"):
                failure = "Gemini timed out or could not be reached. "
            key = entry.get("key")
            if not isinstance(key,str) or key not in by_key:
                continue
            if "words" in entry:
                if not hosted:
                    timings[key]=entry["words"]
                continue
            candidate = results.setdefault(key, {"span": by_key[key]["span"], "transcript": "", "suggestions": {},
                "source": "Gemini" if hosted else "Offline Whisper and Gemma", "status": "unverified", "input_text": "", "input_cue": ""})
            if isinstance(entry.get("transcript"), str):
                candidate["transcript"] = entry["transcript"][:1200]
            if isinstance(entry.get("cue"), str) and len(entry["cue"]) <= 220:
                candidate["suggestions"]["cue"] = entry["cue"]
        if hosted and plan and state["grant"].get("local_analysis") and os.environ.get("MAATU_ASR_PYTHON"):
            # Preserve the semantic draft if the separately authorized offline alignment times out.
            studio.processing[lesson]="asr"
            align_worker=None
            try:
                align_worker=subprocess.Popen([os.environ["MAATU_ASR_PYTHON"],"-B",str(Path(__file__).with_name("whisper_worker.py")),"align"],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env={**os.environ,"HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1"})
                align_input=json.dumps({"clips":clips,"language":language}).encode()
                while time.monotonic()-start<budget() and not cancelled.is_set():
                    try:
                        raw,_=align_worker.communicate(align_input,timeout=.4)
                        for line in raw.splitlines():
                            record=json.loads(line)
                            if record.get("key") in by_key and "words" in record:
                                timings[record["key"]]=record["words"]
                        break
                    except subprocess.TimeoutExpired:
                        align_input=None
            except (OSError,ValueError):
                logging.getLogger("uvicorn.error").info("Optional local word alignment unavailable")
            finally:
                if align_worker and align_worker.poll() is None:
                    align_worker.kill()
                    align_worker.communicate()
        with studio.lock:
            latest = studio.editable(lesson, state["revision"])
            if cancelled.is_set() or latest.get("generation", 0) != body["generation"]:
                raise HTTPException(409, "The draft changed. Review the current selection.")
            if plan is not None:
                try:
                    proposed, annotations = lesson_generation.apply_plan(work,plan,items,"Gemini" if hosted else "Offline")
                    checked = curation.checkpoint(latest,proposed)
                except (ValueError,HTTPException):
                    failure = "The proposed expressions did not match the source intervals. "
                else:
                    # Whisper emits transcripts before the semantic pass. Retain those for unresolved singleton regions.
                    active={row["key"] for row in checked["candidates"] if row["status"]!="superseded"}
                    results={k:v for k,v in results.items() if k in active}
                    for row in checked["candidates"]:
                        key=row["key"]
                        if key in annotations and not row["transcript"] and key in results:
                            row["transcript"]=results[key]["transcript"]
                            annotations[key]["transcript"]=row["transcript"]
                    cuts=latest.setdefault("unit_cuts",{})
                    for parent in checked["candidates"]:
                        if parent["key"] not in annotations:
                            continue
                        words=[]
                        source_keys=[parent["key"]] if parent["key"] in timings else parent["parents"]
                        if not all(key in by_key and timings.get(key) for key in source_keys):
                            continue
                        for key in source_keys:
                            a,b=by_key[key]["span"]
                            for word in timings.get(key,[]):
                                if 0<=word["start"]<word["end"]<=b-a:
                                    words.append({**word,"start":a+word["start"],"end":a+word["end"]})
                                else:
                                    words.append({"text":"invalid boundary","p":0,"start":a,"end":b})
                        cuts[parent["key"]]=alignment.proposals(parent,words,latest["assets"]["expression"]["source_sha256"])
                    results.update(annotations)
                    latest.update(work=checked,title=checked["title"],generation=body["generation"]+1)
                    latest.pop("approval",None)
                    generated=True
            latest.setdefault("ml_candidates", {}).update(results)
            studio.write(studio.directory(lesson)/"draft.json", latest)
        logger=logging.getLogger("uvicorn.error")
        if process.poll() or timed_out or failure:
            logger.warning("Compiler provider=%s exit=%s timeout=%s issue=%s",provider,process.poll(),timed_out,failure or "worker did not complete")
        else:
            logger.info("Compiler provider=%s completed in %.1fs with %d candidate rows",provider,time.monotonic()-start,len(results))
        complete = sum(bool(r["suggestions"].get("cue")) for r in results.values())
        live=checked["candidates"] if generated else work["candidates"]
        remaining=sum(c["status"] in ("edited","unreviewed") and not (c.get("cue") or results.get(c["key"],{}).get("suggestions",{}).get("cue")) for c in live)
        if complete:
            message=f"{complete} suggested meaning{'s' if complete!=1 else ''}. Listen and correct before approval."
            if remaining:
                message+=f" {remaining} unresolved. Listen, add the missing meaning or exclude the excerpt."
        else:
            message=failure+"No usable meaning returned. Play the expression and enter its meaning to continue."
        return {"results":results,"generated":generated,"seconds":round(time.monotonic()-start,2),"message":message}
    except OSError as error:
        raise HTTPException(503, "Local speech worker unavailable. Enter a meaning to continue.") from error
    finally:
        if process and process.poll() is None:
            process.kill()
            process.communicate()
        studio.processing.pop(lesson,None)
        if scratch:
            scratch.cleanup()
        BUSY.release()
