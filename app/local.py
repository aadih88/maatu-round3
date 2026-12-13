"""Single-worker local demo. Start with python -m app.local."""
import json
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from app.model_settings import gemini_configured, budget, local_model_status, local_asr_status
from app import lessons, review, voice_compiler, knowledge, lexicon, facilitator, spoken_response
from app.studio import ID, Studio, confined
from app.lesson_view import lesson_cards, lesson_detail

STATIC = Path(__file__).parent / "static"
HOST = re.compile(r"(localhost|127\.0\.0\.1)(:\d{1,5})?")
ROLES = ("learner", "operator")


async def bounded_body(request, limit):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "Recording or request exceeds the size limit.")
        data.extend(chunk)
    return bytes(data)


def catalog():
    # Public catalog metadata is safe to render. Its media has no venue grant.
    data = lessons.load_raw()
    for row in data["lessons"]:
        row["speaker_info"] = {"name": data["speakers"][row["speaker"]]["name"]}
        for unit in (row, row.get("sentence") or {}):
            unit["audio"] = {key: {"available": False} for key in unit.get("audio", {})}
        yield row


def runtime_dir(root):
    checkout = lessons.BASE_DIR.resolve()

    def outside_checkout(path, *, strict):
        resolved = path.resolve(strict=strict)
        if resolved.is_relative_to(checkout):
            raise RuntimeError("Select a new private runtime outside the checkout.")
        return resolved

    root = outside_checkout(root.expanduser(), strict=False)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Store Python may redirect a newly created LocalAppData directory.
    # Pin confinement, SQLite and the writer lock to its actual location.
    root = outside_checkout(root, strict=True)
    marker = confined(root, ".maatu-local-v1")
    if not marker.is_file():
        if any(root.iterdir()):
            raise RuntimeError("Select an empty directory for the demo runtime.")
        marker.touch(mode=0o600)
    return root


