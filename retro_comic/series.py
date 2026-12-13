"""Run a whole series in publication order, and manage its characters.

  python -m retro_comic series <name> status
  python -m retro_comic series <name> run [--max-issues N]
  python -m retro_comic series <name> add-ref <character> <issue folder> <panel name> <index>
  python -m retro_comic series <name> promote <cand_id> --id <id> --name <Hindi name> --gender G --age A
  python -m retro_comic series <name> dismiss <cand_id>
  python -m retro_comic series <name> lock-voices

"run" takes the issues in publication order (comic.json "issue", YYYY-MM). For each issue
it runs panels and script. Cast and render run only when every page's dialogue file is
reviewed. Issues that wait for review are reported; the run goes on to the next issue.
Every stage is cached, so a stopped run resumes where it stopped.
Status is written to assets/series/<name>/manifest.json.
"""
import json
import time
from datetime import datetime, timezone

from PIL import Image

from retro_comic import candidates, cast, panels, render, script
from retro_comic.cast import lock_voices
from retro_comic.common import Comic, Series


def issue_status(comic):
    pages = comic.pages()
    if not pages:
        return "no pages"
    if not all((comic.panels / f"{p.stem}_panels_debug.jpg").exists() for p in pages):
        return "new"
    dl = [comic.dialogues / f"{p.stem}.json" for p in pages]
    if not all(f.exists() for f in dl):
        return "panels done"
    if not all(json.loads(f.read_text()).get("reviewed") for f in dl):
        return "needs review"
    video = comic.out / f"{comic.name}.mp4"
    if not video.exists() or video.stat().st_mtime < max(f.stat().st_mtime for f in dl):
        return "reviewed"
    return "rendered"


def _write_manifest(series, rows):
    m = {"series": series.name, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "issues": rows}
    (series.dir / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n")


def status(series):
    rows = []
    for name in series.issues():
        c = Comic(name)
        rows.append({"issue": c.issue, "folder": name, "pages": len(c.pages()), "status": issue_status(c)})
    _write_manifest(series, rows)
    for r in rows:
        print(f"  {r['issue']:<9} {r['folder']:<28} {r['pages']:>2} pages  {r['status']}")
    store = candidates.load(series)
    waiting = [g["id"] for g in store["groups"] if g["status"] == "offered"]
    print(f"  candidates waiting for a decision: {len(waiting)} {waiting if waiting else ''}")
    return rows


def run(series, max_issues=None):
    lock_voices(series)
    done = 0
    for name in series.issues():
        if max_issues is not None and done >= max_issues:
            print(f"  stopped after {done} issue(s) (--max-issues)")
            break
        comic = Comic(name)
        st = issue_status(comic)
        print(f"[{comic.issue} {name}] {st}")
        if st in ("rendered", "no pages"):
            continue
        t0 = time.time()
        if st in ("new", "panels done", "needs review"):
            panels.run(comic)
            script.run(comic)
            _record_appearances(series, comic)
        if issue_status(comic) == "reviewed":
            cast.run(comic)
            render.run(comic)
        print(f"[{comic.issue} {name}] now {issue_status(comic)} ({time.time() - t0:.0f}s)")
        done += 1
        newly = candidates.offer(series)
        if newly:
            print(f"  new recurring-character candidates offered: {newly} -> {series.out / 'candidates.html'}")
    return status(series)


def _record_appearances(series, comic):
    """Add this issue to the appearances of every known character Claude found in it."""
    found = set()
    for meta_f in comic.layers.glob("*/meta.json"):
        for c in json.loads(meta_f.read_text())["characters"]:
            found.add(c["name"])
    series.registry = json.loads(series.registry_path.read_text())  # promote may have changed it
    changed = False
    for cid, c in series.registry["characters"].items():
        if cid in found and comic.issue not in c.setdefault("appearances", []):
            c["appearances"] = sorted(c["appearances"] + [comic.issue])
            changed = True
    if changed:
        series.save()


def add_ref(series, character, issue_folder, panel_name, index):
    """Copy one head crop from a processed issue into the character's reference set."""
    if character not in series.registry["characters"]:
        raise SystemExit(f"{character} is not in the registry")
    comic = Comic(issue_folder)
    meta = json.loads((comic.layers / panel_name / "meta.json").read_text())
    c = meta["characters"][index]
    crop = Image.open(comic.layers / panel_name / "panel.png").crop(tuple(c["head_box"]))
    d = series.refs / character
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{comic.issue}_{panel_name}_{index}.png"
    crop.save(f)
    print(f"  {f} (Claude named it {c['name']})")


def main(args):
    series = Series(args.series)
    if args.action == "status":
        status(series)
    elif args.action == "run":
        run(series, args.max_issues)
    elif args.action == "add-ref":
        add_ref(series, *args.rest[:3], int(args.rest[3]))
    elif args.action == "promote":
        for line in candidates.promote(series, args.rest[0], args.id, args.name, args.gender, args.age,
                                       args.description):
            print(line)
    elif args.action == "dismiss":
        candidates.dismiss(series, args.rest[0])
    elif args.action == "lock-voices":
        print("\n".join(lock_voices(series)) or "  all voices already locked")
