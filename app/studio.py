"""Private, single-worker intake. Only an atomically published manifest is discoverable."""
import hashlib
import hmac
import secrets
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from fastapi import HTTPException

from app import alignment
from app import studio_audio, curation, learning_units
from app.contributions import Contributions

ID = re.compile(r"studio_[0-9a-f]{32}")
ASSET = re.compile(r"[0-9a-f]{32}\.wav")
KINDS = ("consent", "expression", "meaning")
MAX_PARTS = 32


def unavailable():
    raise HTTPException(404, "Recording or lesson unavailable.")


def confined(parent, name):
    path = parent / name
    if path.is_symlink() or path.resolve().parent != parent:
        unavailable()
    return path


def atomic(path, data):
    tmp = confined(path.parent, uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def label(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise HTTPException(422, "Enter a short title, speaker label and reviewed meaning cue.")
    return value.strip()


class Studio:
    def __init__(self, runtime, audience):
        self.runtime = runtime
        self.processing = {}
        self.challenge_key = secrets.token_bytes(32)
        self.root = confined(runtime, "intake")
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.audience = audience
        self.lock = RLock()
        self.documents = Contributions(runtime,self.root,confined,ID)
        # Only complete pending erasures. Drafts are intentionally resumable.
        for path in self.root.iterdir():
            if path.name.startswith(".erase-") and ID.fullmatch(path.name[7:]):
                self.finish_erasure(path.name[7:])
                continue
    def write(self,path,state):
        self.documents.put(path,state,save)

    def directory(self, lesson):
        if not isinstance(lesson, str) or not ID.fullmatch(lesson):
            unavailable()
        return confined(confined(self.runtime, "intake"), lesson)

    def asset(self, directory, name):
        if not isinstance(name, str) or not ASSET.fullmatch(name):
            unavailable()
        path = confined(directory, name)
        if not path.is_file() or path.stat().st_nlink != 1:
            unavailable()
        return path

    def state(self, lesson, published=False, include_withdrawn=False):
        directory = self.directory(lesson)
        if not include_withdrawn and confined(directory, "withdrawn").exists():
            unavailable()
        path = confined(directory, "published.json" if published else "draft.json")
        if not directory.is_dir():
            unavailable()
        try:
            state,status = self.documents.get(lesson,published)
            if not state or (status=="withdrawn" and not include_withdrawn):
                unavailable()
            if state["id"] != lesson or state["grant"]["audience"] != self.audience:
                unavailable()
            grant = state["grant"]
            if grant["practice"] is not True or (self.audience == "stage" and
                    (grant["stage"] is not True or grant["filming"] is not True)):
                unavailable()
            if published:
                assets = [self.asset(directory, state["assets"][k]["name"]) for k in (KINDS[:2] if state.get("skip_context") else KINDS)]
                if len(set(assets)) != len(assets) or state["approval"]["reviewed"] is not True:
                    unavailable()
                if state["approval"]["revision"] != state["revision"] or not state["cue"]:
                    unavailable()
                spans = state["approval"]["spans"]
                duration = state["assets"]["expression"]["duration"]
                position = 0
                for start, end in sorted(spans):
                    if type(start) is not int or type(end) is not int or not position <= start < end <= duration:
                        unavailable()
                    position = end
                if not spans or len(spans) > MAX_PARTS:
                    unavailable()
                if "work" in state:
                    try:
                        work = curation.checkpoint(state, state["work"])
                        kept = curation.expressions(work)
                    except HTTPException:
                        unavailable()
                    if [item["span"] for item in kept] != spans or kept[0]["cue"] != state["cue"]:
                        unavailable()
            return state
        except (OSError, ValueError, KeyError, TypeError):
            unavailable()

    def create(self, body):
        if body.get("permission") is not True or body.get("practice") is not True:
            raise HTTPException(422, "Ask the speaker before recording consent or practice material.")
        if body.get("audience") != self.audience:
            raise HTTPException(403, "Audience does not match this runtime.")
        if self.audience == "stage" and not (body.get("stage") is True and body.get("filming") is True):
            raise HTTPException(403, "Stage playback and organizer filming both need permission.")
        if body.get("self_audio") and body.get("hosted_public_audio"):
            raise HTTPException(422,"Choose either your own voice or a cleared public import.")
        grant = {"self_audio":body.get("self_audio") is True, "practice": True, "audience": self.audience, "stage": body.get("stage") is True,
                 "filming": body.get("filming") is True, "backup": body.get("backup") is True, "at": datetime.now(timezone.utc).isoformat(),
                 "complete_playback":body.get("complete_playback") is True, "local_analysis":body.get("local_analysis") is True, "hosted_public_audio":body.get("hosted_public_audio") is True, "hosted_public_text":body.get("hosted_public_text") is True,
                 "withdrawal": "Ask the device operator to withdraw this lesson."}
        lesson = "studio_" + uuid4().hex
        state = {"id": lesson, "title": curation.string(body.get("title",""), 100), "speaker": label(body.get("speaker"), 60),
                 "grant": grant, "assets": {}, "revision": 0, "catalog_id": body.get("catalog_id")}
        state.update(category=curation.string(body.get("category","A word or expression"),80),
                     collection=curation.string(body.get("collection",""),100),
                     language=curation.string(body.get("language","English"),30))
        if state["language"] not in curation.LANGUAGES:
            raise HTTPException(422, "Choose an available explanation language.")
        directory = self.directory(lesson)
        directory.mkdir(mode=0o700)
        self.write(confined(directory, "draft.json"), state)
        return {"id": lesson, "revision": 0}

    def editable(self, lesson, revision):
        state = self.state(lesson)
        if self.documents.get(lesson,True)[0] or state["revision"] != revision:
            raise HTTPException(409, "This take changed or is already published.")
        return state

    def grant_binding(self, state):
        asset=state["assets"].get("consent")
        if not asset:
            return None
        evidence=[state["id"],state["speaker"],state["grant"],asset["name"],asset.get("source_sha256")]
        return hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()

    def grant_review(self, state):
        asset=state["assets"].get("consent")
        if not asset:
            raise HTTPException(409,"Record the permission first.")
        audio=self.asset(self.directory(state["id"]),asset["name"]).read_bytes()
        digest=hashlib.sha256(audio).hexdigest()
        proof=hmac.digest(self.challenge_key,(self.grant_binding(state)+digest).encode(),"sha256").hex()
        return audio,digest,proof

    def confirm_grant(self, lesson, body):
        with self.lock:
            state=self.editable(lesson,body.get("revision"))
            _,digest,proof=self.grant_review(state)
            if body.get("confirmed") is not True or body.get("proof")!=proof:
                raise HTTPException(409,"Replay this permission recording and confirm the displayed scope.")
            state["grant_confirmation"]={"binding":self.grant_binding(state),"wav":digest,
                                         "at":datetime.now(timezone.utc).isoformat()}
            self.write(self.directory(lesson)/"draft.json",state)
            return {"confirmed":True}

    def require_grant(self,state):
        confirmation=state.get("grant_confirmation",{})
        if not confirmation or confirmation.get("binding")!=self.grant_binding(state):
            raise HTTPException(409,"Listen to the recorded permission and confirm its scope first.")
        if self.grant_review(state)[1]!=confirmation.get("wav"):
            raise HTTPException(409,"Permission recording changed. Review the recorded grant again.")

    def capture(self, lesson, kind, revision, data, mime, source="microphone", self_sha="", batch_sha=""):
        with self.lock:
            state = self.state(lesson)
            if self.documents.get(lesson,True)[0]:
                raise HTTPException(409, "This lesson is already published.")
            if source not in ("microphone", "import"):
                raise HTTPException(422, "Choose Record or Import.")
            receipt = {"revision": revision, "kind": kind, "mime": mime, "source": source,
                       "sha256": hashlib.sha256(data).hexdigest()}
            if batch_sha:
                self.require_grant(state)
                if kind!="expression" or source!="import" or any(state["grant"].get(k) for k in ("hosted_public_audio","hosted_public_text","self_audio")):
                    raise HTTPException(403,"Import packages only into a confirmed local-only contribution.")
                if batch_sha!=receipt["sha256"]:
                    raise HTTPException(422,"The selected package and original recording have different hashes.")
                if state.get("work") or state.get("approval"):
                    raise HTTPException(409,"Start a fresh contribution to import a package.")
                receipt["batch_source"]=True
            if self_sha:
                if kind!="expression" or not state["grant"].get("self_audio") or self_sha!=receipt["sha256"]:
                    raise HTTPException(403,"Authorization must match this exact take and its speaker grant.")
                receipt["self_authorized_sha256"]=self_sha
            if state.get("last_capture") == receipt:
                return {"revision": state["revision"], "spans": state["proposals"] if kind == "expression" else []}
            if state["revision"] != revision:
                raise HTTPException(409, "This take changed. Discard or restart the draft.")
            if kind not in KINDS:
                unavailable()
            if kind != "consent":
                self.require_grant(state)
            if kind != "consent" and "consent" not in state["assets"]:
                raise HTTPException(409, "Record the speaker's consent first.")
            if kind == "consent" and state["assets"]:
                raise HTTPException(409, "Start a new draft to change the grant.")
            pcm = studio_audio.normalize(data, mime, 600) if batch_sha else studio_audio.normalize(data, mime)
            if kind=="consent":
                studio_audio.check_permission_signal(pcm)
            spans = [[0,len(pcm)//32]] if batch_sha else studio_audio.proposals(pcm) if kind=="expression" else []
            directory = self.directory(lesson)
            previous = state["assets"].get(kind)
            name = uuid4().hex + ".wav"
            original = name[:-4] + ".source"
            atomic(confined(directory, original), data)
            atomic(confined(directory, name), studio_audio.wav_bytes(pcm))
            state["assets"][kind] = {"name": name, "duration": len(pcm) // 32, "source": source,
                                     "original": original, "source_sha256": receipt["sha256"]}
            if self_sha:
                state["assets"][kind]["self_authorized_sha256"]=self_sha
            if kind == "expression":
                state["proposals"] = spans
                state.pop("work", None)
                state.pop("unit_cuts",None)
                state.pop("batch_import",None)
                state.pop("notes",None)
                state.pop("ml_candidates",None)
            state.pop("approval", None)
            state.pop("approved_at", None)
            state["last_capture"] = receipt
            state["revision"] += 1
            self.write(confined(directory, "draft.json"), state)
            if previous:
                self.asset(directory, previous["name"]).unlink()
                if previous.get("original"):
                    confined(directory, previous["name"][:-4]+".source").unlink(missing_ok=True)
            return {"revision": state["revision"], "spans": spans}

    def attach_meaning(self, lesson, key, revision, generation, data, mime, replace_text=False):
        with self.lock:
            state=self.editable(lesson,revision)
            self.require_grant(state)
            work=state.get("work",{})
            item=next((r for r in work.get("candidates",[]) if r["key"]==key and r["status"] not in ("excluded","superseded")),None)
            if not item or state.get("generation",0)!=generation:
                raise HTTPException(409,"Save and select the current expression first.")
            pcm=studio_audio.normalize(data,mime)
            directory=self.directory(lesson)
            name=uuid4().hex
            atomic(confined(directory,name+".source"),data)
            atomic(confined(directory,name+".wav"),studio_audio.wav_bytes(pcm))
            state.get("ml_candidates",{}).pop(key,None)
            previous=state.setdefault("notes",{}).get(key)
            state["notes"][key]={"name":name+".wav","span":item["span"][:],"digest":hashlib.sha256(data).hexdigest()}
            state.pop("approval",None)
            item["status"]="edited"
            item["teaching_reviewed"]=False
            item["reviewed_forms"]=[]
            if replace_text or "candidate" in item.get("origin",""):
                for unit in item.get("learning_units",[]):
                    unit["included"]=False
                item["cue"]=""
                for field in ("vocabulary","equivalent","pattern","context_prompt","concept","situation","activity"):
                    item[field]=""
                item["origin"]="Spoken correction"
            work["order"]=[k for k in work["order"] if k!=key]
            state["generation"]+=1
            self.write(confined(directory,"draft.json"),state)
            if previous:
                for ext in (".wav",".source"):
                    confined(directory,previous["name"][:-4]+ext).unlink(missing_ok=True)
            return self.draft_view(state)

    @staticmethod
    def note(state,item):
        value=state.get("notes",{}).get(item["key"]) if item else None
        return value if value and value["span"]==item["span"] else None

    def teaching_audio(self,state,item,preview=False):
        from app.teaching_import import component
        record=component(state,item,reviewed=not preview)
        if not record or not record["notes"]:
            unavailable()
        path=self.asset(self.directory(state["id"]),state["assets"]["expression"]["name"])
        return studio_audio.excerpts(path,[n["span"] for n in record["notes"]],gap_ms=250)

    def draft_view(self, state):
        return {"confirmed":bool(state.get("grant_confirmation") and state["grant_confirmation"]["binding"]==self.grant_binding(state)),
                "id": state["id"], "revision": state["revision"], "generation": state.get("generation",0),
                "title": state["title"], "speaker": state["speaker"], "category": state.get("category","Expression"),
                "catalog_id": state.get("catalog_id"), "grant":state["grant"],
                "ml_candidates":state.get("ml_candidates",{}),"skip_context":state.get("skip_context",False),"notes":{key:val["span"] for key,val in state.get("notes",{}).items()},
                "assets": {k:v["duration"] for k,v in state["assets"].items()},
                "unit_cuts":state.get("unit_cuts",{}),"batch_import":state.get("batch_import"),
                "proposals": state.get("proposals",[]), "work":state.get("work") or curation.initial(state)}

    def resume(self, lesson):
        with self.lock:
            state=self.state(lesson)
            self.editable(lesson,state["revision"])
            return self.draft_view(state)

    def save_work(self, lesson, body):
        with self.lock:
            state=self.editable(lesson,body.get("revision"))
            work=curation.checkpoint(state,body.get("work"))
            if work != state.get("work"):
                if body.get("generation") != state.get("generation",0):
                    raise HTTPException(409,"A newer draft was saved. Reopen the draft before editing.")
                previous={c["key"]:c for c in state.get("work",{}).get("candidates",[])}
                for item in work["candidates"]:
                    key=item["key"]
                    old=previous.get(key)
                    result=state.get("ml_candidates",{}).get(key)
                    if not old or not result:
                        continue
                    evidence_changed=(item["span"]!=result["span"] or
                                      any(old.get(k) and old.get(k)!=item[k] for k in ("transcript","cue")))
                    if evidence_changed:
                        stale_claim=any(u['included'] for u in item['learning_units'])
                        for unit in item['learning_units']:
                            unit['included']=False
                        for field,value in result.get("suggestions",{}).items():
                            if field not in ("cue","transcript") and item.get(field)==value:
                                item[field]=""
                                stale_claim=True
                        if item["span"]!=result["span"]:
                            state["ml_candidates"].pop(key,None)
                        else:
                            # Keep suggestions available for a new review, outside the teaching fields.
                            result["recheck"]=True
                            result["transcript"]=item["transcript"]
                            result["suggestions"]["cue"]=item["cue"]
                            term=result["suggestions"].get("vocabulary")
                            if term and not re.search(r"(?<!\w)"+re.escape(term)+r"(?!\w)",item["transcript"],re.I):
                                result["suggestions"].pop("vocabulary")
                        if stale_claim and item["status"]=="kept":
                            item["status"]="edited"
                            work["order"].remove(key)
                state.update(work=work, generation=state.get("generation",0)+1, title=work["title"])
                state.pop("approval",None)
                self.write(confined(self.directory(lesson),"draft.json"),state)
            return self.draft_view(state)

    def bounds(self, state, start, end):
        duration = state["assets"].get("expression", {}).get("duration", 0)
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= duration or end-start < 80:
            raise HTTPException(422, "Keep at least 0.080 seconds within the recorded expression.")

    def preview(self, lesson, revision, start, end):
        with self.lock:
            state = self.editable(lesson, revision)
            self.require_grant(state)
            self.bounds(state, start, end)
            return studio_audio.excerpts(self.asset(self.directory(lesson), state["assets"]["expression"]["name"]), [(start, end)])

    def validate_approval(self, directory, state, body):
        self.require_grant(state)
        if "generation" in body and state.get("generation",0) != body["generation"]:
            raise HTTPException(409, "Another tab edited this draft. Reopen it and review the latest selections.")
        if body.get("reviewed") is not True or set(state["assets"]) != set(KINDS[:2] if state.get("skip_context") else KINDS):
            raise HTTPException(422, "Review the expression, explanation and recorded grant before publication.")
        for value in state["assets"].values():
            self.asset(directory, value["name"])
        spans = body.get("spans")
        if not isinstance(spans, list) or not 0 < len(spans) <= MAX_PARTS:
            raise HTTPException(422, "Review between 1 and 32 teaching excerpts.")
        for interval in spans:
            if not isinstance(interval, list) or len(interval) != 2:
                raise HTTPException(422, "Each excerpt needs a start and an end.")
            self.bounds(state, *interval)
        ordered = sorted(spans)
        if any(a[1]>b[0] for a,b in zip(ordered,ordered[1:])):
            raise HTTPException(422,"Remove overlapping teaching expressions.")
        if "work" in state:
            items=curation.expressions(state["work"])
            if spans != [i["span"] for i in items] or body.get("cue") != items[0]["cue"]:
                raise HTTPException(409,"Save and confirm the current learning sequence.")
        return {**({"generation":body["generation"]} if "generation" in body else {}), "revision": state["revision"], "reviewed": True, "spans": spans, "cue": label(body.get("cue"), 220)}

    def approve(self, lesson, body):
        with self.lock:
            state = self.editable(lesson, body.get("revision"))
            directory = self.directory(lesson)
            state["approval"] = self.validate_approval(directory, state, body)
            state["approved_at"] = datetime.now(timezone.utc).isoformat()
            self.write(confined(directory, "draft.json"), state)
            return {"revision": state["revision"]}

    def publish(self, lesson, body):
        with self.lock:
            directory = self.directory(lesson)
            path = confined(directory, "published.json")
            if self.documents.get(lesson,True)[0]:
                state = self.state(lesson, published=True)
                if state["approval"] != body:
                    raise HTTPException(409, "This lesson has already been published.")
                return {"id": lesson}
            state = self.editable(lesson, body.get("revision"))
            approval = self.validate_approval(directory, state, body)
            if approval != state.get("approval"):
                raise HTTPException(409, "The final cuts or cue have changed. Return to approval, confirm and retry.")
            catalog_id = state.get("catalog_id")
            if catalog_id and any(row["catalog_id"] == catalog_id and row["state"] != "withdrawn"
                                  for row in self.management()):
                raise HTTPException(409, "This catalog lesson already has a publication. Withdraw it before replacing it.")
            state["cue"] = approval["cue"]
            state["published_at"] = datetime.now(timezone.utc).isoformat()
            state.pop("ml_candidates",None)
            self.write(path, state)
            return {"id": lesson}

    def material(self, reference, preview=False):
        lesson, _, key = reference.partition("~")
        state = self.state(lesson, published=not preview)
        if preview:
            self.require_grant(state)
        if preview and not state.get("approval"):
            raise HTTPException(409,"Approve the current selection before learner preview.")
        work = state.get("work")
        if work:
            items = curation.expressions(work)
            item = next((i for i in items if i["key"]==key),None) if key else items[0]
            if not item:
                unavailable()
            return state,item
        if key:
            unavailable()
        return state,None

    def whole_allowed(self,state):
        if not state["grant"].get("complete_playback") or not state.get("approval"):
            return False
        pos=0
        for start,end in sorted(state["approval"]["spans"]):
            if start!=pos:
                return False
            pos=end
        return pos==state["assets"]["expression"]["duration"]

    def row(self, lesson, preview=False):
        if lesson.count("~")==2:
            parent,unit_id=lesson.rsplit("~",1)
            state,item=self.material(parent,preview)
            unit=next((u for u in (item or {}).get("learning_units",[]) if u["id"]==unit_id and u["included"]),None)
            if not unit:
                unavailable()
            cut=alignment.current(state,item,unit) if unit.get("use_clip") else None
            source=self.row(parent,preview)
            return {**source,"id":lesson,"catalog_id":None,"parent":parent,"unit_kind":unit["kind"],
                    "teaching_role":None,"teaching_examples":[],"meaning_source":None,"transcript":unit["target"],"roman":unit["roman"],"title":unit["roman"],"meaning_en":unit["meaning"],
                    "reviewed_forms":unit.get("reviewed_forms") or (source.get("reviewed_forms",[]) if source.get("transcript")==unit["target"] else []),
                    "description":unit["meaning"],"specific_context":unit.get("context",""),"context_prompt":"",
                    "equivalent":unit["source"] if unit["kind"]=="bridge" else "", "vocabulary":unit["target"],
                    "audio":{"full":{"available":bool(cut)},"in_context":{"available":True}},
                    "segments":[],"specific_meaning":False,"complete_playback":False,"chain_drill":False,
                    "siblings":source["children"],"children":[],"recording_context":False,"interval":cut["span"] if cut else None,"activity":"","pattern":"","concept":""}
        state,item=self.material(lesson,preview)
        work=state.get("work",{})
        spans=state["approval"]["spans"]
        canonical=state["id"]
        first=True
        if item:
            canonical+="~"+item["key"]
            first=item["key"]==work["order"][0]
            a,b=item["span"]
            spans=item.get("chain") or ([[a,item["split"]],[item["split"],b]] if item["split"] else [])
        cue=item["cue"] if item else state["approval"]["cue"]
        roman=learning_units.clean_roman((item or {}).get("roman"),(item or {}).get("transcript",""))
        children=[canonical+"~"+u["id"] for u in (item or {}).get("learning_units",[]) if u["included"]]
        from app.teaching_import import component
        teaching=component(state,item,reviewed=True)
        examples=[]
        if teaching and teaching["role"]=="headword":
            examples=[state["id"]+"~"+c["key"] for c in work.get("candidates",[]) if c["status"]=="kept" and
                      (rec:=component(state,c,reviewed=True)) and rec["role"]=="example" and rec["headword_key"]==item["key"]]
        recorded=bool(self.note(state,item) or teaching and teaching["notes"])
        return {"teaching_role":teaching["role"] if teaching else None,"teaching_examples":examples,"meaning_source":teaching["meaning_source"] if teaching else None,
                "roman":roman,"children":children,"unit_kind":"context" if item and (len(item.get("transcript","").split())>8 or item["span"][1]-item["span"][0]>8500) else "expression","id":canonical, "catalog_id":state.get("catalog_id") if first else None,
                "version":str(state["revision"]), "type":"long_form","order":0,
                "category":state.get("category","Studio"), "speaker":"studio","speaker_info":{"name":state["speaker"]},
                "title":((item["name"] or roman) if item else "") or state["title"],"description":cue,"meaning_en":cue,
                **({k:item.get(k,"") for k in ("transcript","specific_context","concept","situation","pattern","dialect_note","context_prompt","activity","origin")} if item else {}),
                "collection":work.get("collection") or state["title"], "context":work.get("context",""),
                "dialect":work.get("dialect",""),"language":work.get("language",""),
                "vocabulary":item["vocabulary"] if item else "", "equivalent":item["equivalent"] if item else "",
                "reviewed_forms":(item or {}).get("reviewed_forms",[]),"source_id":state["id"],"interval":item["span"] if item else None, "complete_playback":self.whole_allowed(state),
                "recording_context":"meaning" in state["assets"],"specific_meaning":recorded, "siblings":[state["id"]+"~"+k for k in work.get("order",[])],
                "chain_drill":bool(item and item.get("chain")), "edited_sequence":not item and len(spans)>1, "published_at":state.get("published_at"),
                "audio":{"full":{"available":True},"meaning":{"available":bool(recorded or "meaning" in state["assets"])}},
                "segments":[{"idx":i,"start_ms":s,"end_ms":e,"gist":None} for i,(s,e) in enumerate(spans)]}

    def rows(self):
        with self.lock:
            for directory in sorted(self.root.iterdir()):
                if not ID.fullmatch(directory.name):
                    continue
                try:
                    if self.documents.get(directory.name,True)[1]=="active" and not confined(self.directory(directory.name), "hidden").exists():
                        state = self.state(directory.name, published=True)
                        for key in state.get("work",{}).get("order",[""]):
                            row=self.row(directory.name + ("~"+key if key else ""))
                            yield row
                            for child in row["children"]:
                                yield self.row(child)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise

    def media(self, lesson, kind, idx=None, preview=False):
        with self.lock:
            if lesson.count("~")==2:
                child=self.row(lesson,preview)
                if idx is None and kind=="in_context":
                    return self.media(child["parent"],"expression",preview=preview)
                if idx is None and kind=="expression" and child["interval"]:
                    state,_=self.material(child["parent"],preview)
                    path=self.asset(self.directory(state["id"]),state["assets"]["expression"]["name"])
                    return studio_audio.excerpts(path,[child["interval"]])
                unavailable()
            state,item = self.material(lesson,preview)
            if kind=="original":
                if not self.whole_allowed(state):
                    unavailable()
                return self.asset(self.directory(state["id"]),state["assets"]["expression"]["name"]).read_bytes()
            if kind=="meaning" and (note:=self.note(state,item)):
                return self.asset(self.directory(state["id"]),note["name"]).read_bytes()
            if kind=="meaning":
                from app.teaching_import import component
                record=component(state,item,reviewed=True)
                if record and record["notes"]:return self.teaching_audio(state,item)
            if kind not in ("expression", "meaning","context"):
                unavailable()
            asset=state["assets"].get("meaning" if kind=="context" else kind)
            if not asset:
                unavailable()
            path=self.asset(self.directory(state["id"]),asset["name"])
            if kind in ("meaning","context"):
                return path.read_bytes()
            spans = state["approval"]["spans"]
            if idx is None:
                return studio_audio.excerpts(path, [item["span"]] if item else spans)
            if item:
                a,b=item["span"]
                spans=item.get("chain") or ([[a,item["split"]],[item["split"],b]] if item["split"] else [])
            if not 0 <= idx < len(spans):
                unavailable()
            return studio_audio.excerpts(path, [spans[idx]])

    def management(self, drafts=False):
        rows = []
        with self.lock:
            for directory in self.root.iterdir():
                if not ID.fullmatch(directory.name):
                    continue
                try:
                    directory = self.directory(directory.name)
                    published = self.documents.get(directory.name,True)[0] is not None
                    if not published and not drafts:
                        continue
                    state = self.state(directory.name, include_withdrawn=True)
                    lifecycle=self.documents.get(directory.name)[1]
                    status = lifecycle if lifecycle in ("withdrawn","hidden") else ("published" if published else "draft")
                    if confined(directory, "withdrawn").exists():
                        status = "withdrawn"
                    elif confined(directory, "hidden").exists():
                        status = "hidden"
                    rows.append({"id": directory.name, "title": state["title"], "state": status,
                                 "catalog_id": state.get("catalog_id"), "speaker":state["speaker"],
                                 "collection":state.get("work",{}).get("collection") or state.get("collection",""),
                                 "updated":state.get("published_at",state["grant"]["at"]),
                                 "kept":len(state.get("work",{}).get("order",[])),
                                 "expressions":[self.row(state["id"]+"~"+key)["title"] for key in state.get("work",{}).get("order",[])] if status=="published" else []})
                except HTTPException:
                    continue
        return rows

    def purge_files(self, directory):
        for path in directory.iterdir():
            if ASSET.fullmatch(path.name) or re.fullmatch(r"[0-9a-f]{32}\.(tmp|source)", path.name) or path.name in (
                "draft.json", "published.json", "withdrawn", "hidden"):
                confined(directory, path.name).unlink(missing_ok=True)
        directory.rmdir()

    def finish_erasure(self, lesson):
        # Recoverable across a restart after the atomic move out of discovery.
        trash = confined(self.root, ".erase-" + lesson)
        with closing(sqlite3.connect(self.runtime / "review.sqlite3")) as conn, conn:
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("DELETE FROM contribution WHERE id=?",(lesson,))
            for table in ("review","interaction","bookmark","skill_observation","spoken_assessment"):
                conn.execute(f"DELETE FROM {table} WHERE lesson=? OR substr(lesson,1,?)=?",
                             (lesson,len(lesson)+1,lesson+"~"))
        self.purge_files(trash)

    def lifecycle(self, lesson, action):
        with self.lock:
            directory = self.directory(lesson)
            if not directory.is_dir():
                if action == "erase" and confined(self.root, ".erase-" + lesson).is_dir():
                    self.finish_erasure(lesson)
                    return {"state": action}
                unavailable()
            self.state(lesson, include_withdrawn=True)
            if action == "hide":
                confined(directory, "hidden").touch(mode=0o600)
            else:
                confined(directory, "withdrawn").touch(mode=0o600)
            self.documents.lifecycle(lesson,"hidden" if action=="hide" else "withdrawn")
            if action == "erase":
                os.replace(directory, confined(self.root, ".erase-" + lesson))
                self.finish_erasure(lesson)
            return {"state": action}
