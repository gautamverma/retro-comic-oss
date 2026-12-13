# retro-comic

Turn scanned retro Hindi comic pages into a 1080p motion-comic video.

The printed art stays exactly as drawn. The video adds movement with camera work,
one Hindi voice per character, sound effects and background music. A short human
review of the script is the only manual step.

What was tried before this design, and why it was dropped, is in [APPROACHES.md](APPROACHES.md).
Ways to make each video cheaper are in [OPTIMIZATIONS.md](OPTIMIZATIONS.md).

## How it works

```
pages/*.jpeg ──▶ 1. panels ──▶ 2. script ──▶ (human review) ──▶ cast ──▶ 3. render ──▶ <issue>.mp4
                 vision model    vision model                     voice     camera, voices,
                 reads layout;   reads each panel:                samples   SFX, music,
                 OpenCV snaps    speakers, Hindi                            transitions
                 to borders      text, panel type
```

| Stage | Module | What it does | Output |
|---|---|---|---|
| panels | `retro_comic/panels.py` | Claude on Amazon Bedrock gives the panel boxes, reading order and title art for each page. OpenCV snaps each edge to the black border and crops inside it. | `work/<issue>/panels/` and a `*_panels_debug.jpg` per page |
| script | `retro_comic/script.py` | Claude reads each panel at 2x: characters, head positions, bubbles in reading order with the speaker (from the bubble tail) and the Hindi text, panel type, sound effect. | `comics/<issue>/dialogues/page_XX.json`, `output/<issue>/script_review.html` |
| cast | `retro_comic/cast.py` | Uses each character's locked voice, or picks one from `gender` and `age`, and writes one sample line per character. | `output/<issue>/voices/*.wav` |
| render | `retro_comic/render.py` | Builds the video (see below). | `output/<issue>/<issue>.mp4` and a report |

The render stage:
- **Title card:** the printed title art, read by the narrator.
- **Voices:** one Amazon Polly `hi-IN` voice per character.
- **Camera:** eases toward the head of each speaker; never lets a speech bubble leave the frame.
- **Action panels:** a short screen shake and a sound effect generated in code (hit, whoosh, crash, footsteps, horse).
- **Music:** a drone with plucked notes on the Bhupali scale, generated in code, quieter under speech.
- **Transitions:** a crossfade between panels and a fade through black between pages.

Every stage caches its output under `work/<issue>/`. A second run makes no model call
unless an input changed, for example an edited dialogue line.

## Requirements

- Python 3.11.
- An AWS account of your own with access to Amazon Bedrock (Claude vision model and
  Titan Multimodal Embeddings) and Amazon Polly. You pay for the calls in your account.
- AWS credentials in the standard credential chain (environment variables, `~/.aws/credentials`
  or an SSO profile). The code reads no keys of its own and has no `.env` file.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

MoviePy uses the ffmpeg binary that `imageio-ffmpeg` installs, so no system ffmpeg is needed.

Settings (environment variables, all optional):

| Variable | Default | Meaning |
|---|---|---|
| `BEDROCK_REGION` | `us-west-2` | Region for Claude and Titan calls |
| `POLLY_REGION` | `us-east-1` | Region for Polly |
| `VISION_MODEL` | `us.anthropic.claude-sonnet-5-5` | Bedrock model or inference profile id for the vision calls |
| `EMBED_MODEL` | `amazon.titan-embed-image-v1` | Bedrock image embedding model |
| `BEDROCK_MIN_GAP_S` | `1` | Minimum seconds between Bedrock calls (shared by all processes on the host) |

## Make videos for a series

All issues of one series share one character registry, `assets/series/<series>/registry.json`.
Each issue is one folder under `comics/`. An example series and issue are included.

1. Describe the recurring characters in `assets/series/<series>/registry.json` (see "Characters and voices").
2. Create an issue folder, named so that folders sort by date:
   ```bash
   .venv/bin/python -m retro_comic new 2000_01_<story>
   ```
3. Put the story pages in `comics/2000_01_<story>/pages/` in reading order (`page_01.jpeg`, ...). Set `series`, `issue` (`YYYY-MM`, sets the order) and `title` in its `comic.json`. A character that appears only in this issue can go in a `cast` block.
4. Run the series. It processes every issue in order and stops each one at the review step:
   ```bash
   .venv/bin/python -m retro_comic series <series> run
   ```
