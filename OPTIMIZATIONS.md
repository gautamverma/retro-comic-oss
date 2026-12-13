# Cost optimizations

This file lists ways to make each video cheaper. Most of them are work that an agent can do or
automate. It is written from the view of a motion-comic animator: spend money and human time
only where the audience notices the result.

Each item has a tag:
- **[MEASURED]:** a count from the 4-page test comic.
- **[CALCULATED]:** arithmetic on measured counts and the public prices below.
- **[ESTIMATED]:** a judgment that has not been tested. Measure it before you rely on it.

Prices were read on the public pages listed in "Sources". Prices change, so check them before
you decide.

## 1. Where the money goes today

Test comic: 4 pages, 23 panels, 37 spoken lines, 1,964 spoken characters and 3 min 0 s of video.

| Item | Quantity | Cost per comic | Share of the paid calls |
|---|---|---|---|
| Claude Sonnet 5.5, page layout | 4 calls, about 1,650 input and 200 output tokens each | about $0.02 | 7% |
| Claude Sonnet 5.5, panel script | 23 calls, about 1,500 input and 500 output tokens each | about $0.20 | 70% |
| Polly generative voices | 1,964 characters [MEASURED] at $30 per 1M | $0.06 | 21% |
| Titan image embeddings | about 40 crops, each embedded once | under $0.01 | under 2% |
| Render | 186 s of CPU [MEASURED] | your own machine | n/a |
| **Paid calls, total** | | **about $0.30** | 100% |
| Human review | 20-40 min | the largest cost | n/a |

Facts that drive the choices below:

1. **Output tokens cost 5 times more than input tokens.** Sonnet 5.5 is $2 per 1M input and $10
   per 1M output on global routing. The US regional profile adds 10% ($2.20 and $11). Of the
   about $0.23 Claude cost, output is about $0.135 and input about $0.09 [CALCULATED].
2. **The panel script stage is 70% of the paid cost.** Any saving there counts most.
3. **Human review costs much more than the AWS calls.** At any hourly rate above about $1, 25
   minutes of review costs more than the $0.30 of calls. A plan that cuts review time is worth
   more than a plan that cuts the API bill to zero.
4. **The 2x upscale makes each panel image about 4 times more expensive.** Claude counts one
   visual token for each 28x28 pixel block, `ceil(w/28) * ceil(h/28)`. Sonnet 5.5 is on the
   high-resolution tier (up to 2,576 px and 4,784 visual tokens), so it does not shrink a 2x
   panel. The 23 panels average 245 visual tokens at 1x and 954 at 2x [CALCULATED from the
   measured panel sizes]. An upscale adds no new detail to the scan. It only makes the text
   larger.

## 2. The highest-value step: a gold set and an evaluation harness

Build this first. Most other items change model accuracy, and you cannot accept that change
without a measurement.

- **What:** each dialogue file with `"reviewed": true` is a human-checked answer key. An agent
  collects these files into a gold set: the panel image and its correct speakers, text, panel
  type and sound effect.
- **Harness:** one command runs a candidate model or prompt on the gold set and reports these
  values:
  - speaker accuracy
  - character error rate (CER) of the Hindi text
  - panel-type accuracy
  - bubble-order accuracy
  - cost per panel
  - the share of lines that the pipeline flags for review
- **Cost:** one run of the gold set per candidate. With 23 panels that is under $0.25 on Sonnet
  and under $0.02 on Haiku [CALCULATED].
- **Agent role:** the agent runs the harness after each change and keeps a table of results. It
  rejects a change that lowers accuracy below a limit that you set, for example speaker
  accuracy 95% or more and CER 3% or less.
- **Conflict:** the gold set comes from the same comics that the prompts were tuned on, so the
  results are optimistic. Keep a few reviewed issues out of all tuning and use them only to
  test.

## 3. Model cost (Claude)

### 3.1 Use a cheaper model for the panel script

| Model (global routing) | Input per 1M | Output per 1M | Claude cost per comic [CALCULATED] | Change |
|---|---|---|---|---|
| Sonnet 5.5 (current) | $2.00 | $10.00 | about $0.21 | baseline |
| Haiku 5.5 | $0.10 | $0.50 | about $0.01 | -95% |
| Opus 5.5 | $4.00 | $20.00 | about $0.41 | +100% |

- **Why it can work:** the task is narrow: read printed Devanagari, follow a bubble tail and pick
  a name from a short list. A small model may do this well.
