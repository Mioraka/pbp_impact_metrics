---
name: anime-portraits
description: >-
  Create, edit, review, or convert NBA anime player portraits (including Style 1
  to Style 2 conversions) in this repository using Antigravity's built-in
  generate_image (Nano Banana) tool, Pillow QA previews, and the 512x512 WebP
  publishing pipeline. Activate whenever the user asks to generate, redesign,
  convert, review, or publish player headshots or anime portraits.
---

# NBA Anime Portraits (Antigravity / Nano Banana Workflow)

Use [assets/portraits/ANIME.md](../../../assets/portraits/ANIME.md) as the single
source of truth for art direction, Style 1 vs Style 2 rendering rules, player
identity cues, batch queues, and prompt structure. Do not duplicate or override
its art rules here. This skill maps that guide onto Antigravity's native tools
with a **low-token batch workflow**.

## 1. Inspect references in one call (`batch-inputs`)

1. Read [assets/portraits/index.csv](../../../assets/portraits/index.csv) to
   resolve numeric `nba_player_id` values and current `anime` paths. Never infer
   appearance from a filename or memory.
2. For a batch of 2–5 players, tile the Style 2 reference
   (`assets/portraits/references/expression-3.webp`) and all target players'
   current portraits into **one** contact sheet and inspect it with **one**
   `view_file` call (instead of 5+ separate image reads):

   ```sh
   python .agents/skills/anime-portraits/scripts/portrait_workflow.py batch-inputs \
     --player-ids <ID1> <ID2> <ID3> <ID4> \
     --out <artifact_dir>/scratch/batch_inputs.png
   ```

   For a single player or new Style 1 portrait, inspect only the needed anchor
   and player portrait with `view_file`.
3. For a multi-player batch, briefly plan distinct silhouettes and emotional
   beats per `ANIME.md`.

## 2. Generate candidates in one pass (`generate_image` / Nano Banana)

- Always pass `AspectRatio: "1:1"` and keep drafts in the artifact directory
  (never write unapproved candidates into `assets/portraits/anime/`).
- `generate_image` accepts up to **3 absolute paths** in `ImagePaths`:
  - **Style 1 → Style 2 conversion (default 1-pass flow):** pass **only**
    `.../assets/portraits/references/expression-3.webp` in `ImagePaths` and
    describe each player's identity cues, complexion, hair silhouette, team
    palette, accessories, jersey neckline, and expression in rich text. Passing
    the Style 1 portrait in `ImagePaths` causes pixel-tracing carryover and
    wastes a regeneration pass.
  - **New Style 1 / Style 2 portrait:** pass the primary style anchor
    (`expression-3.webp` for Style 2; `2544.png`, `201939.png`, `977.png`, or
    `1495.png` for Style 1) plus an optional hairstyle/expression sheet.
  - **Targeted revision on an already-generated draft:** pass **only** that
    player's draft image in `ImagePaths` and describe the exact tweak so only
    the changed player is regenerated.
- Keep all required `ANIME.md` constraints inside `Prompt`:
  - Both eyes open with readable pupils and irises (no winks/closed eyes).
  - Style 2 iris detail: layered iris with fine outer rim, deeper upper shadow,
    softly lit lower crescent, delicate radial strokes, one crisp main
    catchlight + 1–2 smaller glints matched in light direction, matte sketch
    everywhere else.
  - White square background, single thin continuous hot-pink circular border
    (`#FF0099` family, ~3–4 px at 512 px) fully visible near all four edges,
    hair inside the ring, shoulders/jersey ending cleanly at the inner lower
    arc, no text, watermarks, or extra borders.

## 3. Build one stacked QA review artifact (`batch-preview`)

Since the agent already sees each `generate_image` output directly, **do not**
burn extra image tokens calling `view_file` on separate per-player QA sheets
unless debugging a specific crop/ring defect. Instead, stack the whole batch
into one image and present it in a single user-facing markdown artifact
(`UserFacing: true`):

```sh
python .agents/skills/anime-portraits/scripts/portrait_workflow.py batch-preview \
  --items <ID1>=<cand1> <ID2>=<cand2> <ID3>=<cand3> <ID4>=<cand4> \
  --out <artifact_dir>/batch_qa.png
```

Create (or overwrite) `<artifact_dir>/portrait_previews.md` with
`ArtifactMetadata: { UserFacing: true, RequestFeedback: false }` embedding the
stacked `batch_qa.png` (and full-size candidates if helpful) so the user can
review every player at once and reply with consolidated approvals and revision
notes in **one turn** (e.g., `approve 185, 948; tweak 467: ...`).

Verify before presenting:
- Both eyes open, aligned, with readable expression.
- Style 2 catchlights crisp and pupils distinct; face genuinely redrawn (no
  Style 1 trace).
- Clean uninterrupted pink ring, natural neck width, accurate jersey/emblem, no
  stray text, duplicate earrings, or clipped hair.

Wait for explicit user approval before publishing any file into the repository.

## 4. Publish approved portraits

Publish **only** approved candidates as 512 × 512 WebP files in
`assets/portraits/anime/<NBA_ID>.webp`, leaving all existing PNGs unchanged:

```sh
python .agents/skills/anime-portraits/scripts/portrait_workflow.py publish \
  --player-id <NBA_ID> \
  --source /path/to/approved_draft.png
```

Add `--player-name "Player Name"` only when adding a brand-new player not yet in
`index.csv`. The script:
1. Verifies the image is square and resizes via Lanczos to 512 × 512 WebP
   (`quality=92, method=6`), or copies bytes directly if already a compliant
   512 × 512 WebP.
2. Computes lowercase SHA-256 and updates `assets/portraits/index.csv` (numeric
   ID order, preserving all real-portrait columns and unrelated rows).
3. Updates both markdown image and link paths in `assets/portraits/GALLERY.md`
   (preserving numeric ID order and 4-column layout).
4. Verifies the output with `nba_hub.portraits.load_portrait` at 48 px and
   120 px.

## 5. Final verification and context hygiene

After publishing a batch, run from the repository root:

```sh
python -m unittest discover -s tests -p test_portraits.py
git diff --check
git status --short
```

Keep unapproved drafts out of Git. Do not modify chart defaults or analytics.
After every 1–2 published batches, recommend starting a fresh chat (or running
`/compact`) so prior image history stops consuming context tokens.
