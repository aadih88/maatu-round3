"""One explicitly authorized batch. No SDK, file service, retries or redirects."""
import json
import os
import re
import sys
import urllib.error

from app.voice_compiler import post_json
from app.lesson_generation import INSTRUCTION, plan_schema
from app.model_settings import gemini_key, budget, report_phase


def main():
    batch = json.load(sys.stdin)
    model = os.environ.get("MAATU_GEMINI_MODEL", "")
    key = gemini_key()
    if not key or not re.fullmatch(r"[A-Za-z0-9.-]+", model):
        raise ValueError("Hosted model settings missing")
    parts = [{"text": INSTRUCTION + " Expected language: " + batch["language"] +
              ". Never split one evidence ID. Preserve the full utterance if it cannot be divided using adjacent IDs."}]
    keys = []
    source_keys={}
    for index,clip in enumerate(batch["clips"],1):
        # Short evidence labels reduce copying errors. Only this worker can map them to real regions.
        label=f"s{index}"
        keys.append(label)
        source_keys[label]=clip["key"]
        parts.extend([{"text": label}, {"inlineData":{"mimeType":"audio/wav","data":clip["wav"]}}])
    schema=plan_schema(keys)
    report_phase("gemini")
    print(json.dumps({"stage":"gemini"}),flush=True)
    try:
        data = post_json("https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent",
                         {"contents":[{"parts":parts}],"generationConfig":{"temperature":0,"responseMimeType":"application/json","responseJsonSchema":schema}},
                         {"x-goog-api-key":key}, timeout=budget()-5)
    except urllib.error.HTTPError as exc:
        print(json.dumps({"provider_error":exc.code}), flush=True)
        return
    except (OSError, TimeoutError):
        print(json.dumps({"unavailable":True}), flush=True)
        return
    fields = json.loads(data["candidates"][0]["content"]["parts"][-1]["text"])
    for expression in fields["expressions"]:
        if isinstance(expression,dict) and isinstance(expression.get("ids"),list):
            expression["ids"]=[source_keys.get(label,"unknown") if isinstance(label,str) else "unknown" for label in expression["ids"]]
    print(json.dumps({"plan":fields}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError,ValueError,TypeError,IndexError):
        print(json.dumps({"issue":"invalid_response"}),flush=True)
