"""Text units inherit one reviewed source expression, never invented word timings."""
import hashlib
import re
import unicodedata

FIELDS={"source":140,"target":140,"roman":180,"meaning":180,"context":180}
KINDS=("word","phrase","bridge")


def romanize(text):
    consonants=dict(zip("ಕಖಗಘಙಚಛಜಝಞಟಠಡಢಣತಥದಧನಪಫಬಭಮಯರಲವಶಷಸಹಳ",
                        "k kh g gh ṅ c ch j jh ñ ṭ ṭh ḍ ḍh ṇ t th d dh n p ph b bh m y r l v ś ṣ s h ḷ".split()))
    vowels=dict(zip("ಅಆಇಈಉಊಋಎಏಐಒಓಔ","a ā i ī u ū ṛ e ē ai o ō au".split()))
    signs=dict(zip("ಾಿೀುೂೃೆೇೈೊೋೌ","ā i ī u ū ṛ e ē ai o ō au".split()))
    signs.update({"್":"","ಂ":"ṃ","ಃ":"ḥ"})
    chars=unicodedata.normalize("NFC",text or "")
    result=[]
    for i,ch in enumerate(chars):
        if ch in consonants:
            result.append(consonants[ch]+("" if chars[i+1:i+2] in signs and chars[i+1:i+2] not in ("ಂ","ಃ") else "a"))
        else:
            result.append(signs.get(ch,vowels.get(ch,ch)))
    return "".join(result)


def clean_roman(value,text):
    if isinstance(value,str) and 0<len(value.strip())<=1200 and not re.search(r"[\u0c80-\u0cff]",value):
        return value.strip()
    return romanize(text)


def schema():
    return {"type":"array","maxItems":5,"items":{"type":"object","additionalProperties":False,
            "required":["kind","source","target","roman","meaning"],
            "properties":{"kind":{"type":"string","enum":list(KINDS)},
                          **{k:{"type":"string","maxLength":n} for k,n in FIELDS.items()}}}}


def grounded(source,transcript):
    def word(ch):
        return bool(ch) and unicodedata.category(ch)[0] in "LMN"
    return any(not word(transcript[max(0,m.start()-1):m.start()]) and not word(transcript[m.end():m.end()+1])
               for m in re.finditer(re.escape(source),transcript))


def checked(rows,transcript,allow_missing=False):
    if not isinstance(rows,list):
        return []
    transcript=unicodedata.normalize("NFC",transcript)
    result={}
    for row in rows[:32]:
        if not isinstance(row,dict) or row.get("kind") not in KINDS or set(row)-({"kind","id","included","use_clip"}|FIELDS.keys()):
            continue
        fields={k:unicodedata.normalize("NFC",v.strip()) for k,n in FIELDS.items()
                if isinstance(v:=row.get(k),str) and len(v)<=n}
        source,target=fields.get("source",""),fields.get("target","")
        if not source or not target or (not fields.get("meaning") and not allow_missing) or not grounded(source,transcript):
            continue
        kind=row["kind"]
        if len(target.split())>(6 if kind=="phrase" else 3) or (kind!="bridge" and target!=source):
            continue
        if kind=="bridge" and (source==target or not re.search(r"[\u0c80-\u0cff]",target)):
            continue
        key=hashlib.sha256((kind+"\0"+source+"\0"+target).encode()).hexdigest()[:16]
        fields["roman"]=clean_roman(fields.get("roman"),target)
        result[key]={**fields,"id":key,"kind":kind,"included":bool(fields.get("meaning")) and row.get("included",True) is True,"use_clip":row.get("use_clip") is True}
    return list(result.values())
