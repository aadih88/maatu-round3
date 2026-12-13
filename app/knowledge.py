"""Rebuildable audience-specific graph. No graph result is an audio capability."""
import hashlib
import importlib
import importlib.machinery
import importlib.util
import json
import logging
import os
import sys
import time
from threading import RLock

from app import review,lexicon

EDGES={
    "concept":("Concept","EXPRESSES_CONCEPT"),"vocabulary":("Vocabulary","CONTAINS_VOCABULARY"),
    "situation":("Situation","USED_IN_SITUATION"),"pattern":("SentencePattern","EXEMPLIFIES_PATTERN"),
    "equivalent":("Gloss","VALID_EQUIVALENT_IN_CONTEXT"),"dialect":("Dialect","HAS_DIALECT"),
    "speaker":("Speaker","SPOKEN_BY"),"audio":("AudioReference","ATTESTED_BY")}
QUERIES={
    "situation":"MATCH (e:Expression)-[:USED_IN_SITUATION]->(s:Situation {id:$value}) RETURN e.id AS id ORDER BY id",
    "example":"MATCH (:Expression {id:$value})-[:HAS_REVIEWED_EXAMPLE]->(e:Expression) RETURN e.id AS id ORDER BY id",
    "source":"MATCH (e:Expression {id:$value})-[:OCCURS_IN]->(p:Expression) RETURN p.id AS id",
    "pattern":"MATCH (e:Expression {id:$value})-[:EXEMPLIFIES_PATTERN]->(p:SentencePattern)<-[:EXEMPLIFIES_PATTERN]-(other:Expression) WHERE other.id<>e.id RETURN other.id AS id ORDER BY id",
    "equivalent":"MATCH (:Expression {id:$value})-[:VALID_EQUIVALENT_IN_CONTEXT]->(g:Gloss) RETURN g.id AS id",
    "difficulty":"MATCH (:Learner {id:$value})-[:HAS_STATE]->(s:KnowledgeState)-[:ABOUT]->(e:Expression) WHERE s.comprehension='understood' AND s.independent='needed_help' RETURN e.id AS id ORDER BY id",
    "audio":"MATCH (:Expression {id:$value})-[:ATTESTED_BY]->(a:AudioReference) RETURN a.id AS id",
}


def observation_label(previous):
    assessment=previous.get("spoken_assessment")
    if previous.get("assessment_current") and assessment in ("partial","different","bridge"):
        return {"partial":"Speech check: part of the expression was heard",
                "different":"Speech check: another reviewed expression was heard",
                "bridge":"Speech check: familiar-language wording was heard"}[assessment]
    return {"recognized":"Learner understood the meaning and needed retrieval help",
            "retrieval":"Learner reported difficulty saying the expression",
            "meaning":"Learner reported difficulty with the meaning",
            "supported":"Learner remembered with support",
            "help":"Learner requested help"}.get(previous.get("rating"),"Learner requested supported practice")


def runtime():
    if os.environ.get("MAATU_DISABLE_GRAPH")=="1":
        raise ImportError("Graph disabled for this runtime")
    try:
        import relate
    except ImportError:
        directory=os.environ.get("MAATU_RELATE_SITE")
        if not directory:
            raise
        spec=importlib.machinery.PathFinder.find_spec("relate",[directory])
        if not spec:
            raise ImportError("relate-db missing")
        module=importlib.util.module_from_spec(spec)
        sys.modules["relate"]=module
        previous=sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode=True
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop("relate",None)
            raise
        finally:
            sys.dont_write_bytecode=previous
        relate=module
    return relate


