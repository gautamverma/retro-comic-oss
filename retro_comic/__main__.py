"""Retro comic motion-comic pipeline.

  python -m retro_comic new <name>                  create comics/<name>/ with a config template
  python -m retro_comic run <name>                  panels -> script -> render
  python -m retro_comic run <name> --stage cast     one stage only (panels | script | cast | render)
  python -m retro_comic say <name> <speaker> "<Hindi text>"   hear one line (pronunciation check)
  python -m retro_comic series <series> status|run|add-ref|promote|dismiss|lock-voices
                                                    see retro_comic/series.py

Every stage caches its output under work/<name>/, so a re-run makes no new Bedrock
or Polly call unless an input changed.
"""
import argparse
import json
import time

from retro_comic import cast, panels, render, script
from retro_comic.common import COMICS, Comic

STAGES = {"panels": panels.run, "script": script.run, "cast": cast.run, "render": render.run}

TEMPLATE = {
    "series": "example",
    "issue": "<YYYY-MM of publication>",
    "title": "<story title, used in the review page>",
    "cast": {
        "_example_guest": {"description": "<looks, for Claude to match>", "gender": "male", "age": "adult"},
    },
}


def main():
    ap = argparse.ArgumentParser(prog="python -m retro_comic")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="create comics/<name>/ with a config template")
    n.add_argument("name")
    r = sub.add_parser("run", help="run the pipeline for comics/<name>/")
    r.add_argument("name")
    r.add_argument("--stage", choices=list(STAGES), help="run one stage only")
    y = sub.add_parser("say", help="speak one line with the issue's voices and pronunciation rules")
    y.add_argument("name")
    y.add_argument("speaker")
    y.add_argument("text")
    s = sub.add_parser("series", help="run and manage a whole series")
    s.add_argument("series")
    s.add_argument("action", choices=["status", "run", "add-ref", "promote", "dismiss", "lock-voices"])
    s.add_argument("rest", nargs="*")
    s.add_argument("--max-issues", type=int)
    s.add_argument("--id")
    s.add_argument("--name")
    s.add_argument("--gender", choices=["male", "female"])
    s.add_argument("--age", choices=["child", "young", "adult", "old"])
    s.add_argument("--description")
    a = ap.parse_args()

    if a.cmd == "new":
        d = COMICS / a.name
        (d / "pages").mkdir(parents=True, exist_ok=True)
        (d / "dialogues").mkdir(exist_ok=True)
        cfg = d / "comic.json"
        if not cfg.exists():
            cfg.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n")
        print(f"Created {d}. Put the page scans in {d / 'pages'} (page_01.jpeg, page_02.jpeg, ...) "
              f"and set issue (YYYY-MM) and title in {cfg}. The title card is found automatically. "
              f"Add a character that appears only in this comic to the cast block, or remove the example.")
        return
    if a.cmd == "say":
        from retro_comic.pronounce import respell
        from retro_comic.render import tts, write_wav
        comic = Comic(a.name)
        out = comic.out / "voices" / "say.wav"
        write_wav(out, tts(comic, a.speaker, a.text))
        print(f"  spoken text: {respell(comic, a.text)}\n  audio: {out}")
        return
    if a.cmd == "series":
        from retro_comic import series
        series.main(a)
        return

    comic = Comic(a.name)
    for stage, fn in STAGES.items():
        if a.stage and stage != a.stage:
            continue
        t0 = time.time()
        print(f"[{stage}]")
        fn(comic)
        print(f"[{stage}] {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
