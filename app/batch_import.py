"""Import only metadata from a selected maatu-batch package into a consented local draft."""
import hashlib
import json
import re
from fastapi import HTTPException
from app import alignment, curation, learning_units, teaching_import


def invalid(message):
    raise HTTPException(422, message)


def indexed(rows, field="id"):
    if not isinstance(rows, list) or len(rows)>2048:
        invalid("Unexpected package list or too many candidates.")
    result={}
    for row in rows:
        key=row.get(field) if isinstance(row,dict) else None
        if not isinstance(key,str) or not key or len(key)>160 or key in result:
            invalid("Missing or duplicate package identifier.")
        result[key]=row
    return result


def import_into(studio, lesson, revision, generation, package):
    with studio.lock:
        state=studio.editable(lesson,revision)
        studio.require_grant(state)
        if any(state["grant"].get(k) for k in ("self_audio","hosted_public_audio","hosted_public_text")):
            raise HTTPException(403,"Start a local-only contribution for a batch import.")
        asset=state["assets"].get("expression",{})
        if asset.get("source")!="import":
            invalid("First import the exact original single-speaker recording.")
        if package.get("format")!="maatu-draft-lesson/1" or package.get("status")!="draft":
            invalid("Choose a maatu-draft-lesson/1 draft package.")
        approval=package.get("approval",{})
        if approval.get("approved") or approval.get("published"):
            invalid("Import a draft export; recorded permission and review happen in Studio.")
        digest=asset["source_sha256"]
        if package["source"]["sha256"]!=digest or abs(package["source"]["duration_ms"]-asset["duration"])>100:
            invalid("The package does not match this original recording.")
        stamp=hashlib.sha256(json.dumps(package,sort_keys=True).encode()).hexdigest()
        if state.get("batch_import",{}).get("package_sha256")==stamp:
            return studio.draft_view(state)
        if state.get("work") or state.get("approval") or generation!=state.get("generation",0):
            raise HTTPException(409,"This draft already has edits. Use a fresh contribution.")
        utterances=indexed(package["transcript"]["utterances"],"span_id")
        expressions=indexed(package["expressions"])
        vocab=indexed(package["vocabulary"])
        refs=indexed(package["audio_references"])
        teaching=teaching_import.teaching_items(package,expressions,utterances,refs,lambda a,b:studio.bounds(state,a,b))
        selected=[utterances[k] for k in teaching] if teaching else utterances.values()
        ordered=sorted(selected,key=lambda u:u["start_ms"])
        if not 1<=len(ordered)<=32:
            invalid("Studio supports 1–32 utterances per package.")
        spans=[[u["start_ms"],u["end_ms"]] for u in ordered]
        for a,b in spans:
            studio.bounds(state,a,b)
        if any(prev[1]>nxt[0] for prev,nxt in zip(spans,spans[1:])):
            invalid("Package utterance intervals overlap.")
        state["proposals"]=spans
        state["batch_import"]={"package_sha256":stamp,"source_sha256":digest,"format":package["format"],
                               "expression_ids":{},"utterances":{},"flags":{},"skipped_candidates":0}
        work=curation.initial(state)
        parents={}
        for item,u in zip(work["candidates"],ordered):
            parents[u["span_id"]]=item
            state["batch_import"]["utterances"][item["key"]]=u["span_id"]
            state["batch_import"]["flags"][item["key"]]={}
            item.update(transcript=u["text"],roman=u.get("roman",{}).get("simple",""),
                        origin="Batch draft candidate",learning_units=[])
        cuts={}
        for xid,x in expressions.items():
            ev=x["evidence"]
            if teaching and ev.get("span_id") not in parents:
                state["batch_import"]["skipped_candidates"]+=1
                continue
            parent=parents[ev["span_id"]]
            if x.get("verified") or x.get("review_status","pending")!="pending" or x.get("status","candidate")!="candidate":
                invalid("This importer accepts candidate expressions awaiting review.")
            flags=x.get("flags",[])
            if not isinstance(flags,list) or len(flags)>64 or any(not isinstance(f,str) or len(f)>160 for f in flags):
                invalid("Invalid batch review flags.")
            if flags:
                state["batch_import"]["flags"][parent["key"]][xid]=flags
            text=x["text"]
            a,b=ev["char_range"]
            if (ev["utterance_text"]!=parent["transcript"] or type(a)!=int or type(b)!=int
                    or not 0<=a<b<=len(parent["transcript"]) or parent["transcript"][a:b]!=text
                    or [ev["utterance_start_ms"],ev["utterance_end_ms"]]!=parent["span"]):
                invalid("Expression evidence does not match its source utterance.")
            state["batch_import"]["expression_ids"][xid]=parent["key"]
            if alignment.tokens(parent["transcript"])==alignment.tokens(text):
                parent["cue"]=x.get("gloss_en") or ""
            candidates=[(text,x.get("gloss_en"),x.get("roman",{}))]
            for vid in x["vocabulary_ids"]:
                v=vocab[vid]
                if xid in v["expression_ids"]:
                    candidates.append((v["form"],v.get("gloss_en"),v.get("roman",{})))
            for form,gloss,roman in candidates:
                units=learning_units.checked([{"kind":"word" if len(form.split())==1 else "phrase",
                      "source":form,"target":form,"meaning":gloss or "","roman":roman.get("simple","")}],parent["transcript"],allow_missing=True)
                if not units:
                    state["batch_import"]["skipped_candidates"]+=1
                    continue
                unit=units[0]
                if not any(u["id"]==unit["id"] for u in parent["learning_units"]):
                    parent["learning_units"].append(unit)
                if len(parent["learning_units"])>32:
                    invalid("Too many learning items in one utterance.")
                ref=refs.get(x["audio"].get("isolated_chunk"))
                if ref and form==text and ref["kind"]=="isolated_chunk" and xid in ref["expression_ids"]:
                    src=ref["source"]
                    confidence=re.fullmatch(r"word timestamps .*min word p=(0\.\d+|1\.00)",ref["reliability"])
                    if src["sha256"]!=digest or src["file_id"]!=package["source"]["file_id"]:
                        invalid("Audio reference belongs to another recording.")
                    start,end=src["start_ms"],src["end_ms"]
                    if type(start)!=int or type(end)!=int or not 0<=start<end<=asset["duration"]:
                        invalid("Invalid batch clip interval.")
                    # Lab clips can have edge padding. Only suggest a cut contained in the approved parent.
                    cut=alignment.evidence(parent,unit,max(start,parent["span"][0]),min(end,parent["span"][1]),digest,"Batch Whisper word timestamps")
                    if cut and confidence and float(confidence[1])>=0.5:
                        cuts.setdefault(parent["key"],{})[unit["id"]]=cut
        if teaching:
            bound={}
            for pid,record in teaching.items():
                item=parents[pid]
                record["headword_key"]=parents[record["headword"]]["key"]
                bound[item["key"]]=record
                item["cue"]=record["gloss"][:220]
                if record.get("isolated"):
                    for unit in item["learning_units"]:
                        if unit["target"]==item["transcript"]:
                            cut=alignment.evidence(item,unit,*record["isolated"],digest,"Batch teaching headword · verify by ear")
                            if cut:cuts.setdefault(item["key"],{})[unit["id"]]=cut
                if record.get("reliable") is False:
                    cuts.pop(item["key"],None)
            state["batch_import"]["teaching"]=bound
        state.update(work=curation.checkpoint(state,work),unit_cuts=cuts,skip_context=True,generation=generation+1)
        studio.write(studio.directory(lesson)/"draft.json",state)
        return studio.draft_view(state)