5. Open `output/<issue>/script_review.html`. Look first at lines marked **CHECK**. Fix lines in `comics/<issue>/dialogues/page_XX.json` and set `"reviewed": true` in each file.
6. Run the series again. Reviewed issues get their voice samples and video in `output/<issue>/`.
7. When a new character appears in 2 or more issues, `output/series/<series>/candidates.html` lists it with its crops and the command to promote or dismiss it:
   ```bash
   .venv/bin/python -m retro_comic series <series> promote cand_004 --id inspector --name '<Hindi name>' --gender male --age adult --description 'Police inspector, green cap and uniform'
   .venv/bin/python -m retro_comic series <series> dismiss cand_005
   ```

Other commands:
- `series <series> status`: one line per issue and the candidates waiting for a decision.
- `series <series> add-ref <character> <issue> <panel name> <index>`: add a head crop to a character's reference images.
- `series <series> lock-voices`: fix a voice for every confirmed character.
- `run <issue> --stage panels|script|cast|render`: one stage of one issue.
- `say <issue> <character> "<Hindi text>"`: hear one line with that character's voice.

## Characters and voices

| Field | Required | Values | Used for |
|---|---|---|---|
| `description` | Yes | How the character looks | Claude uses it to name the character in each panel |
| `gender` | Yes | `male`, `female` | Voice choice; also sent to Claude |
| `age` | Yes | `child`, `young`, `adult`, `old` | Voice choice; also sent to Claude |
| `names` | No | Hindi names and aliases as printed | Sent to Claude; used by the dialogue checks |
| `status` | Yes | `core`, `recurring`, `candidate` | Only core and recurring characters are sent to Claude and get a locked voice |
| `voice` | Set once | `[Polly voice, engine, pitch factor]` | Locked by the series run; never changed afterwards |

The run stops before any AWS call if `gender` or `age` is missing.

Voice for a character without a locked voice (`VOICE_TABLE` in `retro_comic/cast.py`):

| | child | young | adult | old |
|---|---|---|---|---|
| male | Arjun x1.22 | Arjun x1.10 | Arjun x1.00 | Arjun x0.86 |
| female | Kiara x1.14 | Kiara x1.04 | Kajal x1.00 | Kajal x0.92 |

Characters in the same group get different pitch steps when their voices are locked.

## Fixing pronunciation

Add respelling rules to `assets/series/<series>/pronunciation.txt` (every issue) or
`comics/<issue>/pronunciation.txt` (one issue), one per line:

```
बॉंड = बॉन्ड
```

Check a line with `say` before you render. Rules match whole words only, and only the audio changes.

## How characters are identified

1. Claude gets the panel and the confirmed characters. It names each character and finds the speaker of each bubble by its tail. Others get `other_<label>` with the gender and age Claude reads.
2. Each named character's head crop is compared with that character's reference images (Titan embeddings). Doubtful matches are marked **CHECK** on the review page.
3. The text is checked: a speaker who says their own name, or a speaker not found in the panel, is marked **CHECK**.
4. Unknown characters are grouped across issues by one Claude call per issue (it handles disguises).

On a 39-crop test comic, Claude named 39 of 39 correctly and the embeddings matched 36 of 39,
so the embeddings are a cross-check, not the decision.

## Cost

Measured on a 4-page, 23-panel test comic: about USD 0.30 in model calls (Claude about
USD 0.23, Polly about USD 0.06, embeddings under USD 0.01), about 5 minutes of machine time
on a CPU-only host. Prices change; check the Amazon Bedrock and Amazon Polly price pages.

## Layout

```
retro_comic/            pipeline code
assets/series/<name>/   registry.json, pronunciation.txt; refs/, candidates.json, manifest.json are created by runs
comics/<issue>/         comic.json, pages/ (not in git), dialogues/
work/, output/          caches and results (not in git)
```

## Known limits

- Claude sometimes picks the wrong speaker or misreads a word. Keep the review step.
- Only the camera moves; characters do not.
- Polly has one male Hindi voice, so male characters differ only by pitch.

## Copyright

Do not commit page scans, crops or transcribed dialogue of comics you do not own the rights to.
The `.gitignore` keeps `pages/` and `refs/` out of git.
