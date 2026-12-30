# Asset factory

Ask for a still game picture in JSON, get a transparent PNG in one fixed art style (medieval illuminated manuscript, seen from the front at 35 degrees downward). It also makes instrumental game music (**Music**) and short sound effects (**Sound effects**): see the end of this guide. The factory runs on another computer: it never sees your files, and you never see its files.

One job works for 1-3 minutes, after the jobs `ahead` of it. Jobs from several callers are done one after another. The order of work is always: preview (free), submit, wait, fetch, **look**, revise if needed.

## Two ways in

Both do the same. If you have the MCP tools `asset_*`, use them. Otherwise use HTTP.

| step | MCP tool | HTTP |
|---|---|---|
| what can be made, this guide | `asset_kinds` | `GET /v1/kinds`, `GET /v1/guide` |
| draw only the 3D shape, 1-2 s, no GPU; `notes` say what to fix | `asset_preview(request)` | `POST /v1/preview`, body = request (picture in `png_base64`) |
| order; gives the `id` at once | `asset_submit(request)` | `POST /v1/jobs`, body = request |
| new job from an old one; only what changes | `asset_revise(id, patch)` | `POST /v1/jobs/ID/revise`, body = patch |
| wait for one or more jobs, 45 s at most per call; repeat until `all_done` | `asset_wait(ids)` | `GET /v1/jobs?ids=ID1,ID2&wait=45` |
| get the files | `asset_fetch(id, ...)` | `POST /v1/jobs/ID/fetch`, body = options or nothing |

States: queued, waiting_gpu, generating, inspecting, then **accepted**, **rejected** or **error**. `waiting_gpu` means another program uses the GPU; the job waits up to 30 minutes by itself. You see only the jobs made with your own token. Sending the same request twice gives the same job (`same_request`), so after a lost connection just send it again; for another picture change `seed`.

**HTTP calls.** The address is in the environment variable `ASSET_FACTORY_URL` and the token in `ASSET_FACTORY_TOKEN`. Never print the token or write it to a file. A refused request has `refused` and `problems` in the answer; fix what it says. Example for a Unix shell (in PowerShell write `$env:ASSET_FACTORY_URL` and use `curl.exe`):

```sh
curl -sS -H "Authorization: Bearer $ASSET_FACTORY_TOKEN" --data-binary @req.json "$ASSET_FACTORY_URL/v1/jobs"
curl -sS -H "Authorization: Bearer $ASSET_FACTORY_TOKEN" "$ASSET_FACTORY_URL/v1/jobs?ids=ID&wait=45"
curl -sS -H "Authorization: Bearer $ASSET_FACTORY_TOKEN" -X POST "$ASSET_FACTORY_URL/v1/jobs/ID/fetch"
```

**Saving the files.** `fetch` answers with `files`: a download URL per file. Save each file with its own command, `curl -sSf -o NAME "URL"`, and check that each one succeeded: one curl with several URLs reports success when only the last one worked. The URLs need no token and work for 30 minutes; after that, or on a 403, call fetch again. They are temporary: never put them into the game.

**Where to keep the files.** Keep everything you fetch (`image.png`, `manifest.json`, `sheet.png`, your request) in a source folder of the game, such as `art/<name>/`, outside the folder the game ships. Put only the picture the game shows into the shipped folder (for Vite, `public/`): `image_ship.png` from the `ship` option.

**Options of fetch.** `candidate`: a number from `candidates`, to take another one than `best`. `allow_rejected`: true, to take a rejected candidate after you looked at it. `civ_rgb` `[r,g,b]`: also `image_civ.png` and `image_small_civ.png`, recolored for one side (needs `civ_color`). `tile_rgb` `[r,g,b]`: also `on_tile.png`, the picture at real size and three times as large on a tile of that color; give the real color of the tile it will stand on. With `civ_rgb` too, it shows the recolored picture. (`sheet.png` always uses a standard green tile.) `ship` `{"long_side": 160, "max_kb": 80}`: also `image_ship.png`, the file to put into the game: the empty margin cut off (terrain too), the long side scaled to `long_side` (never enlarged), and made smaller until it is at most `max_kb` (8-1024, default 80): first all colors, then 256, 128 and 64 colors, then a shorter long side. The answer's `ship` gives its `width`, `height`, `kb`, `colors`, the `anchor` in that file, and `steps`, what was done. With `civ_rgb` it is made from the recolored picture. Look at it at real size: fewer colors can show as grain or bands.

## Request

```json
{"kind": "facility", "name": "well",
 "description": "a round stone well with a small gabled wooden roof on two posts",
 "must_have": [{"what": "well", "count": 1}, "roof"],
 "civ_color": true,
 "shape": {"parts": [
   {"shape": "cylinder", "name": "well", "at": [0,0,0], "size": [0.8,0.4,0.8]},
   {"shape": "rod", "name": "post_left", "from": [-0.45,0,0], "to": [-0.45,1,0], "thick": 0.12},
   {"shape": "rod", "name": "post_right", "from": [0.45,0,0], "to": [0.45,1,0], "thick": 0.12},
   {"shape": "roof", "name": "roof", "civ": true, "at": [0,0.95,0], "size": [1.2,0.35,0.8]}]}}
```