- **Risk:** small models make more errors on reading order, on bubble tails and on Hindi words
  with matras and conjuncts. Each error adds review time. If Haiku adds 5 minutes of review per
  comic, it costs more than it saves.
- **Decision:** run both models on the gold set (section 2). Use Haiku only if its accuracy is
  inside your limit.

### 3.2 Route each panel to a model by difficulty (cascade)

- **What:** Haiku reads every panel first. The agent sends a panel to Sonnet only when one of
  these is true:
  - Haiku's JSON is invalid.
  - A speaker is not in the panel.
  - A character says their own name.
  - The text fails the Hindi word check (section 5.4).
  - Two Haiku runs disagree.
- **Saving:** if 20% of panels go to Sonnet, the Claude cost is about $0.05 per comic, which is
  -75% [CALCULATED: 0.8 x $0.01 + 0.2 x $0.21, plus the Haiku pass on those panels].
- **Conflict with 3.1:** a cascade costs more than Haiku alone but has fewer errors. It costs
  less than Sonnet alone but has more code and two prompts to keep in step. Use the cascade
  when Haiku is close to your accuracy limit but not inside it.

### 3.3 Send panels at 1x or 1.5x, not 2x

- **Saving:** at 1x, the image input per comic falls from about 21,900 to about 5,600 visual
  tokens. That saves about $0.03 per comic on Sonnet (about 15% of the Claude cost)
  [CALCULATED].
- **Risk:** the scan panels are about 450 x 400 px [MEASURED], and the bubble text is small.
  At 1x the model can misread more letters. The 2x upscale was chosen to make the text clear.
- **Middle options:**
  1. Send the panel at 1x, plus a 2x crop of each bubble area only.
  2. Send at 1.5x (about 540 tokens per panel).
- **Decision:** measure the CER at 1x, 1.5x and 2x on the gold set. Keep the lowest scale that
  stays inside the limit. The renderer can still use the 2x image. Only the copy sent to the
  model changes.

### 3.4 Read a whole page in one call, not one call per panel

- **What:** send the full page at the highest size that fits the 4,784-token limit (about
  1,900 x 2,500 px). Ask for the panel boxes and all the panel script data in one reply.
- **Saving:** the call count falls from 27 to 4 per comic. The prompt and the character list are
  sent 4 times, not 27 times. Input falls from about 41,000 to about 21,500 tokens. That is
  about -48% of input, or about $0.04 per comic on Sonnet [CALCULATED]. The output does not
  change, because the content is the same.
- **Risks:**
  - The long reply has more chances to fail as JSON.
  - Head-box and bubble coordinates are less exact on a full page than on a cropped panel.
  - The camera needs exact head boxes, so an error moves the camera to the wrong place.
  - One bad page reply costs a re-run of the whole page.
- **Conflict with 3.3 and 3.2:** a page call cannot route single panels to different models. It
  also cannot use a different image scale for each panel.
- **Middle option:** keep the page call for the layout. Send 2 or 3 adjacent panels in one call
  as separate images. This reduces the repeated prompt and keeps each panel crisp.

### 3.5 Make the reply shorter

Output is 5 times the input price and about 60% of the Claude bill, so a shorter reply has the
most effect for each token.

- Use short keys (`t` for text, `s` for speaker) and no indentation in the reply.
- Remove the fields that the pipeline does not use. Have the agent search the code for each key
  that the renderer and the checks read. Remove every other key from the prompt.
  - Example: if the `action` sentence is used only on the review page, make it optional or
    remove it.
- Return boxes as 4 integers on a grid of 4 px. This shortens long numbers and does not change
  the camera visibly.
- Use structured output (a JSON schema) so the model does not write text around the JSON. This
  also prevents failed parses, and each failed parse costs a full re-run.
- **Saving:** 30-40% of output tokens [ESTIMATED], which is about $0.04-0.05 per comic on
  Sonnet.
- **Risk:** short keys are harder for the model to fill correctly. Test them on the gold set.

### 3.6 Batch inference (50% off)

- **What:** Bedrock batch inference charges half price for input and output tokens. You put the
  requests in a JSONL file in S3, start a job and read the results from S3.
- **Limits:**
  - A job needs at least 100 records. One comic has about 27, so the agent must collect about 4
    comics into one job. The `series run` command already processes many issues, so it can
    group them.
  - Results arrive in minutes to hours, not seconds.
  - You need an S3 bucket and an IAM service role.
