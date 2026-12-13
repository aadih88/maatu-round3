"""Start a disposable loopback demo, exercise both roles, then close the owned process."""
import http.cookiejar
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPCookieProcessor,ProxyHandler


def main():
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="maatu-source-smoke-") as folder:
        env={**os.environ,"MAATU_RUNTIME":str(Path(folder)/"round3-rehearsal"),"MAATU_AUDIENCE":"local",
             "AUDIO_DIR":str(Path(folder)/"empty"),"MAATU_DATA_DIR":str(Path(folder)/"empty-data"),
             "MAATU_DISABLE_GRAPH":"1","MAATU_WARM_LEARNER":"0","PYTHONDONTWRITEBYTECODE":"1"}
        child=subprocess.Popen([sys.executable,"-B","-c",
            "from app.local import run_demo;run_demo(0,lambda u:print(u,flush=True))"],
            cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        try:
            address=child.stdout.readline().strip()
            tab=urlsplit(address)
            assert tab.hostname=="127.0.0.1" and tab.fragment,"Demo startup failed"
            origin="http://"+tab.netloc
            client=build_opener(ProxyHandler({}),HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def load(path,body=None):
                req=Request(origin+path,data=body,headers={"Origin":origin,"Content-Type":"application/json"})
                with client.open(req,timeout=8) as reply:return reply.read()
            assert json.loads(load("/api/demo/start",tab.fragment.encode()))["role"]=="operator"
            assert b"studio.js" in load("/studio.html")
            load("/api/demo/role",b'{"role":"learner"}')
            assert json.loads(load("/api/session"))["role"]=="learner"
            assert b"home.js" in load("/home.html")
            assert isinstance(json.loads(load("/api/lessons")),list)
            assert json.loads(load("/api/learning/progress"))==[]
            print("PASS: loopback startup, launcher access, curator Studio, learner Home, catalog and empty history.")
        finally:
            child.terminate()
            child.wait(timeout=12)


if __name__=="__main__":main()
