# NBA anime headshots

Use this guide for the PBP Impact Stats collection. The goal is a recognizable adult female manga interpretation of an NBA player, readable both as a full-size portrait and as a small chart marker. Preserve the player's basketball personality through the eyes, hair silhouette and a franchise detail.

## Publishing both styles

For new and revised anime portraits, publish only a 512 × 512 WebP in `assets/portraits/anime/<NBA_ID>.webp`. Preserve all existing PNGs unchanged. Update the index path, SHA-256 and gallery links together. The automated anime_512 previews only reflect legacy PNGs and may show outdated designs.

Use the indexed image for edits and downloads. Guide illustrations may show earlier designs. Target 1024 × 1024 pixels for generation. If the generator gives a different square size, use that output and resize the approved image locally to a 512 × 512 WebP before upload with Pillow using `image.resize((512, 512), Image.Resampling.LANCZOS).save(destination, "WEBP", quality=92, method=6)`. Avoid re-encoding a compliant WebP. For anime charts, apply the Style 2 selection rules in [AGENTS.md](../../AGENTS.md): prefer an approved indexed 512 × 512 Style 2 WebP, or verify a previously approved Style 2 source from repository history and resize locally for chart use. The generic loader's legacy PNG fallback does not establish Style 2 approval; do not use the automated `anime_512` previews as a substitute.

## Start here for every request