- **Saving:** about $0.11 per comic on Sonnet. On Haiku the saving is under $0.01 [CALCULATED].
- **Conflict with 3.7:** Bedrock does not support prompt caching in batch jobs. You get either
  the batch discount or the cache discount on a call, not both.
- **Conflict with 3.1:** after a move to Haiku, the batch saving is less than one cent. The S3
  bucket and the role are then not worth the extra setup. Batch is worth it when you stay on
  Sonnet or a larger model.

### 3.7 Prompt caching

- **What:** mark the fixed part of the prompt (the instructions and the character list) as
  cached. On Sonnet 5.5 a cache read costs 0.05 x the input price and a 5-minute cache write
  costs 1.25 x.
- **Requirements:**
  - The cached prefix must be at least 512 tokens on Sonnet 5.5 and Haiku 5.5.
  - The prefix must be the same in every call, so the fixed text must come before the image.
- **Saving:** small today. The current prompt and character list are about 500 tokens, so the
  saving is at most about $0.02 per comic [CALCULATED]. The saving grows when the character list
  grows over a series.
- **Conflicts:**
  - The Claude documentation says that Claude works best when the image comes before the text.
    Caching needs the fixed text first. Test both orders on the gold set.
  - The 1 request per second limit keeps the calls inside the 5-minute cache life, so this is
    not a problem.
  - Caching does not work in batch jobs (see 3.6).

### 3.8 Use the page call to skip empty panels

- **What:** the page layout call can also return a flag for each panel: "no bubbles" or
  "establishing". A panel without text does not need a full script call. Send it to a short call
  that returns only the panel type and the sound effect.
- **Saving:** in proportion to the share of panels without text. This share was not counted on
  the test comic [ESTIMATED].
- **Risk:** small sound words (sfx) inside the art can be missed.

### 3.9 Use OpenCV first for the panel layout

- **What:** many retro pages have clean white gutters. A deterministic method finds the gutters
  with a projection profile: count dark pixels in each row and column. The model is called only
  when the result is uncertain, for example with non-rectangular panels or art over the
  borders.
- **Saving:** at most about $0.02 per comic (all the page calls).
- **Conflict:** OpenCV contours alone failed on the test comic (merged and split panels, see
  `APPROACHES.md`). The model call is also where the title art is found. This item is low
  value and has a known risk. Do it last, if at all.

## 4. Voice cost (Polly)

Polly is about $0.06 per comic, or about 21% of the paid calls.

| Option | Price per 1M characters | Per comic [CALCULATED] | What you lose |
|---|---|---|---|
| Generative (current: Arjun, Kiara, Kajal) | $30 | $0.059 | n/a |
| Generative, inside the free tier | $0 for the first 100,000 characters each month, first 12 months of an account | $0 for up to about 50 comics a month | Applies only to new accounts |
| Neural (Kajal only) | $16 | $0.031 if all lines used it | There is no neural male Hindi voice |
| Standard (Aditi only) | $4 | $0.008 | Flat, older sound; female only |
| Open-source Hindi TTS on your own machine | $0 per call | compute time only | Setup, licence checks, quality to test |

### 4.1 Do not mix engines to save money

Female lines on neural Kajal would save about 47% on those lines. But the same character then
sounds different from the generative voices around her. An animator keeps one voice texture
across a cast. Mixed engines sound like two different productions. Use this only if a series
has no generative voices at all.

### 4.2 Cache audio for the whole series, not one issue

- **What:** audio files are now cached per issue, by voice, engine and text. Recurring lines
  repeat across issues: catchphrases, the narrator's opening line and the series title. A series
  cache keyed by (voice, engine, pronunciation-rule version, text) synthesizes each line once.
- **Saving:** small for each issue. It grows with the number of repeated lines in a series
  [ESTIMATED].
- **Also:**
  - Do not create a new voice sample in the `cast` stage for a character whose voice is already
    locked.
  - Do not send `sfx` bubbles or pure exclamations to TTS when the code makes a sound for them.

### 4.3 Open-source Hindi TTS (no per-call fee)

Candidates:
- **AI4Bharat Indic Parler-TTS.** The voice is set by a text description of its pitch, rate and
  expression. It has 69 voices across its languages, and Hindi is supported.
