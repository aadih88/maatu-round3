"""Write a new source-only release ZIP from a fixed list. With no argument, list the files."""
import argparse
from pathlib import Path, PurePosixPath
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT=Path(__file__).resolve().parents[1]
MODULES="""alignment batch_import chain contributions curation db facilitator knowledge learning_units lesson_generation
lesson_view lessons lexicon listen_mode local model_settings public_audio_worker response_worker review spoken_response
studio studio_audio teaching_import timing_quality voice_commands voice_compiler whisper_worker"""
SCRIPTS="""annotation audioPlayer capture demoRole excerptEditor guidedPractice home icons listenMode pair practice roomShell
spokenResponse studio studioGuide"""
FILES=[".gitignore","README.md","tools/export_submission.py","LICENSES.md","requirements.txt","tools/start-maatu.ps1","tools/smoke_submission.py",
       "app/public_lexicon.tsv","app/static/fonts/Fraunces-OFL.txt","app/static/fonts/OFL.txt",
       "app/static/fonts/Fraunces-Variable.ttf","app/static/fonts/NotoSansKannada-Variable.ttf"]
FILES += ["app/"+s+".py" for s in MODULES.split()]
FILES += ["app/static/js/"+s+".js" for s in SCRIPTS.split()]
FILES += ["app/static/"+s+".html" for s in ("demo","home","pair","practice","studio")]
FILES += ["app/static/css/"+s+".css" for s in ("v0","rooms","emergent","app")]
# An empty catalog boots independently. No previous lesson text or personal metadata is read.
EMPTY={"content/lessons.json":b'{"speakers":{},"lessons":[]}\n'}
SECRET=re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|AIza[0-9A-Za-z_-]{35}|sk-[a-zA-Z0-9_-]{32,}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",nargs="?",type=Path)
    args=parser.parse_args()
    records={}
    for name in FILES:
        p=ROOT/("SUBMISSION_README.md" if name=="README.md" and (ROOT/"SUBMISSION_README.md").is_file() else name)
        if p.resolve(strict=True)!=p or not p.is_file() or p.stat().st_size>8_000_000:
            raise ValueError("Unexpected source file: "+name)
        data=p.read_bytes()
        if p.suffix!=".ttf" and SECRET.search(data):
            raise ValueError("Review possible secret in "+name)
        records[name]=data
    records.update(EMPTY)
    if args.output is None:
        print("\n".join(sorted(records)))
        return
    if args.output.suffix.lower()!=".zip":
        parser.error("Choose a new .zip path.")
    with ZipFile(args.output,"x",compression=ZIP_DEFLATED) as out:
        for name,data in sorted(records.items()):
            member=ZipInfo(str(PurePosixPath(name)),date_time=(1980,1,1,0,0,0))
            member.compress_type=ZIP_DEFLATED
            member.create_system=3
            member.external_attr=0o100644 << 16
            out.writestr(member,data)
    with ZipFile(args.output) as archive:
        assert set(archive.namelist())==set(records) and archive.testzip() is None
    print(f"{len(records)} approved paths. Verified {args.output.resolve()}")


if __name__=="__main__":main()
