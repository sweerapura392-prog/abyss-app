"""EXPLICIT, user-run download of optional offline models. This is the only place in the project
that contacts the internet, and only when you run it:

    python -m abyss.tools.fetch_models --whisper base
    python -m abyss.tools.fetch_models --piper en_US-lessac-medium
"""
import argparse
import sys
import urllib.request

from ..core.paths import data_dir

PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


def piper_urls(voice):
    lang_region, name, quality = voice.split("-")
    lang = lang_region.split("_")[0]
    base = f"{PIPER_BASE}/{lang}/{lang_region}/{name}/{quality}/{voice}"
    return [base + ".onnx", base + ".onnx.json"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--whisper", metavar="SIZE", help="tiny | base | small | medium")
    ap.add_argument("--piper", metavar="VOICE", help="e.g. en_US-lessac-medium")
    a = ap.parse_args(argv)
    if not (a.whisper or a.piper):
        ap.print_help()
        return 1
    if a.whisper:
        from faster_whisper import download_model
        out = data_dir() / "models" / "whisper"
        out.mkdir(parents=True, exist_ok=True)
        print(f"Downloading Whisper '{a.whisper}' from Hugging Face into {out} ...")
        download_model(a.whisper, cache_dir=str(out))
        print("done")
    if a.piper:
        out = data_dir() / "models" / "piper"
        out.mkdir(parents=True, exist_ok=True)
        for url in piper_urls(a.piper):
            dest = out / url.rsplit("/", 1)[1]
            print(f"Downloading {url}")
            urllib.request.urlretrieve(url, dest)
        print(f"done. Also place piper.exe (https://github.com/rhasspy/piper/releases) in {data_dir() / 'piper'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