- **AI4Bharat IndicF5.** It copies a voice from a reference recording, and Hindi is supported.
- **AI4Bharat Indic-Speak.** Its model card recommends it over the two models above. The card
  was not readable for this check (HTTP 401).

Before you change the voice engine:
- **Licence:** each model page has its own terms. Indic Parler-TTS needs you to accept
  conditions on Hugging Face. IndicF5 allows voice cloning only with the speaker's explicit
  permission.
- **Compute:** these models run much faster on a GPU. On a CPU, 37 lines can take longer than
  the whole render does now [ESTIMATED]. If you pay for a GPU by the hour, compare that cost with
  $0.06 per comic.
- **Benefit beyond cost:** Polly has one male Hindi voice, so all male characters differ only by
  pitch. A description-based model can give each male character his own voice. This can improve
  the quality more than it reduces the cost.
- **Conflict with voice locking:** a locked series voice must sound the same in issue 1 and
  issue 120. A local model with fixed weights and a fixed seed is stable. The Polly
  documentation says that updates to the generative model can cause slight changes in the voices
  over time. If you stay on Polly, keep the WAV files of each issue, so a later re-render does
  not change an old issue's voices.

### 4.4 Polly voice cloning (preview)

Polly can make a custom generative voice from recordings of a consenting speaker. Creating the
voice is free, and synthesis is billed at the generative rate. This does not reduce cost. It
solves the "one male voice" problem with no new vendor. It is in preview and needs access from
AWS. You must have the consent of each speaker.

## 5. Human review time (the largest cost)

Review is 20-40 minutes for 4-5 pages. These items let the reviewer check only the doubtful
lines. Each check runs in code or in a cheap call, and each one marks lines **CHECK**.

### 5.1 Review only the flagged lines

- **What:** after the gold set shows that unflagged lines are, for example, 99% correct, the
  review page shows the flagged lines first. Unflagged lines are folded away.
- **Saving:** review time falls in proportion to the share of flagged lines. If 25% of lines are
  flagged, review can fall from 25 to about 8 minutes [ESTIMATED].
- **Conflict:** some errors will reach the video. An animator accepts this only for errors that
  a viewer is unlikely to notice. A wrong speaker is noticed; a missing matra in one word is
  often not.
- **Decision:** set the limits for each error type separately. Always review lines with speaker
  doubt.

### 5.2 Detect the bubble tail in code

- **What:** find the tail point of each bubble with OpenCV (the sharpest point of the bubble
  outline). The nearest head box is the speaker found by geometry. Flag the line when the
  geometry and the model disagree.
- **Cost:** $0. Most wrong-speaker errors come from the tail, so this check targets the most
  common error type.
- **Risk:** tails that cross other art, and bubbles that join each other, give false flags.

### 5.3 Second reading by an independent OCR

- **What:** read each bubble crop again with a different OCR engine, for example Surya or
  Tesseract with Hindi data. Flag the line when the two readings differ by more than a few
  letters.
- **Cost:** $0 per call if the engine runs locally. Surya model weights have their own licence
  terms; check them before use.
- **Conflict:** a weaker OCR causes many false flags on stylized lettering. A second Haiku
  reading costs about $0.005 per comic [CALCULATED], may agree with the first reading more
  often, and also repeats the same blind spots.

### 5.4 Hindi word check

Check each word against a Hindi word list, for example a Hunspell `hi_IN` dictionary plus the
series names. Flag lines with unknown words. This costs $0 and catches misread matras. Add the
names from the series registry to the word list, so names are not flagged.

### 5.5 Learn from each correction

- **What:** the agent compares each reviewed file with the model's first reply. It records the
  error types and adds the frequent fixes to the series data:
  - Respellings go to `pronunciation.txt`.
  - Name variants go to `names` in the registry.
  - Hard cases become one or two short examples in the prompt.
- **Effect:** the error rate falls over a series, so review time falls with each issue.
- **Conflict:** examples in the prompt add input tokens to every call. Add only the examples
  that fix frequent errors. Prompt caching (3.7) reduces the cost of a longer fixed prompt.

### 5.6 A faster review page

- Play each line's audio next to its text.
- Accept a page with one key press.
- Edit text in place, and save the dialogue file from the page.

These do not change any API cost. The time that they save is spent on every line of every
issue.

## 6. Render and compute

The render uses about 186 s of CPU for 3 min of video [MEASURED]. On your own machine this is
free. On a paid cloud machine it is a small cost. On a large series it decides how long a run
takes.

