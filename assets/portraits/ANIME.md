# NBA anime headshots

Use this guide for the PBP Impact Stats collection. The goal is a recognizable adult female manga interpretation of an NBA player, readable both as a full-size portrait and as a small chart marker. Preserve the player's basketball personality through the eyes, hair silhouette and a franchise detail.

## Start here for every request

1. Read [index.csv](index.csv) at the target revision. Resolve the numeric NBA ID and inspect the player's actual PNG if present. Use [the gallery](GALLERY.md) to locate comparable designs. Never infer a player's appearance from a filename or an earlier draft.
2. For an exact copy, retrieve the approved PNG and verify its SHA-256 against the same revision of the index. For a same-style redesign, use the live player PNG as the first image input. For a new player, start with a style anchor. Attach the actual images to the generator, including a style anchor for a full redesign. Markdown links alone may leave the model without visual context.
3. Choose one primary style anchor and, if useful, one detail reference. View them first. Describe what each controls. For a small edit, use only the selected portrait to minimize drift. User-selected versions and explicit changes take priority.
4. Generate one square image per player. Inspect each full-size and at chart size. Present separate named previews. Commit only the selected versions. See [delivery](#delivery).
5. Style baseline for this guide is [6819cd4](https://github.com/Mioraka/pbp_impact_metrics/tree/6819cd4489815faf4de39fc6460a6d546c31501a/assets/portraits). Relative images show current files. For the original reference use that commit's PNG and index together. Generation is stochastic. Even identical prompts can change linework and facial details.

## Choose a style

Record the style number for each batch. Keep the existing style on edits unless a change is requested.

- **Style 1 — Original collection (default).** Use the approved portraits below for fine tapered ink, detailed irises, layered hair highlights and dimensional shading.
- **Style 2 — Soft sketch manga.** Use [expression 3](references/expression-3.webp) as the primary rendering reference. Use the uploaded blonde expression studies when available. Draw light, broken warm-brown contours, broad angular hair locks, restrained matte highlights, flat warm pastel shadows, fine cheek hatching, a minimal nose and expressive brows. Keep the player's own complexion, palette and identity. Follow the conversion steps below for existing portraits. This treatment supersedes detailed rendering instructions below. Retain the frontal crop, white background, pink ring, team cues and hair restrictions.

**Both styles:** Keep both eyes open with both pupils and irises readable, including smiles and laughter. Avoid winks and closed-eye variants. Convey mood through brows, cheek lift and mouth shape. Existing approved exceptions remain unchanged and do not set a precedent for new designs.

## Convert Style 1 to Style 2

1. Compare the selected source with the [original Style 1 gallery](https://github.com/Mioraka/pbp_impact_metrics/blob/6819cd4489815faf4de39fc6460a6d546c31501a/assets/portraits/GALLERY.md). Attach the [Style 2 study](references/expression-3.webp) first and the selected portrait last. Use the study for drawing technique and the portrait for identity and framing.
2. Preserve complexion, face proportions, hairstyle, team colors, jersey trim and the count, placement and meaning of accessories unless a redesign is requested. Keep individual exceptions local to the approved design.
3. Redraw the face and hair with fine warm contours, broad tapered locks, sparse interior lines and flat cel shadows. Keep contrast at the eyelids and hairline. Use light cheek hatching and simplify the nose and lips. Avoid applying a global softening or color filter.
4. Retain Style 1 eye sparkle with a readable pupil, a subtle iris gradient and small crisp white reflections. If the eyes look luminous, lower only the iris brightness and saturation. Keep the highlights and surrounding colors intact.
5. Check the expression at chart size. Separate similar moods through brow tension, gaze, head angle and mouth corners. A level gaze and still mouth convey neutrality. A slight tilt and relaxed smile suggest ease. Keep both irises visible.
6. Compare against both inputs before delivery. Check that the rendering matches the study and the silhouette, mood and accessories still identify the subject. Revise only the features that drifted.

## Composition and rendering

- Deliver one **1254 × 1254 PNG** per player. White square, white interior and a single thin continuous hot-pink circular outline close to all four edges. A practical starting point is a centered ring around 8–10 px thick in the pink family of #FF0099. Match the reference visually. Margins vary slightly. Keep the complete ring in view, hair inside it, and shoulders ending at its inner edge. No colored corners, second ring, nameplate, UI or watermark.
- Straight-on camera at eye height. Center the face even when the hair is asymmetric. Show the full crown, chin, slender athletic neck and just enough shoulder for the jersey neckline. Eyes generally sit near mid-height and the chin near the lower quarter. Allow room for low buns or high ponytails without shrinking the face excessively. Keep neck transitions graceful. Avoid a thick column or a stretched neck.
- Refined adult feminine manga anatomy. Small tapered chin with a soft tip, smooth jaw and restrained cheek planes. Differentiate players subtly by cheek fullness, eyelid angle, brow shape and jaw taper. Avoid caricature, exaggerated round cheeks, square jaws, extreme length, chibi proportions and identical faces.
- Fine tapered dark ink with variable pressure. Give upper eyelids and lash roots more weight than lower lids, nose and lips. Draw individual pointed lashes, a narrow upper lid crease, graded detailed irises, readable pupils and controlled catchlights. Keep direct eye contact by default. Avoid side-eye unless requested.
- Use a small angular nose mark and restrained highlight. Thin, sometimes interrupted mouth line and modest lower-lip highlight. Shape smiles around the cheeks and lids. Keep teeth simple and natural. Avoid thick lip outlines, exaggerated bites and glossy plastic skin.
- Light directional shadows under fringe, around ears and beneath chin. Sparse parallel ink hatching in the neck shadow. Preserve clear skin midtones. Use natural varied complexions, keeping approved skin tone stable on edits. Avoid heavy contouring, photoreal pores, bloom, neon saturation and decorative sparkles outside the eyes.
- Build hair from large readable locks, layered strand groups and fine tapered flyaways. Use directional highlight ribbons, darker roots and restrained reflected color. Keep light hair legible against white. Prefer believable team-inspired hues, with some lighter designs per batch.

## Character design

Choose the franchise most associated with the requested era or the user's stated preference. Inspect the actual jersey colors and historical emblem when uncertain. A legacy portrait can supply identity even if its trim needs checking. Show team cues at the neckline. Vary the main accessory across the batch using earrings, ear cuffs, pendants, fitted chokers, embroidery, headbands, ribbons or a small clip. Keep emblems legible and subordinate to the face. Avoid oversized shield pins and accidental lettering. For two franchises, use a primary jersey and a secondary accent.

## Plan a batch

Default to five when asked for the next batch. For named requests use exactly the supplied players. Make a short design table before rendering with ID, team era, expression, silhouette, palette, accessory and reference files. Compare it to the previous batch. Aim for five silhouettes and five emotional beats. A signature look can override variety.

**Hair options.** Avoid short hair, braids (including cornrows), afros and high buns (including topknots) for new designs unless explicitly requested. Prefer long straight hair, loose waves, half-up styles, high or low ponytails, long twin tails, low chignons and French twists. Vary the part, fringe, volume and silhouette. Preserve approved hairstyles on edits unless the user requests a change.

**Expression options.** Specify each feature independently. For a sniper use focused pupils, level brows and lightly pressed lips. For a strategist raise one brow and soften the mouth. For a veteran use lowered lids and a knowing half smile. For a showman lift the cheeks while keeping both eyes open and an open laugh. For a warrior knit the brows and tense the mouth. For a playful provocateur raise one brow and a crooked grin. A neutral monk has relaxed brows, steady eyes and a still mouth. Never assume every confident player needs a smirk.

### Hair and expression references

Choose a specific cue from the sheets below. For mixed sheets, use the fringe, part or expression independently of the haircut. Keep the approved portrait style and frontal framing.

| Sheet | Suggested cues |
| --- | --- |
| [hairstyle 1](references/hairstyle-1.webp) | Low updos, low buns and bows |
| [hairstyle 2](references/hairstyle-2.webp) | Long waves, high ponytails and half-up styles |
| [hairstyle 3](references/hairstyle-3.webp) | High ponytails and loose lengths |
| [hairstyle 4](references/hairstyle-4.webp) | Fringe, side parts and swept hairlines |
| [hairstyle 5](references/hairstyle-5.webp) | Face-framing strands, ribbons and tied-back shapes |
| [expression 3](references/expression-3.webp) | Brow tension, skepticism and loose nape ties |
| [expression 4](references/expression-4.webp) | Cheek lift, open-eyed smiles, pouts and surprise |

Optional idea sources for variation include the [hairstyle sheet](https://www.bilibili.com/opus/482941391372718599), [anime hair construction tutorial](https://tips.clip-studio.com/en-us/articles/5958) and [subtle expression guide](https://ichi-up.net/2019/39). Use these for individual ideas. The repository images define the collection.

## Player selection

Check the current index and requested scope before each batch. Exclude completed IDs and explicit skips. For a requested expansion, use season ending years, e.g. 1999–00 through 2008–09 for the 2000s. Check MVP coverage, DPOY, All-NBA **First Team**, Finals MVP and user-selected stars. A generic All-NBA record does not establish team number. Validate that distinction against the NBA award lists. For a broad championship-core request, rank by total playoff minutes per champion per season and take five before deduplicating across seasons and awards. Resolve aliases by NBA ID. An existing real photo alone does not mean anime coverage.

## Prompt templates

Replace every bracketed field. Attach the referenced PNGs in the stated order. Keep the descriptive instructions in the image request even if the model can read this file.

### New portrait

```text
Create one original adult female basketball manga headshot inspired by [player].
Image 1 is the approved rendering and framing reference. Borrow its line weight,
eye detail, face scale and circular layout. Give this player a distinct face.
[Complexion and subtle face shape]. [Hair silhouette, texture, part, base color
and accents]. [Playing personality translated into brows, eyelids, gaze, iris
color and mouth]. [Team, jersey neckline colors, accessory and exact placement].
[Style 1 or Style 2]. Both eyes open, visible pupils. Front-facing close-up, direct gaze, graceful tapered chin, slender athletic
neck. Apply the selected style’s linework, iris detail, shadows and hair treatment.
Square 1254 x 1254 PNG. White background. One thin hot pink circular border
fully visible near all four edges. Hair inside the circle and jersey ending
at the lower arc. No extra figures, captions, panels, glow or background props.
```

### Redesign or targeted revision

```text
Image 1 is [player]'s selected portrait. [For a full redesign only: image 2
is the style anchor for rendering and scale alone.] Change [precise feature,
placement, intensity]. Preserve [specific identity details, eyes, hairstyle,
skin tone, expression, jersey, accessory and colors that must stay]. Keep
the same face scale, delicate ink, white square, full thin pink ring and
1254 x 1254 PNG format. No new lettering or ornaments.
```

For multistep edits carry forward the last selected image. If a direction is rejected, return to the previous approved source. Record which exact file a phrase like “middle one” identifies. Never select by filesystem modification time alone.

## Delivery

1. Review each preview beside the anchors at full size and around 120 and 48 pixels. Check both eyes are open, eye alignment, readable expression, hair silhouette, natural neck width, jersey, logo orientation and clean uninterrupted ring. Check for duplicate earrings, stray text, clipped hair and colors borrowed from an unrelated reference. Correct a failed design before publication. Automated checks cannot judge resemblance.
2. Use the selected source PNG. Keep the opaque white canvas and pink border. Do not bake a transparent mask or an extra chart border into the file. If the generator outputs a different size, request the correct square export or uniformly resample a complete square to 1254 pixels with Lanczos. Do not stretch a rectangle. The [loader](../../nba_hub/portraits.py) fits the square, composites over #e0edf4 and applies an antialiased circular alpha mask at render time.
3. Place the approved file in `assets/portraits/anime/<NBA_ID>.png`. In [index.csv](index.csv) maintain one row per ID, numeric order, UTF-8 names and relative path `anime/<NBA_ID>.png`. Compute lowercase SHA-256 from final PNG bytes and update `anime_sha256`. Preserve existing real paths, checksums, URLs and unrelated rows. Leave missing real fields empty. Add new IDs to the gallery.
4. From the repository root with Pillow installed, run the following checks. Include `data/award_history.csv` in a sparse checkout. Set changed_ids to the batch IDs in the sample. Inspect the resulting badges in a temporary directory if needed.

```sh
python -m unittest discover -s tests -p test_portraits.py
git diff --check
git status --short
```

```python
import csv, hashlib
from PIL import Image
from nba_hub.portraits import ROOT, load_portrait

with (ROOT / "index.csv").open(encoding="utf-8") as stream:
    rows = {int(r["nba_player_id"]): r for r in csv.DictReader(stream)}
changed_ids = [int(value) for value in input("NBA IDs separated by spaces ").split()]
assert changed_ids
for player_id in changed_ids:
    row = rows[player_id]
    path = ROOT / row["anime"]
    assert path == ROOT / "anime" / f"{player_id}.png"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row["anime_sha256"]
    with Image.open(path) as im:
        assert im.format == "PNG" and im.size == (1254, 1254)
        im.verify()
    for size in (48, 120):
        badge = load_portrait(player_id, style="anime", size=size)
        assert badge is not None and badge.size == (size, size)
        assert badge.getpixel((0, 0))[3] == 0
```

5. Review the scoped diff and match file hashes to selected previews. Keep unapproved alternatives out of Git. “Commit” records the accepted batch on a branch. When asked to push or merge to main, preserve intervening work, verify the published commit and report which versions changed. Do not modify chart defaults or analytics.