| field | meaning |
|---|---|
| `kind` | `terrain` (a whole hexagon tile), `facility` (a building or object without ground), `unit` (a figure without ground), `icon` (a flat symbol) |
| `description` | in English: what must be visible. Style, camera and background are added for you |
| `must_have` | checked automatically. With `count` (1-12) it is counted, without it must just be visible. Count only separate things (boats, stalls). **Never count one thing made of similar parts** (a sheaf, a pile, a crystal cluster): the inspector counts the parts |
| `shape` | optional 3D blocks that fix form, position and number. The picture follows them literally, so boxy blocks give a boxy thing. Leave it out for soft or natural single objects (crystal, sheaf) and most icons; use it when layout, number or facing direction matters |
| `size_px` | final size, in screen pixels at the zoom players normally play at (if the game opens fitted to the window, measure there). terrain 96 = hexagon width; facility 40 = longer side; unit 40 = height; icon 32. Only `image_small.png` and the checks at real size use it; for zoom or sharp screens scale `image.png` down yourself to 3-4 times the display size |
| `civ_color` | true: roofs, flags and cloth are painted red and you also get `civ_mask.png` to recolor them in code |
| `background` | `magenta` (default) or `green`; pick the one your subject does not contain. Use `green` for thin golden or yellow parts, magenta leaves pink edges on them |
| `candidates`, `max_rounds`, `seed` | 2, 2 and 1 by default. Same request, same seed = same picture |
| `edit` | only with `revise`: a one-sentence change to the best picture, e.g. `"remove the second boat"` |

**Shape.** x = right, y = up, z = **away** from the viewer, ground at y = 0. Each part: `shape` box, cylinder, cone, ball, dome or roof (gabled, ridge along the width); `at` = center of its **bottom**; `size` = [width, height, depth]; optional `turn` (degrees around the vertical; positive turns the right end toward the viewer) and `tilt` (degrees sideways; `90` lays the part on its side with its top pointing left, `-90` with its top pointing right). Both turn around `at`, so a tilted part rises from that point: to lay a cone down on the ground, give `"tilt": -90` and an `at` with y = half of its width. A `rod` has `from`, `to`, `thick`. For terrain the hexagon reaches x = ±1.1 and height should stay below 1.3; the island itself is added for you. For other kinds any scale works. Mark parts to recolor with `"civ": true`. In `revise`, `{"shape": {"parts_update": {"roof": {"size": [1.4,0.4,0.9]}}}}` changes one part by name (`null` removes it). A new `parts` list replaces the whole old list. Rods have round ends. For an object that marks a tile (a resource, a building) use `facility`; `icon` has no view angle and suits buttons and flat marks.

## Files

Transparent pixels may still hold stray colors; a viewer that ignores transparency shows them as streaks. That is normal.

`image.png` (about 1000 px, transparent), `image_small.png` (at `size_px`; terrain keeps its whole square so that all terrain pictures line up), `image_ship.png` (only with `ship`), `civ_mask.png` (white = recolor), `sheet.png` (all candidates with their verdicts, and the best one at real size on a tile), `manifest.json` (checks, seed, models, license). `anchor` / `anchor_small` in the manifest is the point to put on the tile: the hexagon center for terrain, the foot point for facility and unit, the middle for icons.

A rejected job or candidate gives only `sheet.png`, for looking, unless you set `allow_rejected`. `accepted` means no fault was found, not that it is good or readable at small size.

**Recoloring.** Easiest: call fetch once per side with `civ_rgb` and save `image_civ.png` each time; all sides then come from one picture and match. Look at each result: `civ_mask.png` is approximate. It can include skin or wood, and it can miss a piece of roof that is enclosed by another part. The result is darker than the color you give, because the shading is kept. To recolor in code instead, change only pixels that are in the mask **and** reddish: `v = max(r,g,b)/215; new = civ_rgb * v` (clip to 255). Ask for "no red except the cloth" in `description`. Do not order one picture per side.

## Music

`kind: "music"` makes instrumental music with ACE-Step 1.5 (MIT; the model card allows commercial use of what it makes): background music that loops, or a short jingle that plays once. No vocals, no sound effects. One job takes about 15-40 seconds per candidate. There is no preview.

```json
{"kind": "music", "name": "battle_theme",
 "description": "ancient war battle music for a strategy game, tense, war drums, brass horns, driving percussion",
 "seconds": 60, "bpm": 132, "key": "A minor", "candidates": 2}
```