1. Read [index.csv](index.csv) at the target revision. Resolve the numeric NBA ID and inspect the player's actual portrait if present. Use [the gallery](GALLERY.md) to locate comparable designs. Never infer a player's appearance from a filename or an earlier draft.
2. For an exact copy, retrieve the approved portrait and verify its SHA-256 against the same revision of the index. For a redesign, use the live player portrait as the first image input. For a new player, start with a style anchor. Attach the actual images to the generator, including a style anchor for a full redesign. Markdown links alone may leave the model without visual context.
3. Choose one primary style anchor and, if useful, one detail reference. View them first. Describe what each controls. For a small edit, use only the selected portrait to minimize drift. User-selected versions and explicit changes take priority.
4. Generate one square image per player, targeting 1024 × 1024 pixels. Inspect each full-size and at chart size. Present separate named previews. Commit only the selected versions. See [delivery](#delivery).
5. Style baseline for this guide is [6819cd4](https://github.com/Mioraka/pbp_impact_metrics/tree/6819cd4489815faf4de39fc6460a6d546c31501a/assets/portraits). Relative images show current files. For the original reference use that commit's PNG and index together. Generation is stochastic. Even identical prompts can change linework and facial details.

## Choose a style

Record the style number for each batch. Style 2 is the default for new anime headshots and chart rendering. Keep the existing style on targeted portrait edits unless a change is requested.

- **Style 1 — Original collection (explicit request only).** Use the approved portraits below for fine tapered ink, detailed irises, layered hair highlights and dimensional shading.
- **Style 2 — Soft sketch manga (default).** Use [expression 3](references/expression-3.webp) as the primary rendering reference. Use the uploaded blonde expression studies when available. Draw light, broken warm-brown contours, broad angular hair locks, restrained matte highlights, flat warm pastel shadows, fine cheek hatching, a minimal nose and expressive brows. Keep the player's own complexion, palette and identity. Use Style 1 portraits for placement, scale and eye detail. **Style 2 must retain Style 1 iris detail and sparkle.** Preserve each eye’s original color, layered gradients, fine radial texture, readable pupil and bright white catchlights. This rule takes precedence over simplified eyes in the sketch references. Retain the frontal crop, white background, pink ring, team cues and hair restrictions.

**Style 2 iris detail and sparkle.** Layer a fine outer rim, a deeper upper shadow, a softly lit lower crescent and delicate radial strokes around a clear pupil. Give each iris one crisp main catchlight and one or two smaller glints. Match the light direction across both eyes. Keep the original iris hue and soft saturation. Concentrate sparkle inside the irises and keep the surrounding sketch matte. Scale the glints to the visible iris so a narrow or serious gaze retains its expression.

**Both styles:** Keep both eyes open with both pupils and irises readable, including smiles and laughter. Avoid winks and closed-eye variants. Convey mood through brows, cheek lift and mouth shape. Existing approved exceptions remain unchanged and do not set a precedent for new designs.

## Converting Style 1 to Style 2

Start with a new face drawing based on [expression 3](references/expression-3.webp). Use the original to record identity cues, complexion, hairstyle, team palette, accessories, framing and emotional intent. Include the Style 1 iris detail and sparkle requirement in every conversion prompt. Check both eyes against the original before publishing. Apply requested design changes. Supply the sketch study as the primary visual input and describe identity cues in words if the original face keeps carrying over.

- Rebuild facial proportions, cheek contours and the jaw with a soft taper. Draw fresh eyelid shapes, lighter lashes, layered irises with distinct catchlights and fine secondary glints, a minimal nose and an expressive mouth. Keep both eyes open and directed at the viewer.
- Reinterpret the emotion through brow height, eyelid tension, cheek lift and mouth shape. Give characters with similar personalities visibly different expressions within a batch.
- Use broken warm pencil lines, sparse cheek hatching and broad matte shadows. Follow the sketch study wherever the general templates conflict with these facial rules.
- Review the face at thumbnail size while ignoring color, hair and jewelry. If the original eyes, jaw and mouth still align closely, redraw the face. Changes to palette, texture, blush or shading alone fail the conversion.

## Style 1 visual anchors

| Default rendering | Light hair and expression | Focus and contrast | Restrained expression |
| --- | --- | --- | --- |
| ![LeBron](anime/2544.png) | ![Curry](anime/201939.png) | ![Kobe](anime/977.png) | ![Duncan](anime/1495.png) |
| LeBron 2544 | Curry 201939 | Kobe 977 | Duncan 1495 |

Use **LeBron** as the default for face scale, mature proportions, eyelids, line weight, hair detail and neck shading. Use **Curry** for airy pale strands and luminous eyes. **Kobe** shows how to create intensity without facial distortion. **Duncan** shows how little mouth movement is needed. Never import the anchor's complexion, uniform, headband or persona into another player by accident.

| Delicate face | Ponytails | Ear jewelry | Updo |
| --- | --- | --- | --- |
| ![Wembanyama](anime/1641705.png) | ![Edwards](anime/1630162.png) | ![Leonard](anime/202695.png) | ![Gobert](anime/203497.png) |
| Silver curls and choker | Soft slate waves | Silver claw cuff | French twist and pendant |

Earlier [Harden](anime/201935.png) and [Parker](anime/2225.png) illustrate the collection's roots. Retain the fine manga ink, delicate features and expressive eyes from the earlier Obata-inspired studies. The approved color portraits above govern the final look. Avoid copying the heavier grayscale shading, leather clothing, three-quarter poses or wide bust framing of those studies.

## Composition and rendering

- Deliver one **512 × 512 WebP** per player. White square, white interior and a single thin continuous hot-pink circular outline close to all four edges. A practical starting point is a centered ring around 3–4 px thick in the pink family of #FF0099. Match the reference visually. Margins vary slightly. Keep the complete ring in view, hair inside it, and shoulders ending at its inner edge. No colored corners, second ring, nameplate, UI or watermark.
- Straight-on camera at eye height. Center the face even when the hair is asymmetric. Show the full crown, chin, slender athletic neck and just enough shoulder for the jersey neckline. Eyes generally sit near mid-height and the chin near the lower quarter. Allow room for low buns or high ponytails without shrinking the face excessively. Keep neck transitions graceful. Avoid a thick column or a stretched neck.
- Refined adult feminine manga anatomy. Small tapered chin with a soft tip, smooth jaw and restrained cheek planes. Differentiate players subtly by cheek fullness, eyelid angle, brow shape and jaw taper. Avoid caricature, exaggerated round cheeks, square jaws, extreme length, chibi proportions and identical faces.
- Fine tapered dark ink with variable pressure. Give upper eyelids and lash roots more weight than lower lids, nose and lips. Draw individual pointed lashes, a narrow upper lid crease, graded detailed irises, readable pupils and controlled catchlights. Keep direct eye contact by default. Avoid side-eye unless requested.
- Use a small angular nose mark and restrained highlight. Thin, sometimes interrupted mouth line and modest lower-lip highlight. Shape smiles around the cheeks and lids. Keep teeth simple and natural. Avoid thick lip outlines, exaggerated bites and glossy plastic skin.
- Light directional shadows under fringe, around ears and beneath chin. Sparse parallel ink hatching in the neck shadow. Preserve clear skin midtones. Use natural varied complexions, keeping approved skin tone stable on edits. Avoid heavy contouring, photoreal pores, bloom, neon saturation and decorative sparkles outside the eyes.
- Build hair from large readable locks, layered strand groups and fine tapered flyaways. Use directional highlight ribbons, darker roots and restrained reflected color. Keep light hair legible against white. Prefer believable team-inspired hues, with some lighter designs per batch. Preserve established exceptions such as LeBron's all-black hair.

## Character design

Choose the franchise most associated with the requested era or the user's stated preference. Inspect the actual jersey colors and historical emblem when uncertain. A legacy portrait can supply identity even if its trim needs checking. Show team cues at the neckline. Vary the main accessory across the batch using earrings, ear cuffs, pendants, fitted chokers, embroidery, headbands, ribbons or a small clip. Keep emblems legible and subordinate to the face. Avoid oversized shield pins and accidental lettering. For two franchises, use a primary jersey and a secondary accent.

| Player reference | Identity to preserve |
| --- | --- |
| [LeBron](anime/2544.png) | Queen, confident smirk, flowing black waves and gold crown with Heat, Cavaliers and Lakers jewels, no headband |
| [Curry](anime/201939.png) | Trickster, carefree open smile, both amber eyes open with star catchlights, snowy feathered bob, Warriors blue and gold |
| [Kobe](anime/977.png) | Assassin, piercing glare, aubergine bob, gold serpent cuff and complete circle |
| [Wembanyama](anime/1641705.png) | Proud, dignified, lifted chin, silver curls, lavender eyes, Spurs emblem seated directly on black choker |
| [Edwards](anime/1630162.png) | Relaxed smaller smile, long high slate-blue twin ponytails with light waves and wolf hoops |
| [McGrady](anime/1503.png) | Houston, crimson side ponytail, gently drooping lids with irises visible, slight smile and Rockets earring |
| [Kidd](anime/467.png) | Analytical expression, platinum loop braids, Nets ribbon embroidery and Mavericks charm |
| [Payton](anime/56.png) | Seattle, taunting wink, feathered gold wolf cut and skyline pendant |
| [Ginóbili](anime/1938.png) | Fearless improviser, direct lively gaze and Spurs earring |
| [Pau Gasol](anime/2200.png) | Gentle smile, long rose waves and purple-gold Lakers L pendant |
| [Kawhi](anime/202695.png) | Quiet focus, Toronto red woven into cornrows, silver claw cuff |
| [Dwight](anime/2730.png) | Orlando, closed-eye laughter and silver-blue curls |
| [Webber](anime/185.png) | Joyful laugh, lilac half-up knot and Kings crown |
| [Artest](anime/1897.png) | Pacers two-tone hime cut, intense battle shout |

When revisiting [Luka](anime/1629029.png), [Westbrook](anime/201566.png), [Shai](anime/1628983.png), [Jokić](anime/203999.png) and [Giannis](anime/203507.png), start from the files in the index. Their later experimental redesigns were set aside. Likewise keep the approved [Lowry](anime/200768.png), [Iguodala](anime/2738.webp), [Wallace](anime/1112.png) and [Mutombo](anime/87.png) unless asked to revise them.

## Plan a batch

Default to five when asked for the next batch. For named requests use exactly the supplied players. Make a short design table before rendering with ID, team era, expression, silhouette, palette, accessory and reference files. Compare it to the previous batch. Aim for five silhouettes and five emotional beats. A signature look can override variety.

**Hair options.** Avoid short hair, braids (including cornrows), afros and high buns (including topknots) for new designs unless explicitly requested. Prefer long straight hair, loose waves, half-up styles, high or low ponytails, long twin tails, low chignons and French twists. Vary the part, fringe, volume and silhouette. Preserve approved hairstyles on edits unless the user requests a change.

**Expression options.** Specify each feature independently. For a sniper use focused pupils, level brows and lightly pressed lips. For a strategist raise one brow and soften the mouth. For a veteran use lowered lids and a knowing half smile. For a showman lift the cheeks while keeping both eyes open and an open laugh. For a warrior knit the brows and tense the mouth. For a playful provocateur raise one brow and a crooked grin. A neutral monk has relaxed brows, steady eyes and a still mouth. Never assume every confident player needs a smirk.

Established personality cues include Jordan's predatory smile, Bird's condescending smirk, Magic's radiant smile, Shaq's mischievous grin, Garnett's bared teeth, Durant's distant gaze, Westbrook's furious glare, Harden's knowing smile and Kareem's stoic expression with intellectual glasses. The actual selected portrait governs any conflicting detail.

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

The working queue at the baseline contains 17 remaining players. Check current coverage and later user decisions before each batch. Remove completed IDs and explicit skips, then take the next five in order. Do not silently expand the pool.

| Order | Players |
| --- | --- |
| 1–5 | Alonzo Mourning, Amar’e Stoudemire, Paul Pierce, Ray Allen, Chauncey Billups |
| 6–10 | Vince Carter, Yao Ming, Reggie Miller, Marcus Smart, Jaren Jackson Jr. |
| 11–15 | Evan Mobley, Jaylen Brown, Jalen Brunson, Jamal Murray, Rajon Rondo |
| 16–17 | Chris Bosh, Jrue Holiday |

For a requested expansion, use season ending years, e.g. 1999–00 through 2008–09 for the 2000s. Check MVP coverage, DPOY, All-NBA **First Team**, Finals MVP and user-selected stars. A generic All-NBA record does not establish team number. Validate that distinction against the NBA award lists. For a broad championship-core request, rank by total playoff minutes per champion per season and take five before deduplicating across seasons and awards. The curated queue supersedes that broad rule. Keep Tyson Chandler and DeAndre Jordan skipped unless reinstated. Resolve aliases such as Ron Artest and Metta World Peace by ID. An existing real photo alone does not mean anime coverage.

## Prompt templates

Replace every bracketed field. Attach the referenced portraits in the stated order. Keep the descriptive instructions in the image request even if the model can read this file.

### New portrait

```text
Create one original adult female basketball manga headshot inspired by [player].
Image 1 is the approved rendering and framing reference. Borrow its line weight,
eye detail, face scale and circular layout. Give this player a distinct face.
[Complexion and subtle face shape]. [Hair silhouette, texture, part, base color
and accents]. [Playing personality translated into brows, eyelids, gaze, iris
color and mouth]. [Team, jersey neckline colors, accessory and exact placement].
[Style 1 or Style 2]. Both eyes open, visible pupils. Front-facing close-up, direct gaze, graceful tapered chin, slender athletic
neck. For Style 1 use fine variable black ink, tapered lashes, detailed irises and restrained catchlights. For Style 2 use warm sketch lines, layered irises, fine radial strokes, a luminous lower crescent and one clear catchlight with smaller glints per eye. Preserve soft iris colors and visible pupils. Small angular nose, delicate mouth, minimal facial shading,
fine hatching under chin, layered hair with directional strand highlights.
Target a 1024 × 1024 square for generation. White background. One thin hot pink circular border
fully visible near all four edges. Hair inside the circle and jersey ending
at the lower arc. No extra figures, captions, panels, glow or background props.
```

### Redesign or targeted revision

For Style 2 conversions, follow the facial redraw rules above even when preserving the character design.

```text
Image 1 is [player]'s selected portrait. [For a full redesign only: image 2
is the style anchor for rendering and scale alone.] Change [precise feature,
placement, intensity]. Preserve [specific identity details, eyes, hairstyle,
skin tone, expression, jersey, accessory and colors that must stay]. Keep
the same face scale, delicate ink, white square, full thin pink ring and
1024 × 1024 square generation target. No new lettering or ornaments.
```

Example for a controlled change using Edwards as image 1: “Keep both high ponytails. Lighten the hair to muted slate blue with fine pine-green accents. Smooth the curls into one gentle bend. Relax the laugh into a small smile with a sliver of teeth. Preserve the amber eyes, complexion, silver wolf hoops, Wolves neckline and framing.”

For multistep edits carry forward the last selected image. If a direction is rejected, return to the previous approved source. Record which exact file a phrase like “middle one” identifies. Never select by filesystem modification time alone.

## Delivery

1. Review each preview beside the anchors at full size and around 120 and 48 pixels. Check both eyes are open, eye alignment, readable expression, visible Style 2 catchlights at 120 pixels and distinct pupils at 48 pixels, hair silhouette, natural neck width, jersey, logo orientation and clean uninterrupted ring. Check for duplicate earrings, stray text, clipped hair and colors borrowed from an unrelated reference. Correct a failed design before publication. Automated checks cannot judge resemblance.
2. Use the selected source portrait. Keep the opaque white canvas and pink border. Do not bake a transparent mask or an extra chart border into the file. If the generator outputs a different size, request the correct square export or uniformly resample a complete square to 512 pixels with Lanczos. Do not stretch a rectangle. The [loader](../../nba_hub/portraits.py) fits the square, composites over #e0edf4 and applies an antialiased circular alpha mask at render time.
3. Place the approved file in `assets/portraits/anime/<NBA_ID>.webp`. In [index.csv](index.csv) maintain one row per ID, numeric order, UTF-8 names and relative path `anime/<NBA_ID>.webp`. Compute lowercase SHA-256 from final WebP bytes and update `anime_sha256`. Preserve existing real paths, checksums, URLs and unrelated rows. Leave missing real fields empty. Update both gallery links for each changed ID.
4. From the repository root with Pillow installed, run the following checks. Include `data/award_history.csv` in a sparse checkout. Substitute the changed IDs in the sample. Inspect the resulting badges in a temporary directory if needed.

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
for player_id in (2544, 201939):
    row = rows[player_id]
    path = ROOT / row["anime"]
    assert path == ROOT / "anime" / f"{player_id}.webp"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row["anime_sha256"]
    with Image.open(path) as im:
        assert im.format == "WEBP" and im.size == (512, 512)
        im.verify()
    for size in (48, 120):
        badge = load_portrait(player_id, style="anime", size=size)
        assert badge is not None and badge.size == (size, size)
        assert badge.getpixel((0, 0))[3] == 0
```

5. Review the scoped diff and match file hashes to selected previews. Keep unapproved alternatives out of Git. For anime portraits, “commit” means publish the accepted batch to `main` unless the user specifies another destination. Preserve intervening work, verify the published commit and report which versions changed. Do not modify chart defaults or analytics.
