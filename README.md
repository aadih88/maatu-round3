# Maatu

**Learn the way you learned to speak.**

Turn the language you hear into the language you can use.

Voice-first heritage-language learning powered by authentic human recordings, AI and personal linguistic knowledge graphs.

## The Problem

Maatu began with a gap its founder, Aditya Hegde, felt as a Kannada speaker. He could follow everyday conversation but could not rely on Kannada script to learn an unfamiliar word. At home, his parents used regional expressions he understood in context and struggled to recall later. When speaking, an English or Hindi word often came to mind first.

Code-switching is a natural part of those conversations. Aditya wanted the choice to use the Kannada expression too. Hearing how a relative says it helps him understand where it fits. Retrieving it later is a separate skill that needs practice.

## The Solution

A contributor can tell a story in their own words or teach a word, explain its meaning aloud and use it in a sentence. Maatu turns the recording into a draft of useful words, short phrases and longer listening passages. The curator listens, corrects or excludes suggestions, and approves what learners may hear.

The learner can then hear a word in the original speaker’s voice, discover its meaning and try saying it from memory. If recall is difficult, Maatu can bring back the original context or a related, reviewed example. Each contribution can support several activities without asking its speaker to design a curriculum.

## Three Core Engineering Pillars

| Pillar | What it does |
| --- | --- |
| **1. Voice Compiler** | Proposes speech regions, transcribes them and extracts vocabulary, short phrases and candidate meanings. Vocabulary bridging can suggest a Kannada alternative to a familiar English or Hindi word. The compiler validates span identifiers and linguistic evidence item by item. An isolated word clip requires alignment evidence and curator review. Otherwise the learner hears the enclosing excerpt labelled **Hear in context**. |
| **2. Personal Linguistic Knowledge Graph** | Links vocabulary occurrences, expressions, reviewed examples, sentence patterns and audio references. A difficulty recorded for one expression can lead to another speaker’s example when a reviewed relationship connects them. The graph inspector shows the traversal, its reason and the associated permitted audio. |
| **3. Adaptive Learning Engine** | Selects discovery, comprehension or retrieval practice using explicit requests, due reviews, reported difficulty and available material. It stores confirmed spoken assessments separately from self-reports. Simple scheduling rules bring difficult material back sooner. Reported meaning difficulty is due in five minutes. A remembered item is due in one day. |

## How It Works

```mermaid
flowchart TD
    A["Curator sets up a single-speaker contribution"] --> B{"Recorded grant confirmed for this audience and use?"}
    B -->|Yes| T["Record or import the teaching take"]
    T --> C["Private audio storage · immutable original and grant"]
    B -->|Missing permission| H["Pause contribution"]
    C --> D["Voice Compiler · acoustic proposals and validated source intervals"]
    D --> L["On-device Whisper and Gemma"]
    D -->|Eligible material and explicit permission| G["Optional Gemini inference"]
    D --> M["Manual review fallback"]
    L --> R["Curator hears, corrects and approves selected material"]
    G --> R
    M --> R
    R -->|Publish| S[("SQLite · contributions, grants and publication state")]
    S --> K["RelateDB · rebuildable graph of visible material and learner observations"]
    S --> E["Deterministic activity selection and review scheduling"]
    K -->|Reviewed examples and context| E
    E --> P["Learner discovers, understands or recalls"]
    P --> F["Self-report or confirmed local spoken assessment"]
    F -->|Observation and review state| S
    P -->|Request reference| X{"Playback allowed now?"}
    S -->|Role, audience, publication and withdrawal| X
    C -->|Approved source interval| X
    X -->|Yes| Y["Authentic human audio"]
```

SQLite is the source of truth. The application can rebuild the graph for the current audience or continue with deterministic selection if RelateDB is unavailable. A graph result identifies a useful recording. FastAPI checks access again when the learner presses Play.

## Voice-First Experience

- **Discover.** Hear the speaker and the meaning. Roman transliteration supports learners who cannot read Kannada. Kannada script is optional. A bilingual teaching package can preserve the speaker’s own English explanation alongside the headword and example.
- **Understand and recall.** Listen to Kannada and try to retrieve its meaning, or hear a meaning cue and try to say the Kannada expression. Independent recall keeps the answer and reference playback hidden until reveal or help.
- **Check a spoken answer.** With permission for that take, local recognition proposes what it heard. The learner can confirm or reject the reading. Maatu checks reviewed words, alternatives, inflections and vocabulary bridges, then offers spoken feedback and authentic reference playback. Unclear input can be skipped or compared by ear.
- **Practise hands-free.** The guide gives listening and speaking turns with response time based on the reference duration. Optional English voice commands include **Remembered**, **Need help**, **Repeat**, **Skip** and **Stop**. Equivalent buttons work in a noisy room, with a denied microphone or while speech recognition warms up.

