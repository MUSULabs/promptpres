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
| `run_server.py` | transcribes a set through a local VISAI OpenSpeech server (`kind: local_server`, 127.0.0.1 only); word times from the CTC tokens |
| `speed.py` | times one server model alone (only its mode loaded, 2 warm-up takes, all takes × repeats) and reads its GPU memory, card and spill into system memory, from the Windows per-process counters; writes `<run>/<id>/speed.json`, which `score.py` uses for RTF and GPU MB; also checks each clip's text against the scored run |
| `onsets.py` | word-time check: the first word after ≥0.5 s of silence against the Silero VAD speech start (system VAD settings); `<run>/onsets.json` |
| `bootstrap.py` | 95% intervals by resampling speakers (10,000 rounds, seed 79); every model against L1, plus `--also id:vs` pairs |
| `plot.py` | thesis figures 4-9 (CER × filler recall with intervals) and 4-10 (RTF and GPU MB against the gates) |

Run folders live under `Data/Research_Private/D071/asr_bench/` (participants' audio, never in Git).

```powershell
python -m research.asr_bench.prepare_models --only L2,L3,L4,L5
python -m research.asr_bench.run_local --out ..\..\Data\Research_Private\D071\asr_bench\run-20261204 --set a --only L1,L2,L3,L4,L5
python -m research.asr_bench.score --run ..\..\Data\Research_Private\D071\asr_bench\run-20261204
```

Round 2 (10 Dec 2026, adds VISAI L7–L9; start the VISAI server first for `run_server`):

```powershell
python -m research.asr_bench.run_server --out ..\..\Data\Research_Private\D071\asr_bench\run-20261210 --only L7,L8,L9 --condition noprompt
python -m research.asr_bench.speed --run ..\..\Data\Research_Private\D071\asr_bench\run-20261210 --only L7,L8,L9 --repeats 2
python -m research.asr_bench.score --run ..\..\Data\Research_Private\D071\asr_bench\run-20261210
python -m research.asr_bench.bootstrap --run ..\..\Data\Research_Private\D071\asr_bench\run-20261210 --also L7:L8,L7:L9
python -m research.asr_bench.onsets --run ..\..\Data\Research_Private\D071\asr_bench\run-20261210 --rows L1,L1-noprompt,L7-noprompt,L8-noprompt,L9-noprompt
python -m research.asr_bench.plot --run ..\..\Data\Research_Private\D071\asr_bench\run-20261210 --out ..\..\Knowledge\04_Thesis\figures --winner L7
```

`speed.py --server-args "--gpu-mem-limit-mb 3600 --batch-size 1" --name speed_cap3600` times a capped setting without
replacing `speed.json`.

Set B: put each team clip's 16 kHz mono wav and a UTF-8 `.txt` verbatim transcript (fillers written as heard) in
`data/eval/inputs/asr_set_b/`, list them in `manifest.csv` (`clip_id,wav,transcript,cloud_ok`), then
`run_local --set b`, `run_api --only A1 --dry-run` (shows the cost), `run_api --only A1`.

Tests: `python -m pytest research/tests/test_asr_bench.py`.
