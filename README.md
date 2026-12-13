# Maatu

**Learn the way you learned to speak.**

A contributor records natural speech, reviews the expressions and meanings, and publishes them for a learner. Practice uses approved human recordings, optional Roman transliteration, spoken guidance and recall. The source-only distribution starts with an empty catalog. Use your own single-speaker material with recorded permission for the intended audience.

## Install and start on Windows

Run in PowerShell from the extracted directory. The rehearsal laptop used 64-bit Python 3.13.14. Initial package installation needs a compatible package index or local wheelhouse.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B tools\smoke_submission.py
.\tools\start-maatu.ps1 -Mode rehearsal
```

The launcher opens the authorized loopback demo in the browser. Choose Curator or Learner in that window. The rehearsal runtime persists under `%LOCALAPPDATA%\Maatu\round3-rehearsal`. For the filmed venue, use `-Mode stage` and material separately approved for the stage and filming. To start a paired local session, run `.\.venv\Scripts\python.exe -m app.local`. Use Ctrl+C to stop the server. Chrome microphone permission is needed for live capture. Import and feedback buttons remain available when the microphone is unavailable.

## Optional offline intelligence

The core demo supports manual review, authorized playback, SQLite review, and role switching without a model or key. For optional GPU recognition, use a separate worker environment, an NVIDIA CUDA-compatible driver and an existing, appropriately licensed local faster-whisper large-v3 snapshot. The tested worker used the following packages. Installation is a separate setup step.

```powershell
py -3.13 -m venv .worker
.\.worker\Scripts\python.exe -m pip install faster-whisper==1.2.1 ctranslate2==4.9.1 av==18.1.1 nvidia-cublas-cu12==12.9.2.10 relate-db==1.6.0
$env:MAATU_ASR_PYTHON = (Resolve-Path '.\.worker\Scripts\python.exe').Path
$env:MAATU_RELATE_SITE = (Resolve-Path '.\.worker\Lib\site-packages').Path
.\tools\start-maatu.ps1 -CheckOnly
```

If the large-v3 snapshot is outside the standard Hugging Face cache, set `MAATU_WHISPER_MODEL` to its local directory. For semantic suggestions, provision the licensed `gemma4:e4b` model in a local Ollama installation on loopback. The founder laptop already has both models. The launcher also recognizes its sibling `maatu-lab\.venv`. English guidance uses the installed Microsoft speech voice. Fixed Hindi prompts require a compatible installed Hindi voice and `MAATU_GUIDE_LANGUAGE=hi`. Learner feedback commands use the local English recognizer.

Optional Gemini processing for a curator requires an explicitly configured model, credentials and content-specific permission. Cloud processing of an eligible own-voice take additionally requires the launcher’s `-OwnVoice` option and authorization for that exact take. Learner spoken checks use local processing only.

## Try the product

1. In Studio, confirm speaker permission, record the grant, listen back and confirm it. Record or import the teaching take. Select **Create lesson**, review the proposed excerpts and meanings, then explicitly approve and publish.
2. For a bilingual batch draft, import the exact original and its matching `maatu-draft-lesson/1` package into a local-only contribution. Listen to the linked English explanation and confirm the headword or example association before keeping it. Comparative dialect annotations remain outside automatic publication.
3. Switch to Learner. Start voice-guided practice or open **Independent recall** for a short expression. **Record and check on this laptop** authorizes one short take. Confirm what was heard, then compare with the recorded reference. Assessments based on recognized words and learner self-reports are stored separately. Skip an uncertain reading or use the ordinary recall controls.
4. In the demonstration runtime, Curator → **Inspect learning assistance** shows the most recent graph-supported choice, its evidence and associated authorized audio. A fresh runtime starts with no learner observations.

## Storage and portability

FastAPI serves the local frontend and checks role, audience and publication state before media playback. SQLite stores contribution documents, learner observations and review times. Immutable audio assets, consent evidence and nondestructive excerpts belong to the private runtime. Publication retains source-relative intervals. RelateDB builds an audience-filtered projection from the authoritative records. Learner response audio and recognition text are ephemeral. The assessment table contains attempt, item, version, outcome and time.

Keep runtimes, recordings, transcripts, real lesson packages, consent evidence, pairing secrets, keys and model files outside the source distribution. The export includes bundled fonts with their licences and the attributed public text seed. See [LICENSES.md](LICENSES.md).