## Technology Stack

| Layer | Implementation |
| --- | --- |
| Application | Python, FastAPI and Uvicorn on loopback. The browser uses HTML, CSS, JavaScript, microphone capture and locally bundled fonts. |
| Speech and audio | PyAV handles audio decoding. Whisper **large-v3** runs offline through **faster-whisper 1.2.1** and **CTranslate2 4.9.1** in an isolated CUDA worker using `int8_float16`. |
| Semantic inference | **Gemma 4 E4B** (`gemma4:e4b`) via local Ollama, with structured candidate output. Optional Gemini inference uses an explicitly configured model and permission for eligible material. |
| Knowledge and memory | SQLite persists contributions, consent, publication, learner observations and due dates. Embedded **RelateDB 1.6.0** serves an in-process graph projection and parameterized traversals. |
| Spoken guidance | Installed Windows speech voices provide English facilitation and supported fixed Hindi prompts. An installed English Windows recognizer handles the small command vocabulary. Authentic recordings supply the pronunciation reference. |

## Engineering Evidence

These are controlled engineering results from the finale build. The browser runs used public or generated fixtures. Customer adoption, retention and learning gains have yet to be measured.

| Check | Observed result |
| --- | --- |
| Guided practice in Chrome | **Five activities, four clicks and zero typed fields** in 252 seconds. The run included 27 spoken guide turns and 13 reference playbacks. |
| Spoken retrieval | **Seven controlled cases** covered an English match, accepted alternative, partial response, different reviewed meaning, familiar-language bridge, a public Kannada word match and uncertain noise. Warm time from **Stop** to result was **1.39–3.83 seconds** on the rehearsal laptop. Model preparation was measured separately. |
| Regression suite | **87 distinct Python test cases and three JavaScript tests passed** across the recorded runs. The main run passed 86 Python cases and a separate opt-in run passed one more. Two optional hosted Gemini comparisons remained unexecuted in that verification. |
| Cross-recording assistance | In a disposable runtime with two generated contributions, a retrieval difficulty on the first expression led through a shared reviewed sentence pattern to the second. Its authorized audio endpoint returned a playable WAV. |
| Bilingual teaching and withdrawal | Chrome imported, reviewed and published a bilingual fixture. After restart, the headword and example explanations played from their original spoken intervals. The audio bytes matched the source cuts. Withdrawing the contribution denied subsequent playback. |
| Separate synthetic graph benchmark | A standalone RelateDB experiment ingested **100,000 synthetic nodes and 364,468 relationships**. These counts describe the scaling experiment only. The source distribution starts with an empty lesson catalogue. |

## Privacy and Responsible AI

Recording permission, processing scope and publication approval are distinct decisions. The curator records the speaker’s grant, listens back and confirms its scope before submitting teaching audio. Source-relative intervals preserve provenance. Stage playback and organizer filming require the applicable permissions. Withdrawal is enforced on subsequent media requests.

Processing defaults to the laptop. Cloud assistance for an eligible nonprivate own-voice recording requires an enabled provider, separate processing permission and authorization for that exact take. Private family recordings and their derivatives stay local. Learner spoken checks also run locally. Response audio and recognized text are ephemeral. A confirmed assessment stores the attempt, learning item, version, outcome and time.

## Current Capabilities and Limitations

| Area | What to expect today |
| --- | --- |
| Kannada recognition | On five clean Kannada read-speech samples, local large-v3 produced roughly 66% word error and 18% character error. This small sample does not establish accuracy for spontaneous speech or regional dialects. Transcripts, meanings, transliterations and bridges need human review. |
| Audio alignment | **Play word** requires a reviewed isolated interval. When alignment is uncertain, **Hear in context** plays the larger authentic excerpt. A suggested vocabulary bridge may have no recorded pronunciation of its own. |
| Personalization | A session has a fixed expression queue. Confirmed assessments and self-reports can influence later selection and assistance. History belongs to each expression occurrence and version. The same word in two recordings does not automatically share mastery. |
| Scope of feedback | Spoken assessment targets short vocabulary retrieval. It can return an uncertain result. General conversational ability, pronunciation and fluency are ungraded. Demonstrated task completion does not establish learning efficacy. |

## Commercial Vision

The proposed smartphone experience starts at the moment someone hears an unfamiliar expression. With the speaker’s permission, a learner could capture it, get help preparing a lesson, and return to the approved audio during offline practice. Families and language communities could build small collections around the expressions they use.