@contextmanager
def single_writer(root):
    # An OS-held lock survives neither a process crash nor shutdown. Concurrent
    # servers must never rotate each other's sessions or remove live drafts.
    with confined(root, ".writer.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("This runtime is already open in another server.") from exc
        yield


async def json_object(request, limit=8192):
    try:
        data = json.loads(await bounded_body(request, limit))
    except (UnicodeError, ValueError):
        raise HTTPException(422, "Invalid JSON.")
    if not isinstance(data, dict):
        raise HTTPException(422, "Expected an object.")
    return data


def recall_item(row):
    cue = row.get("meaning_en")
    if not cue:
        return None
    answers=[row.get(k) for k in ("transcript","roman","kannada","title")]
    prompt="Recall the expression you practised."
    for candidate in (row.get("context_prompt"),cue):
        if candidate and not re.search(r"[\u0c80-\u0cff]",candidate) and not any(
                a and a.strip() and a.strip().casefold() in candidate.casefold() for a in answers):
            prompt=candidate
            break
    return {"prompt":prompt,"lesson": row["id"], "version": row.get("version", "catalog-1"), "cue": cue,
            "audio_supported":bool(row.get("audio",{}).get("full",{}).get("available")),
            "context_audio":bool(row.get("audio",{}).get("in_context",{}).get("available")),
            "spoken": bool(row.get("audio", {}).get("meaning", {}).get("available"))}


def operator(request):
    if request.state.role != "operator":
        if request.state.demo:
            raise HTTPException(403, "Switch to Curator for this action.")
        raise HTTPException(403, "Pair with the operator code for this action.")


def create_app(root=None, audience=None, *, open_demo=None):
    @asynccontextmanager
    async def lifespan(app):
        default = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Maatu" / "round3"
        app.state.root = runtime_dir(Path(root or os.environ.get("MAATU_RUNTIME", default)))
        app.state.audience = audience or os.environ.get("MAATU_AUDIENCE", "local")
        if app.state.audience not in ("local", "stage"):
            raise RuntimeError("MAATU_AUDIENCE must be local or stage.")
        with single_writer(app.state.root):
            confined(app.state.root, "review.sqlite3")
            review.initialize(app.state.root)
            lexicon.bootstrap(app.state.root)
            app.state.knowledge=knowledge.GraphService()
            app.state.studio = Studio(app.state.root, app.state.audience)
            app.state.sessions = {}
            app.state.codes = {}
            app.state.demo_session = None
            pairing = confined(app.state.root, "pairing.txt")
            if open_demo is None:
                app.state.codes = {role: secrets.token_urlsafe(18) for role in ROLES}
                fd = os.open(pairing, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w") as out:
                    for role, code in app.state.codes.items():
                        print(role, code, file=out)
                logging.getLogger("uvicorn.error").info("Local pairing file: %s", pairing)
            try:
                if open_demo is not None:
                    app.state.launch_key = secrets.token_urlsafe(32)
                    open_demo(app.state.launch_key)
                yield
            finally:
                from app.response_worker import release
                release()
                app.state.knowledge.close()
                if open_demo is None:
                    pairing.unlink(missing_ok=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(OSError)
    async def storage_error(request, exc):
        return JSONResponse({"detail": "Local storage is unavailable. Check the runtime and retry."}, 503)

    @app.middleware("http")
    async def local_access(request, call_next):
        host = request.headers.get("host", "")
        if not HOST.fullmatch(host):
            return JSONResponse({"detail": "Use the loopback address."}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") != f"http://{host}":
            return JSONResponse({"detail": "Same-origin request required."}, 403)
        if open_demo is not None and (not request.client or request.client.host!="127.0.0.1"
                                      or any(h in request.headers for h in ("forwarded","x-forwarded-for","x-forwarded-host"))):
            return JSONResponse({"detail":"The demonstration requires a direct loopback connection."},403)
        path = request.url.path
        token = request.cookies.get("maatu_session", "")
        request.state.role = app.state.sessions.get(token)
        request.state.demo = open_demo is not None and token == app.state.demo_session
        if open_demo is not None and path in ("/pair.html","/api/pair","/api/unpair"):
            if request.method=="GET":
                return RedirectResponse("/home.html" if request.state.role else "/demo.html",303)
            return JSONResponse({"detail":"Use the demonstration role switch."},403)
        demo_entry=open_demo is not None and path in ("/demo.html","/api/demo/start")
        if request.state.role is None and not demo_entry and path not in ("/pair.html", "/api/pair") and not path.startswith(("/css/", "/js/", "/fonts/")):
            if path.startswith("/api/") or path.startswith("/media/"):
                detail = "Open the demonstration tab from the launcher." if open_demo is not None else "Pair this browser first."
                return JSONResponse({"detail": detail}, 401)
            return RedirectResponse("/demo.html" if open_demo is not None else "/pair.html", status_code=303)
        role = request.state.role
        if role:
            if path in ("/","/index.html","/approach.html","/library.html"):
                return RedirectResponse("/home.html" + ("#explore" if role=="learner" and path=="/library.html" else ""),303)
            if path=="/studio.html" and role!="operator":
                return RedirectResponse("/home.html",303)
            if path in ("/practice.html","/lesson.html") and role=="operator" and request.query_params.get("preview")!="1":
                return RedirectResponse("/home.html",303)
            if role!="learner" and path.startswith(("/api/review/", "/api/learning/")):
                detail = "Switch to Learner to use learning history." if request.state.demo else "Pair as a learner to use learning history."
                return JSONResponse({"detail":detail},403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    if open_demo is not None:
        def demo_cookie(role):
            app.state.sessions.pop(app.state.demo_session,None)
            token=secrets.token_urlsafe(32)
            app.state.sessions[token]=role
            app.state.demo_session=token
            response=JSONResponse({"role":role})
            response.set_cookie("maatu_session",token,httponly=True,samesite="strict")
            return response

        @app.post("/api/demo/start")
        async def demo_start(request:Request):
            key=await bounded_body(request,128)
            if not app.state.launch_key or not secrets.compare_digest(key,app.state.launch_key.encode()):
                raise HTTPException(403,"Open the window from the local launcher.")
            app.state.launch_key=None
            return demo_cookie("operator")

        @app.post("/api/demo/role")
        async def demo_role(request:Request):
            body=await json_object(request,128)
            if not app.state.demo_session or request.cookies.get("maatu_session")!=app.state.demo_session:
                raise HTTPException(403,"The launcher session is required.")
            if body.get("role") not in ROLES:
                raise HTTPException(422,"Choose Curator or Learner.")
            if body["role"]=="learner" and os.getenv("MAATU_WARM_LEARNER")=="1" and voice_compiler.BUSY.acquire(blocking=False):
                try:
                    from app.response_worker import warm
                    warm()
                except OSError:
                    pass
                finally:
                    voice_compiler.BUSY.release()
            return demo_cookie(body["role"])

    @app.post("/api/pair")
    async def pair(request: Request):
        code = await bounded_body(request, 128)
        role = next((r for r, v in app.state.codes.items() if secrets.compare_digest(v.encode(), code)), None)
        if role is None:
            raise HTTPException(403, "Pairing code was not recognised.")
        response = JSONResponse({"role": role})
        app.state.sessions.pop(request.cookies.get("maatu_session"), None)
        if len(app.state.sessions) >= 64:
            del app.state.sessions[next(iter(app.state.sessions))]
        token = secrets.token_urlsafe(32)
        app.state.sessions[token] = role
        response.set_cookie("maatu_session", token, httponly=True, samesite="strict")
        return response

    @app.post("/api/unpair")
    async def unpair(request: Request):
        app.state.sessions.pop(request.cookies.get("maatu_session"), None)
        response = JSONResponse({"paired": False})
        response.delete_cookie("maatu_session")
        return response

    @app.get("/api/session")
    def session(request: Request):
        return {"role": request.state.role, "audience": app.state.audience,
                "demo":request.state.demo, "graph_inspection":request.state.role=="operator" and os.getenv("MAATU_GRAPH_INSPECT")=="1",
                "alignment_available":request.state.role=="operator" and local_asr_status()=="configured",
                "compiler_seconds":budget(),"gemini_configured":bool(request.state.role=="operator" and gemini_configured()),
                "local_model":local_model_status() if request.state.role=="operator" else None, "self_audio":request.state.role=="operator" and voice_compiler.self_audio_enabled(), "hosted_audio": request.state.role=="operator" and voice_compiler.public_audio_enabled(), "hosted_text": bool(request.state.role=="operator" and os.environ.get("MAATU_ALLOW_HOSTED_PUBLIC_TEXT")=="1" and gemini_configured())}

    def visible():
        publications = list(app.state.studio.rows())
        linked = {}
        for row in sorted(publications,key=lambda r:(r.get("published_at") or "",r["id"]),reverse=True):
            if row.get("catalog_id"):
                linked.setdefault(row["catalog_id"],[]).append(row)
        cards = [item for starter in catalog() for item in linked.get(starter["id"],[starter])]
        return cards + [p for p in publications if not p["catalog_id"]]

    def lookup(lesson_id):
        if not isinstance(lesson_id, str):
            raise HTTPException(422, "Choose a lesson.")
        if ID.fullmatch(lesson_id.partition("~")[0]):
            return app.state.studio.row(lesson_id)
        row = next((l for l in visible() if l["id"] == lesson_id or l.get("catalog_id") == lesson_id), None)
        if not row:
            raise HTTPException(404, "Lesson unavailable.")
        return row

    @app.get("/api/review/today")
    def today():
        due = review.schedule(app.state.root)
        now = review.clock().isoformat()
        items = []
        for row in visible():
            item = recall_item(row)
            if item:
                when = due.get((row["id"], item["version"]))
                if when is None or when <= now:
                    items.append({**item, "due_at": when})
        return sorted(items, key=lambda item: (item["due_at"] is None, item["due_at"] or ""))

    @app.post("/api/review/events")
    async def event(request: Request):
        body = await json_object(request)
        with app.state.studio.lock:
            row = lookup(body.get("lesson"))
            item = recall_item(row)
            if not item:
                raise HTTPException(422, "This lesson has no reviewed recall cue.")
            return review.record(app.state.root, row["id"], item["version"], body)

    @app.get("/api/learning/progress")
    def progress():
        with app.state.studio.lock:
            return review.progress(app.state.root,visible())

    @app.post("/api/learning/{lesson_id}/{action}")
    async def learning(request:Request,lesson_id:str,action:str):
        body=await json_object(request)
        with app.state.studio.lock:
            row=lookup(lesson_id)
            version=row.get("version","catalog-1")
            if body.get("version")!=version:
                raise HTTPException(409,"This expression has changed. Reopen it.")
            if action=="bookmark":
                return review.set_bookmark(app.state.root,row["id"],version,body.get("enabled"))
            if action!="event":
                raise HTTPException(404,"Unknown learning action.")
            return review.interact(app.state.root,row["id"],version,body)

    @app.get("/api/lessons")
    def library():
        items=visible()
        return [{**card,"unit_kind":row.get("unit_kind"),"in_context":bool(row.get("parent")),"isolated_audio":bool(row.get("parent") and row["audio"]["full"]["available"]),"collection":row.get("collection") or row["category"],
                 "speaker_label":row.get("speaker_info",{}).get("name",""),
                 "dialect":row.get("dialect",""),"context":row.get("context",""),
                 "vocabulary":row.get("vocabulary",""),"language":row.get("language",""),
                 "published_at":row.get("published_at"), "has_cue":bool(recall_item(row))}
                for card,row in zip(lesson_cards(items),items)]

    @app.get("/api/lessons/{lesson_id}")
    def detail(lesson_id: str):
        return learning_detail(lookup(lesson_id))

    def learning_detail(row):
        result = lesson_detail(row)
        if row.get("catalog_id"):
            original = next(l for l in catalog() if l["id"] == row["catalog_id"])
            result["units"] = lesson_detail(original)["units"]
        return {**result, **{k:row.get(k) for k in ("parent","children","interval","roman","unit_kind","context","language","dialect","vocabulary","equivalent","collection","edited_sequence","chain_drill","complete_playback","recording_context","specific_meaning","transcript","specific_context","context_prompt","activity","siblings","teaching_examples","meaning_source","teaching_role")},
                "spoken_check": spoken_response.eligible(row), "local_demo": True, "recall": recall_item(row)}

    def media(lesson_id, kind, idx=None):
        if not ID.fullmatch(lesson_id.partition("~")[0]):
            row=lookup(lesson_id)
            if not row.get("catalog_id"):
                raise HTTPException(404, lessons.MISSING_AUDIO_MESSAGE)
            lesson_id=row["id"]
        return Response(app.state.studio.media(lesson_id, kind, idx), media_type="audio/wav")

    @app.get("/api/lessons/{lesson_id}/audio/{kind}")
    def explanation(lesson_id: str, kind: str):
        if kind not in ("meaning","context","original","in_context"):
            raise HTTPException(404, lessons.MISSING_AUDIO_MESSAGE)
        return media(lesson_id, kind)

    @app.get("/api/lessons/{lesson_id}/long_audio")
    def expression(lesson_id: str):
        return media(lesson_id, "expression")

    @app.get("/api/lessons/{lesson_id}/segment/{idx}.wav")
    def cut(lesson_id: str, idx: int):
        return media(lesson_id, "expression", idx)

    @app.post("/api/studio/{lesson_id}/skip-context")
    async def skip_context(request:Request,lesson_id:str):
        operator(request)
        body=await json_object(request)
        studio=app.state.studio
        with studio.lock:
            state=studio.editable(lesson_id,body.get("revision"))
            if "expression" not in state["assets"] or "meaning" in state["assets"]:
                raise HTTPException(409,"Finish the expression take first.")
            state["skip_context"]=True
            studio.write(confined(studio.directory(lesson_id),"draft.json"),state)
            return {"saved":True}

    @app.get("/api/studio/guide/instruction/{step}")
    def studio_instruction(request:Request,step:str):
        operator(request)
        phrase=facilitator.GUIDE.get("studio-"+step)
        if not phrase:
            raise HTTPException(404,"Unknown Studio step.")
        return Response(facilitator.synthesize(phrase),media_type="audio/wav")

    @app.get("/api/studio/{lesson_id}/suggested-meaning/{key}")
    def suggested_meaning(request:Request,lesson_id:str,key:str,generation:int,revision:int):
        operator(request)
        studio=app.state.studio
        def meaning():
            with studio.lock:
                state=studio.editable(lesson_id,revision)
                studio.require_grant(state)
                if state.get("generation",0)!=generation:
                    raise HTTPException(409,"Reopen the latest draft before listening.")
                item=next((c for c in state.get("work",{}).get("candidates",[]) if c["key"]==key and c["status"] not in ("excluded","superseded")),None)
                if not item or not item.get("cue"):
                    raise HTTPException(404,"Record or enter a proposed meaning first.")
                return item["cue"]
        text=meaning()
        data=facilitator.synthesize(text)
        if meaning()!=text:
            raise HTTPException(409,"Meaning changed during playback.")
        return Response(data,media_type="audio/wav")

    @app.post("/api/learning/{lesson_id}/spoken/{attempt}/prepare")
    def prepare_response(request:Request,lesson_id:str,attempt:str):
        if request.state.role!="learner" or request.headers.get("x-maatu-response-permission")!="local-this-take":
            raise HTTPException(403,"Enable local processing for this response.")
        spoken_response.open_turn(app.state.root,lookup(lesson_id),attempt)
        if local_asr_status()!="configured":
            raise HTTPException(503,"Offline speech model unavailable. Compare by ear.")
        if not voice_compiler.BUSY.acquire(blocking=False):
            raise HTTPException(409,"Local model is busy.")
        try:
            from app.response_worker import warm
            return {"ready":warm()}
        finally:
            voice_compiler.BUSY.release()

    @app.post("/api/learning/{lesson_id}/spoken/{attempt}")
    async def spoken_check(request: Request, lesson_id: str, attempt: str):
        if request.state.role != "learner" or request.headers.get("x-maatu-response-permission") != "local-this-take":
            raise HTTPException(403,"Choose local processing for this response.")
        row=lookup(lesson_id)
        spoken_response.open_turn(app.state.root,row,attempt)
        data=await bounded_body(request,384*1024)
        outcome,text=await run_in_threadpool(spoken_response.evaluate,data,request.headers.get("content-type",""),row,visible(),request.headers.get("x-maatu-response-language","target"))
        if app.state.sessions.get(request.cookies.get("maatu_session",""))!="learner":
            raise HTTPException(403,"This learner session has ended.")
        return spoken_response.respond(app.state.root,lookup(lesson_id),attempt,outcome,text)

    @app.post("/api/learning/{lesson_id}/spoken/{attempt}/confirm")
    async def confirm_spoken(request: Request, lesson_id: str, attempt: str):
        if request.state.role != "learner":
            raise HTTPException(403,"Learner practice required.")
        body=await json_object(request)
        with app.state.studio.lock:
            return spoken_response.confirm(app.state.root,lookup(lesson_id),attempt,body)

    @app.post("/api/learning/voice-command")
    async def command_turn(request:Request):
        from app.voice_commands import recognize
        if request.state.role!="learner" or request.headers.get("x-maatu-command-turn")!="local":
            raise HTTPException(403,"Enable local feedback commands in learner practice.")
        data=await bounded_body(request,256*1024)
        return await run_in_threadpool(recognize,data,request.headers.get("content-type",""))

    @app.get("/api/facilitator/{lesson_id}/{task}")
    def facilitator_audio(request:Request,lesson_id:str,task:str,draft:bool=False):
        if draft:
            operator(request)
        def authorized():
            row=app.state.studio.row(lesson_id,preview=True) if draft else lookup(lesson_id)
            cue=recall_item(row)
            phrases={"instructions":"I am the Maatu AI practice guide. Listen, then try saying it.",
                     "meaning":row.get("meaning_en",""),"recall":(cue or {}).get("prompt",""),
                     "turn":"Your turn. Say the expression aloud.","help":"Listen to the reference, then repeat at your own pace.",
                     "next":"Your next activity follows your saved practice history."}
            phrases.update(facilitator.GUIDE)
            phrases.update({"response-"+k:v for k,v in spoken_response.MESSAGES.items()})
            if task=="scaffold" and not draft and request.state.role=="learner":
                choice=app.state.knowledge.select(app.state.root,visible(),lesson_id)
                phrases["scaffold"]=(choice.get("scaffold") or {}).get("text")
            text=phrases.get(task)
            if not text:
                raise HTTPException(404,"No approved cue available.")
            return text
        text=authorized()
        data=facilitator.synthesize(text)
        if authorized()!=text:
            raise HTTPException(409,"The learning material changed.")
        return Response(data,media_type="audio/wav")

    @app.get("/api/studio/{lesson_id}/processing")
    def processing(request:Request,lesson_id:str):
        operator(request)
        return {"phase":app.state.studio.processing.get(lesson_id,"waiting")}

    @app.post("/api/studio/{lesson_id}/create-lesson")
    async def create_lesson(request: Request, lesson_id: str):
        import asyncio
        from threading import Event
        operator(request)
        body = await json_object(request)
        cancelled = Event()
        task = asyncio.create_task(run_in_threadpool(voice_compiler.compile_lesson, app.state.studio,
                                                     lesson_id, body, cancelled))
        try:
            while not task.done():
                if await request.is_disconnected():
                    cancelled.set()
                await asyncio.wait({task}, timeout=0.4)
            return task.result()
        finally:
            cancelled.set()

    @app.post("/api/studio/{lesson_id}/compile")
    async def compile_draft(request:Request,lesson_id:str):
        operator(request)
        return await run_in_threadpool(voice_compiler.compile_region,app.state.studio,lesson_id,await json_object(request))

    @app.put("/api/studio/{lesson_id}/meaning/{key}")
    async def record_meaning(request:Request,lesson_id:str,key:str,revision:int,generation:int,replace_text:bool=False):
        operator(request)
        return await run_in_threadpool(app.state.studio.attach_meaning,lesson_id,key,revision,generation,
            await bounded_body(request,4*1024*1024),request.headers.get("content-type",""),replace_text)

    @app.get("/api/studio/{lesson_id}/meaning/{key}")
    def audition_meaning(request:Request,lesson_id:str,key:str):
        operator(request)
        studio=app.state.studio
        with studio.lock:
            state=studio.state(lesson_id)
            item=next((r for r in state.get("work",{}).get("candidates",[]) if r["key"]==key),None)
            note=studio.note(state,item)
            if not note:
                studio.require_grant(state)
                return Response(studio.teaching_audio(state,item,preview=True),media_type="audio/wav")
            return Response(studio.asset(studio.directory(lesson_id),note["name"]).read_bytes(),media_type="audio/wav")

    @app.get("/api/learning/selection")
    def selection(request:Request,lesson:str="",situation:str="",language:str=""):
        with app.state.studio.lock:
            return app.state.knowledge.select(app.state.root,visible(),lesson,situation,language,request.state.role=="learner")

    @app.get("/api/developer/graph")
    def inspect_graph(request: Request):
        operator(request)
        if os.getenv("MAATU_GRAPH_INSPECT")!="1":
            raise HTTPException(404,"Graph inspection is disabled.")
        with app.state.studio.lock:
            return app.state.knowledge.inspect(app.state.root,visible())

    @app.get("/api/learning/lexicon")
    def public_text(q:str=""):
        return [r for r in lexicon.rows(app.state.root) if q.casefold() in (r["lookup"]+" "+r["gloss"].casefold())][:30]

    @app.get("/api/studio/manage")
    def management(request: Request):
        operator(request)
        return app.state.studio.management(drafts=True)

    def import_targets():
        # Only the founder's starter phrases are eligible for a new recorded grant.
        return [{"id": r["id"], "title": r["title"], "cue": r["meaning_en"],
                 "pairs":[[p["start_ms"],p["end_ms"]] for p in lesson_detail(r)["units"][0]["chain_pairs"]]}
                for r in catalog() if r["speaker"] == "aditya" and r["type"] == "phrase"]

    @app.get("/api/studio/catalog")
    def studio_catalog(request: Request):
        operator(request)
        return import_targets()

    @app.post("/api/studio/drafts", status_code=201)
    async def draft(request: Request):
        operator(request)
        body = await json_object(request)
        if body.get("catalog_id") is not None and body["catalog_id"] not in [t["id"] for t in import_targets()]:
            raise HTTPException(422, "Choose an eligible starter phrase or create a new lesson.")
        return app.state.studio.create(body)

    @app.get("/api/studio/{lesson_id}/grant-review")
    def hear_grant(request:Request,lesson_id:str,revision:int):
        operator(request)
        studio=app.state.studio
        with studio.lock:
            audio,_,proof=studio.grant_review(studio.editable(lesson_id,revision))
            return Response(audio,media_type="audio/wav",headers={"X-Maatu-Grant":proof,"Cache-Control":"no-store"})

    @app.post("/api/studio/{lesson_id}/grant-confirmation")
    async def confirm_grant(request:Request,lesson_id:str):
        operator(request)
        return app.state.studio.confirm_grant(lesson_id,await json_object(request))

    @app.put("/api/studio/{lesson_id}/capture/{kind}")
    async def capture(request: Request, lesson_id: str, kind: str, revision: int, source: str = "microphone"):
        operator(request)
        app.state.studio.state(lesson_id)
        data = await bounded_body(request, 4 * 1024 * 1024)
        return await run_in_threadpool(app.state.studio.capture, lesson_id, kind, revision,
                                       data, request.headers.get("content-type", ""), source, request.headers.get("x-maatu-self-audio",""))

    @app.get("/api/studio/{lesson_id}/preview")
    def preview(request: Request, lesson_id: str, revision: int, start: int, end: int):
        operator(request)
        return Response(app.state.studio.preview(lesson_id, revision, start, end), media_type="audio/wav")

    @app.put("/api/studio/{lesson_id}/batch-source")
    async def batch_source(request:Request,lesson_id:str,revision:int,expected_sha256:str,single_speaker:bool=False):
        operator(request)
        if not single_speaker or not re.fullmatch("[0-9a-f]{64}",expected_sha256):
            raise HTTPException(422,"Select a matching draft package and confirm one speaker.")
        state=app.state.studio.state(lesson_id)
        app.state.studio.require_grant(state)
        if any(state["grant"].get(k) for k in ("hosted_public_audio","hosted_public_text","self_audio")):
            raise HTTPException(403,"This import requires a local-only contribution.")
        data=await bounded_body(request,24*1024*1024)
        return await run_in_threadpool(app.state.studio.capture,lesson_id,"expression",revision,data,
                                       request.headers.get("content-type",""),"import","",expected_sha256)

    @app.post("/api/studio/{lesson_id}/batch")
    async def import_package(request:Request,lesson_id:str,revision:int,generation:int,single_speaker:bool=False):
        operator(request)
        if not single_speaker:
            raise HTTPException(422,"Confirm that the recorded grant covers the only voice in this file.")
        from app.batch_import import import_into
        package=await json_object(request,1024*1024)
        try:
            return import_into(app.state.studio,lesson_id,revision,generation,package)
        except (TypeError,KeyError,ValueError,AttributeError,IndexError,RecursionError):
            raise HTTPException(422,"Invalid draft package structure. Export the package again.")

    @app.get("/api/studio/{lesson_id}/draft")
    def resume(request:Request,lesson_id:str):
        operator(request)
        return app.state.studio.resume(lesson_id)

    @app.put("/api/studio/{lesson_id}/draft")
    async def checkpoint(request:Request,lesson_id:str):
        operator(request)
        return app.state.studio.save_work(lesson_id,await json_object(request,131072))

    @app.get("/api/studio/{lesson_id}/rehearsal")
    def rehearsal(request:Request,lesson_id:str):
        operator(request)
        row=app.state.studio.row(lesson_id,preview=True)
        return learning_detail(row)

    @app.get("/api/studio/{lesson_id}/rehearsal/{kind}")
    def rehearsal_audio(request:Request,lesson_id:str,kind:str,idx:int|None=None):
        operator(request)
        return Response(app.state.studio.media(lesson_id,kind,idx,preview=True),media_type="audio/wav")

    @app.post("/api/studio/{lesson_id}/approve")
    async def approve(request: Request, lesson_id: str):
        operator(request)
        return app.state.studio.approve(lesson_id, await json_object(request))

    @app.post("/api/studio/{lesson_id}/publish")
    async def publish(request: Request, lesson_id: str):
        operator(request)
        result=app.state.studio.publish(lesson_id, await json_object(request))
        await run_in_threadpool(selection,request)
        return result

    @app.post("/api/studio/{lesson_id}/{action}")
    def lifecycle(request: Request, lesson_id: str, action: str):
        operator(request)
        if action not in ("hide", "withdraw", "erase"):
            raise HTTPException(404, "Unknown action.")
        with app.state.studio.lock:
            result=app.state.studio.lifecycle(lesson_id, action)
            app.state.knowledge.clear()
            return result

    @app.get("/lesson.html")
    def local_player():
        from fastapi.responses import FileResponse
        return FileResponse(STATIC / "practice.html")

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app


app = create_app()

def run_demo(port=8080, browser_open=None):
    import socket
    import webbrowser
    import uvicorn

    scope=os.getenv("MAATU_AUDIENCE","local")
    runtime=Path(os.environ.get("MAATU_RUNTIME",""))
    expected={"stage":"round3-stage","local":"round3-rehearsal"}.get(scope)
    if runtime.name!=expected:
        raise RuntimeError("Use the dedicated rehearsal or stage runtime for the demonstration.")
    # Own the listener before handing a single-use capability to the local browser.
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1",port))
        listener.listen()
        origin=f"http://127.0.0.1:{listener.getsockname()[1]}"
        def launch(key):
            if (browser_open or webbrowser.open_new_tab)(origin+"/demo.html#"+key) is False:
                raise RuntimeError("Set a default browser and relaunch the demonstration.")
        config=uvicorn.Config(create_app(open_demo=launch),proxy_headers=False,host="127.0.0.1",port=port)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    import argparse
    import uvicorn
    parser=argparse.ArgumentParser()
    parser.add_argument("--demo",action="store_true")
    if parser.parse_args().demo:
        run_demo()
    else:
        uvicorn.run(app,host="127.0.0.1",port=8080,proxy_headers=False)
