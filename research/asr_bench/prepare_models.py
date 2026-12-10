"""Download and convert the local benchmark models into Code/promptpres/models (gitignored) (D-079).

    python -m research.asr_bench.prepare_models --only L2,L3

- alias models (large-v3-turbo): faster_whisper.download_model into models/whisper, like large-v3.
- Thai fine-tunes (convert_from): CTranslate2 conversion with int8_float16 weights so they load like large-v3
  on the 4 GB GTX 1650. The tokenizer and the 128-bin feature settings are copied from the source repo; a repo
  without tokenizer.json gets one written from its own tokenizer files.
Needs `transformers` and `torch` (CPU is enough) for the conversion. Downloads several GB per model; the source
weights stay in models/hf-src (delete that folder after the benchmark if space is short).
"""
from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

from .common import CODE, candidate, load_bench


def prepare(c: dict) -> Path:
    if c["kind"] != "local":
        raise SystemExit(f"{c['id']} is not a local faster-whisper candidate")
    if not c["model"].startswith("models/"):
        from faster_whisper import download_model
        return Path(download_model(c["model"], cache_dir=str(CODE / "models" / "whisper")))
    target = CODE / c["model"]
    if (target / "model.bin").exists():
        return target
    from ctranslate2.converters import TransformersConverter
    from huggingface_hub import snapshot_download
    from transformers import WhisperTokenizerFast

    source = Path(snapshot_download(c["convert_from"], cache_dir=str(CODE / "models" / "hf-src")))
    TransformersConverter(str(source), low_cpu_mem_usage=True).convert(
        str(target), quantization="int8_float16")
    for name in ("preprocessor_config.json", "tokenizer.json"):
        if (source / name).exists():
            shutil.copy(source / name, target / name)
    if not (target / "tokenizer.json").exists():
        with tempfile.TemporaryDirectory() as tmp:
            WhisperTokenizerFast.from_pretrained(str(source)).save_pretrained(tmp)
            shutil.copy(Path(tmp) / "tokenizer.json", target / "tokenizer.json")
    (target / "SOURCE.txt").write_text(f"converted from {c['convert_from']} ({c['source']}), int8_float16\n",
                                       encoding="utf-8")
    return target


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", required=True)
    args = ap.parse_args(argv)
    try:   # use the Windows certificate store (the dev laptop's TLS chain is not in certifi's bundle)
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
    bench = load_bench()
    for cid in args.only.split(","):
        print(cid, prepare(candidate(bench, cid.strip())), flush=True)


if __name__ == "__main__":
    main()