A future managed inference service could make contribution practical on phones without a capable GPU, alongside an optional private-processing path for sensitive material. The current deliverable is the local Windows prototype below. Smartphone deployment, managed inference and the business model remain future work.

## Getting Started

The submission intentionally contains **no private recordings, transcripts of family recordings or populated family learning database**. Start with a single-speaker recording you have permission to use. The bundled public lexical seed supplies written references only.

### Install and start on Windows

Run in PowerShell from the repository root or extracted source directory. The rehearsal laptop used 64-bit Python 3.13.14. Initial package installation needs a compatible package index or local wheelhouse.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B tools\smoke_submission.py
.\tools\start-maatu.ps1 -Mode rehearsal
```

The launcher opens the authorized loopback demo in the browser. Choose Curator or Learner in that window. The rehearsal runtime persists under `%LOCALAPPDATA%\Maatu\round3-rehearsal`. For the filmed venue, use `-Mode stage` and material separately approved for the stage and filming. To start a paired local session, run `.\.venv\Scripts\python.exe -m app.local`. Use Ctrl+C to stop the server. Chrome microphone permission is needed for live capture. Import and feedback buttons remain available when the microphone is unavailable.

### Optional offline intelligence

The core demo supports manual review, authorized playback, SQLite review, and role switching without a model or key. For optional GPU recognition, use a separate worker environment, an NVIDIA CUDA-compatible driver and an existing, appropriately licensed local faster-whisper large-v3 snapshot. The tested worker used the following packages. Installation is a separate setup step.

```powershell
py -3.13 -m venv .worker
.\.worker\Scripts\python.exe -m pip install faster-whisper==1.2.1 ctranslate2==4.9.1 av==18.1.1 nvidia-cublas-cu12==12.9.2.10 relate-db==1.6.0
$env:MAATU_ASR_PYTHON = (Resolve-Path '.\.worker\Scripts\python.exe').Path
$env:MAATU_RELATE_SITE = (Resolve-Path '.\.worker\Lib\site-packages').Path
.\tools\start-maatu.ps1 -CheckOnly
```

If the large-v3 snapshot is outside the standard Hugging Face cache, set `MAATU_WHISPER_MODEL` to its local directory. For semantic suggestions, provision the licensed `gemma4:e4b` model in a local Ollama installation on loopback. The launcher also recognizes its sibling `maatu-lab\.venv`. English guidance uses the installed Microsoft speech voice. Fixed Hindi prompts require a compatible installed Hindi voice and `MAATU_GUIDE_LANGUAGE=hi`. Learner feedback commands use the local English recognizer.

Optional Gemini processing for a curator requires an explicitly configured model, credentials and content-specific permission. Set `MAATU_GEMINI_MODEL` and either `GEMINI_API_KEY` or `MAATU_GEMINI_KEY` in your local environment. Cloud processing of an eligible own-voice take additionally requires the launcher’s `-OwnVoice` option and authorization for that exact take. Learner spoken checks use local processing only.

### Try the product

1. In Studio, confirm speaker permission, record the grant, listen back and confirm it. Record or import the teaching take. Select **Create lesson**, review the proposed excerpts and meanings, then explicitly approve and publish.
2. For a bilingual batch draft, import the exact original and its matching `maatu-draft-lesson/1` package into a local-only contribution. Listen to the linked English explanation and confirm the headword or example association before keeping it. Comparative dialect annotations remain outside automatic publication.
3. Switch to Learner. Start voice-guided practice or open **Independent recall** for a short expression. **Record and check on this laptop** authorizes one short take. Confirm what was heard, then compare with the recorded reference. Assessments based on recognized words and learner self-reports are stored separately. Skip an uncertain reading or use the ordinary recall controls.
4. In the demonstration runtime, Curator → **Inspect learning assistance** shows the most recent graph-supported choice, its evidence and associated authorized audio. A fresh runtime starts with no learner observations.

### Storage and portability

FastAPI serves the local frontend and checks role, audience and publication state before media playback. SQLite stores contribution documents, learner observations and review times. Immutable audio assets, consent evidence and nondestructive excerpts belong to the private runtime. Publication retains source-relative intervals. RelateDB builds an audience-filtered projection from the authoritative records. Learner response audio and recognition text are ephemeral. The assessment table contains attempt, item, version, outcome and time.

Keep runtimes, recordings, transcripts, real lesson packages, consent evidence, pairing secrets, keys and model files outside the source distribution. The export includes bundled fonts with their licences and the attributed public text seed. See [LICENSES.md](LICENSES.md).

## About

Built by Aditya Hegde for the Scaler × Wispr Flow India Runs on Voice hackathon finale.
