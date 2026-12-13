# Model and dataset licences

Record every model, dataset and third-party asset used, even offline/precomputed ones.

| Asset | Licence | Commercial use | Where used | Notes |
|---|---|---|---|---|
| Noto Sans Kannada (variable font) | OFL-1.1 | Yes | app/static/fonts/NotoSansKannada-Variable.ttf | Downloaded from google/fonts (ofl/notosanskannada), licence text copied to app/static/fonts/OFL.txt. Bundled locally, no runtime network fetch. |
| Fraunces (variable font) | OFL-1.1 | Yes | app/static/fonts/Fraunces-Variable.ttf | Display/heading typeface, downloaded from google/fonts (ofl/fraunces), licence copied to app/static/fonts/Fraunces-OFL.txt. Bundled locally, no runtime network fetch. |
| indic-transliteration (code) | MIT | Yes | tools/build_seed_placeholder.py (whole-word romanization), app/breakdown.py (per-syllable ISO 15919 breakdown, F4/Word Workspace) | Already a runtime dependency before this entry was added; flagged now because its use became load-bearing (F4's pronunciation breakdown) rather than just a seed-build helper. |
| faster-whisper (code) | MIT | Yes | tools/align.py, S1/S2 spikes (offline, one-time) | |
| OpenAI Whisper model weights (medium, large-v3) | MIT | Yes | tools/align.py, downloaded via Hugging Face (Systran/faster-whisper-*) | Tried for S1 word timestamps; abandoned due to a systematic ~1s timing offset (see docs/decisions.md), not a licence issue. Draft-transcript text quality was usable. |
| ctc-forced-aligner (code) | BSD-2 | Yes | not used | Considered, not run; superseded by faster-whisper attempt, then by the manual tap-to-mark fallback |
| MMS alignment weights | CC-BY-NC 4.0 | No | not used | Considered, not downloaded; avoided once faster-whisper (fully commercial-use weights) was tried instead |
| uroman | — (check on use) | — | not used | |
| "Street vendor selling leaf vegetables and roses in a Bengaluru.wav" | CC BY-SA 4.0 | Yes (with attribution + share-alike) | seed/raw/ (S1 test clip, not used in final seed data — too acoustically hard, see docs/decisions.md) | By Subhashish Panigrahi, Wikimedia Commons, 2017. Attribution: "Subhashish Panigrahi, CC BY-SA 4.0, via Wikimedia Commons". Not family content — must stay clearly labelled as such if it appears anywhere in the UI. |
| "Kannada Wikipedian Prof. Ashok Kumar.ogg" | CC BY-SA 3.0 | Yes (with attribution + share-alike) | seed/raw/ashok_kumar_clip.wav (trimmed to 90s), current S1/seed-data placeholder candidate | By Subhashish Panigrahi, Wikimedia Commons, 2013. Attribution: "Subhashish Panigrahi, CC BY-SA 3.0, via Wikimedia Commons". Not family content — must stay clearly labelled as such if it appears anywhere in the UI. |

### Offline public text references

The two Wikidata senses in `app/public_lexicon.tsv` use CC0 1.0. Each row identifies the source revision. The two Tatoeba pairs retain their original texts, sentence IDs and contributor attribution in the same file. They are available under [CC BY 2.0 France](https://creativecommons.org/licenses/by/2.0/fr/). English sources are [4774182](https://tatoeba.org/en/sentences/show/4774182) and [329713](https://tatoeba.org/en/sentences/show/329713). The importer adds normalized lookup keys. These are written references without audio or personal teaching approval.

The optional local compiler uses the installed Gemma 4 E4B model and the installed RelateDB 1.6.0 engine. Both upstream projects publish under Apache 2.0. Maatu does not redistribute their binaries, NVIDIA cuBLAS or Microsoft voices. [Google model card](https://huggingface.co/google/gemma-4-E4B-it), [RelateDB package](https://pypi.org/project/relate-db/1.6.0/).
