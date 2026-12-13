"""Unknown characters across a series.

After each issue's script stage, its unknown head crops are added to the candidate store.
One Claude call per issue sees one representative crop of every existing candidate group
plus the new crops, and puts each new crop in an existing group or a new one.

A group with crops from 2 or more issues is offered once for promotion in
output/series/<name>/candidates.html. The reviewer then promotes it (name, gender, age; it becomes
a recurring character with a locked voice and its crops become references) or dismisses it.

Files:
  assets/series/<name>/candidates.json       groups and decisions (git-tracked)
  assets/series/<name>/refs/_candidates/      crops (not in git)
"""
import base64
import html
import io
import json
import shutil

from PIL import Image, ImageDraw

from retro_comic.common import claude_vision_json, png_bytes

THUMB = 200
MAX_PER_CALL = 24  # crops per Claude sheet

PROMPT = """The sheet shows head crops of minor characters from a Hindi comic series, numbered #0 to #{last}.
#0 to #{known_last} are already grouped; their group ids are printed under them.
#{first_new} to #{last} are new crops from issue {issue}.
A person can appear in a disguise or from a different angle. Put each NEW crop in the group of
the same person, or in a new group. Return JSON only:
{{"assign": [{{"crop": {first_new}, "group": "<existing group id or new_1, new_2, ...>"}}],
  "new_groups": [{{"id": "new_1", "label": "short description", "gender": "male" | "female",
                   "age": "child" | "young" | "adult" | "old"}}]}}"""


def _store_path(series):
    return series.dir / "candidates.json"


def load(series):
    p = _store_path(series)
    return json.loads(p.read_text()) if p.exists() else {"groups": [], "issues_done": []}


def save(series, store):
    _store_path(series).write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n")


def _crop_dir(series):
    return series.refs / "_candidates"


def _sheet(images, labels):
    sheet = Image.new("RGB", (len(images) * THUMB, THUMB + 40), "white")
    dr = ImageDraw.Draw(sheet)
    for n, (im, lab) in enumerate(zip(images, labels)):
        c = im.convert("RGB").copy()
        c.thumbnail((THUMB - 10, THUMB - 10))
        sheet.paste(c, (n * THUMB + 5, 5))
        dr.text((n * THUMB + 8, THUMB + 6), f"#{n} {lab}", fill="black")
    return sheet


def add_issue(series, issue, unknown):
    """Save and group this issue's unknown crops. Idempotent per issue."""
    store = load(series)
    if issue in store["issues_done"]:
        return store
    cdir = _crop_dir(series)
    cdir.mkdir(parents=True, exist_ok=True)
    new = []
    for k, u in enumerate(unknown):
        f = cdir / f"{issue}_{u['panel']}_{k:02d}.png"
        u["crop"].save(f)
        new.append({"issue": issue, "panel": u["panel"], "label": u["label"], "file": f.name,
                    "gender": u.get("gender"), "age": u.get("age")})
    for start in range(0, len(new), MAX_PER_CALL):
        _group_batch(series, store, issue, new[start:start + MAX_PER_CALL])
    store["issues_done"].append(issue)
    save(series, store)
    return store


def _group_batch(series, store, issue, batch):
    groups = [g for g in store["groups"] if g["status"] != "dismissed"]
    reps = groups[: MAX_PER_CALL]
    if not groups:  # first batch ever: still let Claude group the new crops among themselves
        reps = []
    images = [Image.open(_crop_dir(series) / g["members"][0]["file"]) for g in reps]
    images += [Image.open(_crop_dir(series) / m["file"]) for m in batch]
    labels = [g["id"] for g in reps] + ["new"] * len(batch)
    first_new = len(reps)
    out = claude_vision_json(png_bytes(_sheet(images, labels)), PROMPT.format(
        last=len(images) - 1, known_last=max(first_new - 1, -1), first_new=first_new, issue=issue))
    by_id = {g["id"]: g for g in store["groups"]}
    created = {}
    for ng in out.get("new_groups", []):
        gid = f"cand_{len(store['groups']) + 1:03d}"
        g = {"id": gid, "label": ng.get("label", ""), "gender": ng.get("gender"), "age": ng.get("age"),
             "members": [], "status": "open"}
        store["groups"].append(g)
        by_id[gid] = g
        created[ng["id"]] = gid
    for a in out.get("assign", []):
        k = a["crop"] - first_new
        if not 0 <= k < len(batch):
            continue
        gid = created.get(a["group"], a["group"])
        if gid not in by_id:
            gid = _new_group(store, by_id, batch[k])
        by_id[gid]["members"].append(batch[k])
    assigned = {id(m) for g in store["groups"] for m in g["members"]}
    for m in batch:  # anything Claude skipped gets its own group, so nothing is lost
        if id(m) not in assigned:
            by_id[_new_group(store, by_id, m)]["members"].append(m)