### 6.1 Render each panel as its own clip

- **What:** render each panel and its audio to a separate clip, cached by a hash of its inputs.
  Join the clips with ffmpeg. A transition is rendered only at the joins.
- **Saving:** a fix to one line re-renders one panel, not the whole video. This is the same rule
  that the stages already use for model calls: cache by input.

### 6.2 Draw a held frame once

Many frames are holds: the camera is still while a line plays. An animator times holds on an
exposure sheet and does not draw a hold again. In code, draw the frame once and repeat it. Only
camera moves and shakes need a new frame each time.

### 6.3 Output resolution

| Option | Effect on compute | Effect on the result |
|---|---|---|
| 1080p (current) | baseline | Panels of about 450 px are enlarged about 2.5 times, so 1080p adds little real detail |
| 720p | about 2.25 times fewer pixels for each frame | Most viewers on phones see no difference; some platforms rank HD content higher |
| 1080p with an AI upscaler (for example Real-ESRGAN, anime model) | more compute | Sharper lines, but some upscalers smooth the printed halftone texture |

**Conflict:** a lower resolution saves compute but can cost views. Use 720p for review drafts
and 1080p for the final render.

### 6.4 Encoder settings

The current settings are x264 `preset=medium` at 6 Mbit/s.
- `preset=faster` saves encode time.
- `-crf 20` with `-tune animation` gives a file size that follows the content, and flat art
  compresses well with it.

These are not measured here. Test them on one video and compare the encode time, the file size
and the image by eye.

### 6.5 Frame rate

Keep 24 fps for camera moves, because moves at 12 fps look jerky. You can update the shake on
twos (every second frame), which is the classic look of limited animation, and keep the camera
on ones. Do not lower the frame rate of the whole video to save compute.

## 7. Animator's view: spend where the audience looks

These rules come from limited animation and rostrum-camera work. They decide which of the items
above to do first.

1. **The camera does the acting.** On a rostrum camera, a push-in, a pan to the speaker and a
   held frame tell the story at almost no cost. The pipeline already does this. Do not pay for
   generated motion (image-to-video, puppets) on every panel. `APPROACHES.md` shows that these
   methods lowered the quality on flat-color art and cost much more.
2. **Timing is free and the audience feels it most.**
   - Hold a panel for its reading time plus a short beat.
   - Start the camera move before the line starts (anticipation).
   - End the move before the line ends (settle).
   - Let a pause land before a shake.

   These are timing values in code. They cost nothing for each video.
3. **Voice is what the audience notices most after timing.** Spend on voice distinctness
   (section 4.3 or 4.4) before you spend on resolution or motion.
4. **Build a series library once and reuse it.** Render these once for each series and reuse
   them in every issue:
   - an opening bumper with the series logo
   - an end card
   - a title-card template
   - an SFX set
   - 2 or 3 music beds for each mood

   Traditional studios have always worked this way, with stock shots and reused cycles.
5. **Make every change cheap.** Cache by input at every stage, render clips for each panel, and
   keep the reviewed files as the source of truth. A fix in issue 12 must not cost a full
   re-run.
6. **Add motion only to the panels where it pays.** If you test generated motion later
   (approach F in `APPROACHES.md`), use it only on the 1 or 2 key action panels of an issue,
   chosen by the agent from the `panel_type` field. Do not use it on every panel.

## 8. How to use an agent without adding cost

The agent must not cost more than it saves. The pipeline costs about $0.30 per comic. A
general agent that reads logs and code at each step can use more tokens than that in one
session.

| Agent task | When it runs | Why |
|---|---|---|
| Run the gold-set harness and accept or reject a change (section 2) | After each prompt or model change | Protects accuracy at a low cost |
| Group issues into batch jobs of 100 records or more (3.6) | Once for each series run | Needs planning across issues |
| Route panels to Haiku or Sonnet (3.2) | Each panel, as code rules | Write the rules as code; no agent call for each panel |
| Learn from corrections (5.5) | Once after each reviewed issue | One short session for each issue |
| Check the rendered video | Once for each video, on sampled frames and audio | Finds clipped bubbles, silence and loud peaks before a person watches |
| Keep a cost record | Every run, as code | Read token counts from each reply; write one line for each call |

Rules:
- Put repeated work in deterministic code. Use the agent for decisions: accept or reject a
  change, read a failed run, plan a batch.
- Log `usage` from each model reply (input, output, cache read, cache write) to a cost file. The
  agent reads totals, not raw logs.
