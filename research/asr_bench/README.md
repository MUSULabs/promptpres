# ASR benchmark (D-079)

Which Thai speech-to-text model fits PromptPre's best, measured on our own audio. The candidates, data sets and the
selection rule are fixed in `candidates.yaml` (written before any result). Nothing here changes the running system.

| File | Does |
|---|---|
| `candidates.yaml` | models, data sets, gates, ranking rule |
| `sets.py` | set A = D-071 read-aloud takes T0 + T3 (script text from `steps.csv`); set B = team clips + verbatim text |
| `metrics.py` | CER, filler recall (the S3 rule itself), false fillers, selection rule — read this to see how each number is made |
| `prepare_models.py` | downloads / converts the local models into `models/` (several GB each) |
| `run_local.py` | transcribes a set with local models, same decoding as `worker/extract/asr.py` |
| `run_api.py` | set B only, refuses anything not marked `cloud_ok` or stored under the vault `Data/` folder, budget cap |
| `score.py` | `results.csv` + `report.md` in the run folder |
| `listen.py` | blind listening kit for the fillers a model counted where the script has none, plus matched controls; `score` joins the saved answers with the key |

Run folders live under `Data/Research_Private/D071/asr_bench/` (participants' audio, never in Git).

```powershell
python -m research.asr_bench.prepare_models --only L2,L3,L4,L5
python -m research.asr_bench.run_local --out ..\..\Data\Research_Private\D071\asr_bench\run-20261204 --set a --only L1,L2,L3,L4,L5
python -m research.asr_bench.score --run ..\..\Data\Research_Private\D071\asr_bench\run-20261204
```

Set B: put each team clip's 16 kHz mono wav and a UTF-8 `.txt` verbatim transcript (fillers written as heard) in
`data/eval/inputs/asr_set_b/`, list them in `manifest.csv` (`clip_id,wav,transcript,cloud_ok`), then
`run_local --set b`, `run_api --only A1 --dry-run` (shows the cost), `run_api --only A1`.

Tests: `python -m pytest research/tests/test_asr_bench.py`.