def _new_group(store, by_id, member):
    gid = f"cand_{len(store['groups']) + 1:03d}"
    g = {"id": gid, "label": member["label"], "gender": member.get("gender"), "age": member.get("age"),
         "members": [], "status": "open"}
    store["groups"].append(g)
    by_id[gid] = g
    return gid


def offer(series):
    """Mark groups that span 2+ issues as offered (once) and write the promotion report."""
    store = load(series)
    newly = []
    for g in store["groups"]:
        issues = sorted({m["issue"] for m in g["members"]})
        if g["status"] == "open" and len(issues) >= 2:
            g["status"] = "offered"
            newly.append(g["id"])
    save(series, store)
    _report(series, store)
    return newly


def _b64(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((160, 160))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=75)
    return base64.b64encode(buf.getvalue()).decode()


def _report(series, store):
    rows = []
    for g in store["groups"]:
        if g["status"] != "offered":
            continue
        issues = sorted({m["issue"] for m in g["members"]})
        imgs = "".join(f"<img src='data:image/jpeg;base64,{_b64(_crop_dir(series) / m['file'])}'>"
                       for m in g["members"][:8])
        cmd = (f"python -m retro_comic series {series.name} promote {g['id']} --id &lt;id&gt; "
               f"--name '&lt;Hindi name&gt;' --gender {g.get('gender') or 'male'} --age {g.get('age') or 'adult'}")
        rows.append(f"<div class='g'><h3>{g['id']}: {html.escape(g['label'])}</h3>"
                    f"<p>{len(g['members'])} crops in issues {', '.join(issues)}. "
                    f"Claude reads: {g.get('gender')}, {g.get('age')}.</p>{imgs}"
                    f"<pre>{cmd}\npython -m retro_comic series {series.name} dismiss {g['id']}</pre></div>")
    doc = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Candidates: {series.name}</title>"
           "<style>body{font-family:Arial,sans-serif;max-width:1100px;margin:20px auto;color:#1d1d1f;background:#fff}"
           ".g{border-bottom:1px solid #ddd;padding:10px 0} img{height:120px;margin:3px;border:1px solid #ccc}"
           "pre{background:#f4f6f9;padding:6px}</style></head><body>"
           f"<h1>New recurring characters to confirm: {series.name}</h1>"
           + ("".join(rows) or "<p>No candidates waiting.</p>") + "</body></html>")
    series.out.mkdir(parents=True, exist_ok=True)
    (series.out / "candidates.html").write_text(doc)


def promote(series, gid, cid, name, gender, age, description=None):
    store = load(series)
    g = next((g for g in store["groups"] if g["id"] == gid), None)
    if g is None or g["status"] in ("dismissed",) or g["status"].startswith("promoted"):
        raise SystemExit(f"{gid} is not open or offered")
    chars = series.registry["characters"]
    if cid in chars:
        raise SystemExit(f"{cid} already exists in the registry")
    chars[cid] = {"names": [name], "description": description or g["label"], "display_name": name,
                  "gender": gender, "age": age, "status": "recurring",
                  "appearances": sorted({m["issue"] for m in g["members"]})}
    ref_dir = series.refs / cid
    ref_dir.mkdir(parents=True, exist_ok=True)
    for m in g["members"][:8]:
        shutil.copy(_crop_dir(series) / m["file"], ref_dir / m["file"])
    g["status"] = f"promoted:{cid}"
    save(series, store)
    series.save()
    from retro_comic.cast import lock_voices
    return lock_voices(series)


def dismiss(series, gid):
    store = load(series)
    for g in store["groups"]:
        if g["id"] == gid:
            g["status"] = "dismissed"
    save(series, store)
