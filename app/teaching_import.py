"""Bind bilingual teaching candidates to the exact imported source. No package paths are resolved."""
from fastapi import HTTPException


def invalid(reason):
    raise HTTPException(422, reason)


def teaching_items(package, expressions, utterances, refs, validate):
    entries=package.get("teaching_entries") or []
    if not entries:
        return {}
    if not isinstance(entries,list) or len(entries)>32:
        invalid("Choose a package with at most 32 teaching entries.")
    source=package["source"]
    items={}
    def bind(ref_id,kind,owner,part):
        ref=refs.get(ref_id)
        if not ref or ref["kind"]!=kind or owner not in ref["expression_ids"]:
            invalid("A teaching audio reference does not belong to its expression.")
        s=ref["source"]
        if s["file_id"]!=source["file_id"] or s["sha256"]!=source["sha256"]:
            invalid("A teaching reference points to another source.")
        a,b=s["start_ms"],s["end_ms"]
        validate(a,b)
        # Ignore package padding outside the attested utterance.
        a,b=max(a,part["start_ms"]),min(b,part["end_ms"])
        if b-a<80:
            invalid("A teaching interval is outside its source utterance.")
        return [a,b]
    def prepare(entry,owner,pid,meaning,parts,role,ref_id):
        if pid in items or owner not in expressions:
            invalid("A teaching expression has duplicate or missing evidence.")
        x=expressions[owner];u=utterances[pid]
        link=x.get("teaching",{})
        entry_ids={entry["id"],entry["id"].removeprefix(source["file_id"]+":")}
        if link and (link.get("role")!=role or link.get("entry_id") not in entry_ids or
                     role=="example" and link.get("example_of")!=entry["headword_expression_id"]):
            invalid("Conflicting headword and example relationship. Review the package.")
        if x["evidence"]["span_id"]!=pid or x["text"]!=u["text"]:
            invalid("A teaching expression does not match its source.")
        span=bind(ref_id,"isolated_utterance",owner,u)
        if span!=[u["start_ms"],u["end_ms"]]:
            invalid("The teaching utterance is only partially referenced.")
        notes=[]
        if not isinstance(parts,list) or len(parts)>12:
            invalid("Unexpected explanation count.")
        for p in parts:
            part=utterances[p["part_id"]]
            if part.get("language")!="en":
                invalid("A spoken English explanation references a different language.")
            kind=("intro_en" if p.get("_intro") else "spoken_meaning") if role=="headword" else "example_explanation"
            interval=bind(p["audio"],kind,owner,part)
            text=p["text_en"]
            if not isinstance(text,str) or not text.strip() or text.casefold() not in part["text"].casefold():
                invalid("Spoken explanation text has no matching utterance.")
            a,b=p.get("start_ms",part["start_ms"]),p.get("end_ms",part["end_ms"])
            if type(a)!=int or type(b)!=int or not part["start_ms"]<=a<b<=part["end_ms"]:
                invalid("Spoken explanation boundaries are invalid.")
            cut=[max(interval[0],a),min(interval[1],b)]
            if cut[1]-cut[0]<80:invalid("Spoken explanation boundaries do not overlap.")
            notes.append({"part_id":p["part_id"],"audio_id":p["audio"],"span":cut,"text":text[:1200],
                          "uncertain":bool(p.get("language_uncertain"))})
        notes.sort(key=lambda n:n["span"][0])
        if any(a["span"][1]>b["span"][0] for a,b in zip(notes,notes[1:])):
            invalid("Explanation excerpts overlap. Review the source package.")
        items[pid]={"entry":entry["id"],"role":role,"expression":owner,"span":span,"transcript":x["text"],
                    "gloss":meaning,"notes":notes,"flags":list(dict.fromkeys(entry.get("flags",[])+x.get("flags",[])+u.get("flags",[]))),
                    "review_status":"candidate","part_id":pid,
                    "withheld_context":any(entry.get(k) for k in ("dialect_notes","dialect_variant_forms","speaker_commentary","regional_forms","familiar_equivalents","concept_first")),
                    "reliable":entry["headword"].get("reliable") is True if role=="headword" else None,
                    "headword":entry["headword"]["part_id"],"source_sha256":source["sha256"],
                    "audio_id":ref_id}
    for e in entries:
        if e.get("approved") is not False or e.get("status")!="candidate":
            invalid("Teaching material must be imported as review candidates.")
        h=e["headword"];m=e["meaning"];owner=e["headword_expression_id"]
        part=utterances[h["part_id"]]
        if h["text"]!=part["text"] or [h["start_ms"],h["end_ms"]]!=[part["start_ms"],part["end_ms"]]:
            invalid("Headword text or boundaries conflict with its source.")
        if m["source"] not in {"speaker_spoken","ai_inferred","none"}:
            invalid("Unknown meaning provenance.")
        meanings=e.get("spoken_meaning",[])
        if not meanings and m["source"]=="speaker_spoken":
            meanings=[{**p,"_intro":True} for p in e.get("intro",[]) if p.get("part_id") in m.get("part_ids",[])]
        prepare(e,owner,h["part_id"],m.get("gloss_en") or "",meanings,"headword",h["audio"]["utterance"])
        head=items[h["part_id"]];head["meaning_source"]=m["source"];head["reliability_notes"]=h.get("reliability_notes",[])
        head["isolated"]=bind(h["audio"]["isolated_chunk"],"isolated_chunk",owner,utterances[h["part_id"]]) if h.get("reliable") and h["audio"].get("isolated_chunk") else None
        for example in e.get("examples",[]):
            owner=example["expression_id"];pid=example.get("part_id") or expressions[owner]["evidence"]["span_id"]
            parts=example.get("explanation",[])
            prepare(e,owner,pid," ".join(p["text_en"] for p in parts) or expressions[owner].get("gloss_en",""),
                    parts,"example",example["audio"])
            items[pid]["meaning_source"]="speaker_spoken" if parts else expressions[owner].get("meaning_provenance","none")
    return items


def component(state,item,reviewed=False):
    if not item or (reviewed and not item.get("teaching_reviewed")):
        return None
    record=state.get("batch_import",{}).get("teaching",{}).get(item["key"])
    if record and record["span"]==item["span"] and record["transcript"]==item["transcript"] and record["source_sha256"]==state["assets"]["expression"]["source_sha256"]:
        return record
    return None