- Set a budget for each series run. Stop the run when the budget is used.
- Use a small model for the agent's routine tasks and a large one only for a hard failure.

**Conflict:** an agent that runs every step has the most flexibility and the highest cost. An
agent that only maintains the code has the lowest cost and needs a person for odd cases. For
this pipeline, the lowest-cost choice is the second, with the agent at the decision points
listed in the table.

## 9. Order of work

| Order | Item | Saving per comic | Risk | Effort |
|---|---|---|---|---|
| 1 | Gold set and harness (2) | enables the others | none | low |
| 2 | Cost record from `usage` fields (8) | makes savings measurable | none | low |
| 3 | Shorter reply (3.5) | about $0.04-0.05 [ESTIMATED] | low | low |
| 4 | Haiku, or a Haiku-to-Sonnet cascade (3.1, 3.2) | $0.16-0.20 [CALCULATED] | accuracy, measure first | medium |
| 5 | Review only flagged lines, with the tail, OCR and word checks (5.1-5.4) | 10-20 min of review [ESTIMATED] | errors in the video | medium |
| 6 | Learn from corrections (5.5) | falling review time over a series | longer prompt | low |
| 7 | Panel image scale (3.3) | about $0.03 on Sonnet [CALCULATED] | misread text | low |
| 8 | Series audio cache and no repeat samples (4.2) | under $0.01 [ESTIMATED] | none | low |
| 9 | Clips for each panel and held frames (6.1, 6.2) | compute and re-run time | low | medium |
| 10 | Batch inference (3.6) | about $0.11 on Sonnet, under $0.01 on Haiku [CALCULATED] | delay, S3 setup | medium |
| 11 | Open-source TTS (4.3) | $0.06, plus distinct male voices | licence, compute, quality | high |
| 12 | Page or multi-panel calls (3.4), OpenCV layout (3.9) | about $0.02-0.04 [CALCULATED] | coordinate errors | medium |

**Expected floor** if items 3, 4 and 8 pass the gold set: Claude about $0.01-0.05 and Polly
about $0.06, so about $0.07-0.11 per comic, which is -63% to -77% [CALCULATED]. With the Polly
free tier or a local TTS, the paid calls fall to about $0.01-0.05 per comic. After that, review
time is the only large cost left, and section 5 targets it.

## 10. What was not verified

- Bedrock prices for Claude 5.5 models: taken from Anthropic's pricing page (global price, and
  a 10% premium on regional endpoints). The Amazon Bedrock pricing page did not render for this
  check. Confirm the prices there.
- Haiku 5.5 accuracy on this task: not tested.
- Output token savings from short keys: estimated, not measured.
- Review time savings: estimated, not measured.
- Speed and quality of the open-source TTS models on CPU: not tested.
- Encoder and resolution savings: not measured on this pipeline.

## Sources

- [Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing): model prices, cache multipliers, batch discount, 10% regional premium.
- [Claude vision](https://platform.claude.com/docs/en/build-with-claude/vision) and [Coordinates and bounding boxes](https://platform.claude.com/docs/en/build-with-claude/vision-coordinates): visual token formula, resolution tiers, image-before-text guidance.
- [Amazon Bedrock prompt caching](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html): 512-token minimum for Claude 5.5 models, TTL, no caching in batch.
- [Amazon Bedrock batch inference](https://docs.aws.amazon.com/bedrock/latest/userguide/batch-inference.html), [input format](https://docs.aws.amazon.com/bedrock/latest/userguide/batch-inference-data.html) and [quotas](https://docs.aws.amazon.com/general/latest/gr/bedrock.html): S3 input, 100-record minimum.
- [Amazon Polly pricing](https://aws.amazon.com/polly/pricing/): engine prices and free tier.
- [Amazon Polly voices](https://docs.aws.amazon.com/polly/latest/dg/available-voices.html), [generative voices](https://docs.aws.amazon.com/polly/latest/dg/generative-voices.html) and [voice cloning](https://docs.aws.amazon.com/polly/latest/dg/custom-voices.html): Hindi voices by engine, model-update note, cloning preview.
- [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts) and [IndicF5](https://huggingface.co/ai4bharat/IndicF5): open Hindi TTS models and their terms.
- [Surya](https://github.com/datalab-to/surya): open OCR with layout and reading order; code Apache 2.0, model weights under a separate licence.
