"""Editor checkpoints use source milliseconds; learning order is independent of time."""
import re
from app import learning_units
from fastapi import HTTPException

STATES = {"unreviewed", "kept", "excluded", "edited", "superseded"}
LANGUAGES = {"English", "Hindi", "Kannada"}
KEY = re.compile(r"[a-zA-Z0-9_-]{1,40}")


def invalid(reason):
    raise HTTPException(422, reason)


def string(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        invalid("Shorten the text in this field.")
    return value.strip()


def initial(state):
    return {"title": state["title"], "collection": state.get("collection", ""), "context": "",
            "dialect": "", "language": state.get("language", "English"), "selected": "p0",
            "order": [], "candidates": [
                {"key": f"p{i}", "span": span, "status": "unreviewed", "name": "", "cue": "",
                 "vocabulary": "", "equivalent": "", "split": None}
                for i, span in enumerate(state.get("proposals", []))]}


def forms_for(transcript,forms):
    alphabet=r"[A-Za-z -]+"
    if re.search(r"[ಅ-೯]",transcript):
        alphabet=r"[ಀ-೿ ]+"
    elif re.search(r"[ऀ-ॿ]",transcript):
        alphabet=r"[ऀ-ॿ ]+"
    if not isinstance(forms,list) or len(forms)>8 or any(not isinstance(v,str) or not v.strip() or
            len(v)>80 or not re.fullmatch(alphabet,v) for v in forms):
        invalid("Use up to eight short forms in the reviewed expression’s language.")
    return list(dict.fromkeys(v.strip() for v in forms))


def checkpoint(state, data):
    if not isinstance(data, dict):
        invalid("Save an editor checkpoint first.")
    clean = {k: string(data.get(k, ""), n) for k,n in
             (("title",100),("collection",100),("context",300),("dialect",80))}
    clean["language"] = data.get("language")
    if clean["language"] not in ("English","Hindi","Kannada"):
        invalid("Choose an explanation language.")
    items = data.get("candidates")
    duration = state["assets"].get("expression", {}).get("duration", 0)
    if not isinstance(items, list) or len(items)>160:
        invalid("Too many edits. Reset this draft's cuts or begin a shorter contribution.")
    by_key, live = {}, []
    for item in items:
        if not isinstance(item,dict):
            invalid("Invalid candidate.")
        key, status, span = item.get("key"), item.get("status"), item.get("span")
        if not isinstance(key,str) or not KEY.fullmatch(key) or key in by_key or not isinstance(status,str) or status not in STATES:
            invalid("Invalid candidate identity or state.")
        if not isinstance(span,list) or len(span)!=2 or any(type(n) is not int for n in span):
            invalid("Use whole milliseconds for each boundary.")
        a,b = span
        if not 0 <= a < b <= duration or b-a < 80:
            invalid("Keep each interval within its original, at least 80 ms long.")
        split = item.get("split")
        if split is not None and (type(split) is not int or not a+80 <= split <= b-80):
            invalid("The rehearsal split must fall inside its expression.")
        chain=item.get("chain",[])
        if not isinstance(chain,list) or len(chain)>32 or any(not isinstance(pair,list) or len(pair)!=2 or
                any(type(n) is not int for n in pair) or not a<=pair[0]<pair[1]<=b for pair in chain):
            invalid("Chain pairs must stay within their approved expression.")
        parents=item.get("parents",[])
        if not isinstance(parents,list) or len(parents)>32 or any(not isinstance(p,str) or p not in by_key or by_key[p]["status"]!="superseded" for p in parents):
            invalid("Invalid source-region history.")
        by_key[key] = dict(parents=parents,chain=chain,key=key,status=status,span=span,split=split,**{
            k:string(item.get(k,""),n) for k,n in (("name",100),("cue",220),("vocabulary",200),("equivalent",120),("transcript",1200),("specific_context",300),("situation",100),("pattern",100),("concept",100),("dialect_note",80),("context_prompt",180),("activity",180),("origin",120))})
        by_key[key]["reviewed_forms"]=forms_for(by_key[key]["transcript"],item.get("reviewed_forms",[]))
        by_key[key]["teaching_reviewed"]=item.get("teaching_reviewed") is True
        by_key[key]["roman"]=learning_units.clean_roman(item.get("roman"),by_key[key]["transcript"])
        raw_units=item.get("learning_units") or []
        if not isinstance(raw_units,list):
            invalid("Invalid learning items.")
        unit_forms={u["id"]:u["reviewed_forms"] for u in raw_units if isinstance(u,dict) and
                    isinstance(u.get("id"),str) and "reviewed_forms" in u}
        units=learning_units.checked([{k:v for k,v in u.items() if k!="reviewed_forms"} for u in raw_units if isinstance(u,dict)],
                                     by_key[key]["transcript"],allow_missing=bool(state.get("batch_import")))
        for u in units:
            if u["id"] in unit_forms:u["reviewed_forms"]=forms_for(u["target"],unit_forms[u["id"]])
        by_key[key]["learning_units"]=units
        if status!="superseded":
            live.append(span)
    if any(f"p{i}" not in by_key for i in range(len(state.get("proposals",[])))):
        invalid("Explicitly resolve every original proposal.")
    live.sort()
    if len(live)>32 or any(a[1]>b[0] for a,b in zip(live,live[1:])):
        invalid("Use up to 32 non-overlapping active regions.")
    order=data.get("order")
    if not isinstance(order,list) or any(not isinstance(k,str) for k in order) or len(set(order))!=len(order) or set(order)!={k for k,v in by_key.items() if v["status"]=="kept"}:
        invalid("Learning order must contain every kept expression once.")
    selected = data.get("selected")
    if selected is not None and (not isinstance(selected,str) or selected not in by_key) and items:
        invalid("Choose an existing region.")
    return dict(clean, custom_order=data.get("custom_order") is True, candidates=list(by_key.values()), order=order, selected=selected)


def expressions(work):
    by_key = {i["key"]:i for i in work["candidates"]}
    if any(i["status"] in ("unreviewed","edited") for i in by_key.values()):
        invalid("Keep or exclude each remaining proposal.")
    if not work["order"] or not work["title"]:
        invalid("Keep at least one expression and give the contribution a title.")
    result = [by_key[k] for k in work["order"]]
    if any(not i["cue"] for i in result):
        invalid("Enter a reviewed meaning cue for each kept expression.")
    return result