class Knowledge:
    def __init__(self):
        self.lock=RLock()
        self.conn=None
        self.signature=None
        self.failure=None
        self.counts={}
        self.query_ms=0
        self.last_assistance=None

    def clear(self):
        with self.lock:
            if self.conn:
                self.conn.close()
            self.conn=None
            self.signature=None
            self.counts={}
            self.last_assistance=None

    def sync(self, rows, history, public):
        people={h["lesson"]:h for h in history}
        items=[]
        for r in rows:
            if not r.get("parent") and not r.get("audio",{}).get("full",{}).get("available"):
                continue
            record={k:r.get(k,"") for k in EDGES}
            record.update(examples=r.get("teaching_examples",[]),assessment=people.get(r["id"],{}).get("spoken_assessment",""),id=r["id"],unit_kind=r.get("unit_kind",""),parent=r.get("parent",""),recording=r.get("source_id",""),audio=r["id"] if r.get("audio",{}).get("full",{}).get("available") else "",speaker="" if r.get("unit_kind")=="bridge" else r.get("source_id",r["id"]),speaker_label=r["speaker_info"]["name"],
                          interval=r.get("interval") or [],version=r.get("version",""),origin=r.get("origin") or "curator",
                          rating=people.get(r["id"],{}).get("rating") or "",
                          comprehension=people.get(r["id"],{}).get("skills",{}).get("comprehension",""),
                          independent=people.get(r["id"],{}).get("skills",{}).get("independent_retrieval",""))
            items.append(record)
        sig=hashlib.sha256(json.dumps([items,public],sort_keys=True).encode()).digest()
        with self.lock:
            if self.conn and sig==self.signature:
                return True
            try:
                if self.conn is None:
                    self.conn=runtime().connect(":memory:")
                    for label in {"Learner","KnowledgeState","Expression","Recording","Sense","Lexeme","PublicSentence",*(v[0] for v in EDGES.values())}:
                        self.conn.execute(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")
                c=self.conn
                c.autocommit=False
                c.execute("MATCH (n) DETACH DELETE n")
                c.execute("UNWIND $rows AS r CREATE (:Expression {id:r.id,unit_kind:r.unit_kind,origin:r.origin,version:r.version,interval:r.interval,evidence:r.audio})",{"rows":items})
                for field,(label,edge) in EDGES.items():
                    links=[{"id":r["id"],"target":r[field]} for r in items if r[field]]
                    if links:
                        c.execute(f"UNWIND $rows AS r MATCH (e:Expression {{id:r.id}}) MERGE (t:{label} {{id:r.target}}) MERGE (e)-[:{edge}]->(t)",{"rows":links})
                recordings=[r for r in items if r["recording"] and r["audio"]]
                if recordings:
                    c.execute("UNWIND $rows AS r MATCH (a:AudioReference {id:r.audio}) MERGE (s:Recording {id:r.recording}) MERGE (a)-[:EXCERPT_OF]->(s)",{"rows":recordings})
                parts=[r for r in items if r["parent"] and r["unit_kind"]!="bridge"]
                if parts:
                    c.execute("UNWIND $rows AS r MATCH (e:Expression {id:r.id}),(p:Expression {id:r.parent}) MERGE (e)-[:OCCURS_IN]->(p)",{"rows":parts})
                bridges=[r for r in items if r["unit_kind"]=="bridge" and r["parent"]]
                if bridges:
                    c.execute("UNWIND $rows AS r MATCH (e:Expression {id:r.id}),(p:Expression {id:r.parent}) MERGE (e)-[:REVIEWED_ALTERNATIVE_IN_CONTEXT]->(p)",{"rows":bridges})
                teaching=[{"id":r["id"],"example":example} for r in items for example in r["examples"]]
                if teaching:
                    c.execute("UNWIND $rows AS r MATCH (h:Expression {id:r.id}),(e:Expression {id:r.example}) MERGE (h)-[:HAS_REVIEWED_EXAMPLE]->(e)",{"rows":teaching})
                ratings=[r for r in items if r["assessment"] or r["rating"] or r["comprehension"] or r["independent"]]
                if ratings:
                    c.execute("UNWIND $rows AS r MATCH (e:Expression {id:r.id}) MERGE (l:Learner {id:'local'}) MERGE (s:KnowledgeState {id:r.id}) SET s.assessment=r.assessment,s.rating=r.rating,s.comprehension=r.comprehension,s.independent=r.independent MERGE (l)-[:HAS_STATE]->(s) MERGE (s)-[:ABOUT]->(e)",{"rows":ratings})
                pairs=[dict(r,translation_id=r["id"].split(":")[2]) for r in public if r["id"].startswith("tatoeba:")]
                lexical=[r for r in public if not r["id"].startswith("tatoeba:")]
                if pairs:
                    c.execute("UNWIND $rows AS r MERGE (a:PublicSentence {id:r.id}) SET a.text=r.text,a.url=r.url,a.attribution=r.attribution,a.license=r.license MERGE (b:PublicSentence {id:r.translation_id}) SET b.text=r.gloss MERGE (a)-[:HAS_TRANSLATION]->(b)",{"rows":pairs})
                if lexical:
                    c.execute("UNWIND $rows AS r MERGE (l:Lexeme {id:r.lookup}) MERGE (s:Sense {id:r.id}) SET s.url=r.url,s.license=r.license,s.attribution=r.attribution MERGE (g:Gloss {id:r.gloss}) MERGE (l)-[:HAS_SENSE]->(s) MERGE (s)-[:HAS_GLOSS]->(g)",{"rows":lexical})
                c.commit()
                c.autocommit=True
                self.counts={"nodes":c.execute("MATCH (n) RETURN count(n) AS n").single()["n"],
                             "relationships":c.execute("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"],"public_senses":len(lexical),"public_pairs":len(pairs)}
                self.signature=sig
                self.failure=None
                return True
            except Exception as err:
                self.failure=type(err).__name__
                if self.conn:
                    try: self.conn.rollback()
                    except Exception: pass
                self.clear()
                return False

    def query(self,name,value):
        with self.lock:
            start=time.perf_counter()
            try:
                return [r["id"] for r in self.conn.execute(QUERIES[name],{"value":value})]
            finally:
                self.query_ms=round((time.perf_counter()-start)*1000,3)

    def select(self,root,visible,requested="",situation="",language="",record_trace=False):
        with self.lock:
            history=review.progress(root,visible)
            h={i["lesson"]:i for i in history}
            audio={r["id"]:r for r in visible if r.get("parent") or r.get("audio",{}).get("full",{}).get("available")}
            ready=self.sync(list(audio.values()),history,lexicon.rows(root))
            def order(key):
                row=audio[key]
                tier={"word":0,"phrase":0,"bridge":0,"context":2}.get(row.get("unit_kind"),1)
                return (row.get("language")!=language,h.get(key,{}).get("spoken_assessment") in ("match","alternative"),tier,not row.get("audio",{}).get("full",{}).get("available"),len(row.get("roman") or "") if tier==0 else 0,key)
            available=sorted(audio,key=order)
            due=sorted((i["due"],i["lesson"]) for i in history if i["lesson"] in audio and i["due"] and i["due"]<=review.clock().isoformat())
            difficult=[k for k in available if h.get(k,{}).get("assessment_current") and h[k].get("spoken_assessment") in ("partial","different","bridge") or h.get(k,{}).get("rating") in ("recognized","retrieval","meaning","help","again","supported") or h.get(k,{}).get("skills",{}).get("comprehension")=="unclear"]
            try:
                contextual=self.query("situation",situation) if ready and situation else [k for k in available if situation and audio[k].get("situation")==situation]
                retrieval=self.query("difficulty","local") if ready else []
                difficult=sorted(set(difficult+retrieval).intersection(audio),key=lambda k:(k not in contextual,audio[k].get("language")!=language,k))
                candidates=([requested] if requested in audio else [])+[v for _,v in due]+difficult+contextual
                candidates+=[k for k in available if not h.get(k,{}).get("rating")]
                candidates+=available
                chosen=next((k for k in candidates if k in audio),None)
                scaffold=None
                if ready and chosen and chosen in difficult:
                    equivalents=self.query("equivalent",chosen)
                    examples=[k for k in self.query("pattern",chosen) if k in audio]
                    examples.sort(key=lambda k:(h.get(k,{}).get("rating")!="remembered",k))
                    recorded_examples=[i for i in self.query("example",chosen) if i in audio]
                    if recorded_examples: traversal="example"; scaffold={"lesson":recorded_examples[0],"reason":"Your curator linked this recorded example to the headword."}
                    elif equivalents: traversal="equivalent"; scaffold={"text":equivalents[0],"reason":"Your curator approved this familiar equivalent for this expression."}
                    elif examples: traversal="pattern"; scaffold={"lesson":examples[0],"reason":"These expressions share a reviewed sentence pattern."}
                    elif source:=self.query("source",chosen):
                        if source[0] in audio: traversal="source"; scaffold={"lesson":source[0],"reason":"Hear the reviewed source context for this learning item."}
                    elif self.query("audio",chosen): traversal="audio"; scaffold={"lesson":chosen,"reason":"You reported difficulty. Rehear this expression in the approved speaker recording."}
            except Exception:
                self.clear()
                # Retry with deterministic inputs only, never stale graph rows.
                chosen=next(iter(([requested] if requested in audio else [])+[v for _,v in due]+difficult+[k for k in available if not h.get(k,{}).get("rating")]+available),None)
                scaffold=None
                ready=False
                contextual=[]
            reason=("You selected this expression." if chosen and chosen==requested else "Review due." if chosen and any(k==chosen for _,k in due)
                    else "Practise the words from your confirmed spoken response." if chosen in difficult and h.get(chosen,{}).get("assessment_current") and h.get(chosen,{}).get("spoken_assessment") in ("partial","different","bridge") else "You previously reported difficulty." if chosen in difficult else "Useful for your selected situation." if chosen in contextual else "Revisit approved audio." if h.get(chosen,{}).get("rating") else "Discover an approved expression.")
            mode="recall" if any(k==chosen for _,k in due) else "supported" if chosen in difficult else "learn"
            previous=h.get(chosen,{})
            if mode!="recall" and previous.get("skills",{}).get("comprehension")=="unclear":
                mode="understand"
            elif mode=="learn" and previous.get("counts",{}).get("listen"):
                mode="recall" if previous.get("skills",{}).get("comprehension")=="understood" else "understand"
            if chosen and audio[chosen].get("unit_kind")=="context" and mode=="recall":
                mode="understand"
            if scaffold and record_trace:
                self.last_assistance={"trigger":observation_label(previous),
                                      "audio_lesson":scaffold.get("lesson") or chosen,"version":audio[chosen].get("version"),
                                      "expression":chosen,"traversal":traversal,"query":QUERIES[traversal],
                                      "result":scaffold.get("lesson") or scaffold.get("text"),"reason":scaffold["reason"],
                                      "activity":mode,"activity_reason":reason,"signature":self.signature}
            return {"lesson":chosen,"mode":mode,"reason":reason,"scaffold":scaffold,"graph":ready,
                    "counts":self.counts,"query_ms":self.query_ms,"situations":sorted({r["situation"] for r in audio.values() if r.get("situation")})}

    def inspect(self,root,visible):
        if not self.sync(visible,review.progress(root,visible),lexicon.rows(root)):
            return {"available":False}
        # All query identifiers are fixed by this module; no arbitrary Cypher endpoint.
        labels={"Expression","Recording","Learner","KnowledgeState","Sense","Lexeme","PublicSentence",*(v[0] for v in EDGES.values())}
        relationships={"HAS_REVIEWED_EXAMPLE","EXCERPT_OF","OCCURS_IN","REVIEWED_ALTERNATIVE_IN_CONTEXT","HAS_STATE","ABOUT","HAS_TRANSLATION","HAS_GLOSS","HAS_SENSE",*(v[1] for v in EDGES.values())}
        def counts(names,pattern):
            found={}
            for name in sorted(names):
                count=self.conn.execute("MATCH "+pattern.format(name)+" RETURN count(*) AS n").single()["n"]
                if count: found[name]=count
            return found
        nodes=counts(labels,"(n:{})")
        edges=counts(relationships,"()-[r:{}]->()")
        trace=self.last_assistance
        accessible={r["id"]:r for r in visible}
        if trace and (trace["expression"] not in accessible or trace["audio_lesson"] not in accessible or
                      trace["version"]!=accessible[trace["expression"]].get("version")):
            trace=None
        selected=trace["expression"] if trace else next((r["id"] for r in visible if r.get("parent")),None)
        links=[]
        if selected:
            examples=[
                ("Expression","HAS_REVIEWED_EXAMPLE","Expression"),
                ("Expression","CONTAINS_VOCABULARY","Vocabulary"),
                ("Expression","OCCURS_IN","Expression"),
                ("Expression","REVIEWED_ALTERNATIVE_IN_CONTEXT","Expression"),
                ("Expression","ATTESTED_BY","AudioReference"),
                ("AudioReference","EXCERPT_OF","Recording"),
                ("KnowledgeState","ABOUT","Expression"),
                ("Learner","HAS_STATE","KnowledgeState")]
            for left,rel,right in examples:
                match="b.id" if left=="Learner" else "a.id"
                query=f"MATCH (a:{left})-[:{rel}]->(b:{right}) WHERE {match}=$id RETURN a.id AS src,b.id AS dst LIMIT 3"
                for row in self.conn.execute(query,{"id":selected}):
                    links.append({"from":row["src"],"relationship":rel,"to":row["dst"]})
        if trace:
            ref=accessible[trace["audio_lesson"]]
            kind="long_audio" if ref["audio"]["full"]["available"] else "audio/in_context" if ref.get("parent") else ""
            trace={**trace,"title":accessible[selected]["title"],"audio_title":ref["title"],"audio_kind":kind}
        return {"available":True,"nodes":nodes,"relationships":edges,"links":links,
                "assistance":{k:v for k,v in trace.items() if k!="signature"} if trace else None}


class GraphService:
    """Relate is thread-affine. Serialize open, traversal, rebuild and close on its owner."""
    def __init__(self):
        from concurrent.futures import ThreadPoolExecutor
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix="maatu-graph")
        self.knowledge=Knowledge()

    def inspect(self,*args):
        return self.worker.submit(self.knowledge.inspect,*args).result()

    def select(self,*args):
        return self.worker.submit(self.knowledge.select,*args).result()

    def clear(self):
        self.worker.submit(self.knowledge.clear).result()

    def close(self):
        try:
            self.clear()
        finally:
            self.worker.shutdown()