| field | meaning |
|---|---|
| `description` | English tags, 8-600 letters: genre, instruments, mood, setting. Tags work better than sentences. "instrumental, no vocals" is added for you |
| `seconds` | 5-120, default 60: the length that is generated. The file you get is shorter: the silent end and the part that does not fit whole bars are cut |
| `bpm` | 40-200, default 100. The music comes out 1-3% off; the measured tempo is in the answer |
| `key` | e.g. `"D minor"`, `"F# major"` (default `"C major"`). The list is `music_keys` in `asset_kinds` |
| `time_signature` | beats per bar: 2, 3, 4 (default) or 6 |
| `loop` | true (default): background music that repeats. false: a jingle that plays once (only the silence is cut and the end faded) |
| `vary` | how the candidates differ. `"sound"` (default): one structure (melody, chords, form), different sound and detail. `"structure"`: each candidate is a different piece |
| `loudness_lufs` | -30 to -10, default -18. Every file is leveled to it, with peaks kept under -1 dBFS |
| `candidates`, `max_rounds`, `seed` | 2, 2 and 1 by default. Same request, same seed = the same music, sample for sample. `seed` picks the structure; to hear another piece, revise with another `seed` |

**Checks.** The factory cannot hear whether it is good or matches the tags. It checks only: `not_silent`; for loops `tempo` (measured within 4% of `bpm`), `loop_seam` (the bar after the loop end sounds like the loop start: similarity 0.75 or more, level within 3 dB), and `length` (at least 40% of `seconds` is left). The best candidate is the one with the fewest failed checks, then the longest.

**Files.** `music.ogg` (Ogg Opus, 48 kHz stereo, 128 kbps) and `music.wav` (16-bit PCM, the same audio), `sheet.png` (the waveform of each candidate on one time scale; the shaded part is the loop, ticks are bars), `manifest.json`. The answer's `audio` has `loop_start` and `loop_length` in samples at 48 kHz (and in seconds as `loop_start_s`, `loop_length_s`), `bars`, `bpm_measured`, `lufs`, `peak_dbfs`. The OGG also carries them as the tags `LOOPSTART` and `LOOPLENGTH`.

**Playing a loop.** The file is: an intro (`loop_start` samples; can be 0), then the loop, and nothing after it. Play from the start; when the end is reached, continue at `loop_start`. With the Web Audio API: `source.loop = true; source.loopStart = loop_start_s; source.loopEnd = loop_start_s + loop_length_s`. A player that only repeats the whole file works too when `loop_start` is 0. An `<audio loop>` element leaves a short gap; use Web Audio. Use the numbers from the answer or the manifest; a browser cannot read the OGG tags. Safari plays Ogg Opus only in recent versions; convert `music.wav` yourself if you need another format.

**Listen before shipping**, or have a person listen: nobody at the factory listened. Things to listen for: instruments and mood as asked, no voice, no click or jump at the loop point.

## Sound effects

`kind: "sfx"` makes a short sound effect (0.1 to 5 seconds) with Stable Audio 3 Small-SFX (Stability AI Community License: free for commercial use under $1M annual revenue, registration required; outputs are owned by the user) and T5Gemma (Gemma Terms of Use). There is no preview.

```json
{"kind": "sfx", "name": "melee_hit",
 "description": "sharp metallic sword clash hitting wooden shield, punchy short impact, crisp dry recording, no reverb tail",
 "seconds": 0.4, "candidates": 2}
```

| field | meaning |
|---|---|
| `description` | English description or tags, 8-600 letters: sound source, action, timbre, room/decay. `"TrackType: SFX, "` is added for you unless already present |
| `seconds` | 0.1-5.0, default 1.0: target length. Typical game SE are 0.1-3.0 seconds |
| `loudness_lufs` | -30 to -10, default -18. Every file is leveled to it (using a short-sound loudness measure), with peaks kept under -1 dBFS |
| `candidates`, `max_rounds`, `seed` | 2, 2 and 1 by default. Same request, same seed = same audio |

**Post-processing.** Leading silence is trimmed (leaving 3 ms for a clean attack and a 2 ms fade-in), the tail gets a short fade-out, and loudness is leveled across all sound effects with peaks limited to -1.0 dBFS.

**Checks.** The factory cannot hear whether the sound matches the prompt. It checks only: `valid_signal` (raw waveform is finite and not flat/silent before trimming), `not_silent` (above -45 LUFS before leveling), `onset` (starts within 20 ms of the beginning), `length` (stays near the requested `seconds`), and `peak` (-1.0 dBFS or lower). The best candidate has the fewest failed checks, then length closest to `seconds`.

**Files.** `sfx.ogg` (Ogg Opus, 48 kHz stereo, 128 kbps), `sfx.wav` (16-bit PCM, the same audio), `sheet.png` (waveform of each candidate on one time scale; cyan line = 20 ms onset limit, yellow line = asked length), and `manifest.json` (checks, measurements, model names, license note).

**Listen before shipping**, or have a person listen: nobody at the factory listened. Things to listen for: matches the game action, crisp attack with no unwanted tail or rumble, no harsh distortion.

It cannot make: animation, 3D models, songs with vocals, video.
