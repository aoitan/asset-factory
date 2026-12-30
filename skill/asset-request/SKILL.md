---
name: asset-request
description: Get game pictures (terrain tiles, buildings, units, icons), instrumental game music (loops, jingles), or short sound effects (sfx) from the asset factory (MCP tools asset_*, or HTTP) by trial and error. Use whenever the game needs a new or replaced picture, piece of music, or sound effect.
---

# Getting a usable picture from the asset factory

The factory is a tool, not an artist: expect 1-3 tries. Its inspector misses things, so **you** decide what is good, by looking. Read the factory guide first for the request format: call `asset_kinds`, or without MCP `curl -sS -H "Authorization: Bearer $ASSET_FACTORY_TOKEN" "$ASSET_FACTORY_URL/v1/guide"`. The factory is on another computer; you have no access to its files, and the `asset_*` tools never touch your computer. Your token sees only the jobs made with it: by default at most 8 unfinished jobs and 30 submits or revises per hour (some tokens have more; the refusal says the number).

## Steps

1. **List what the game needs.** One request per picture. Measure the real display size in **screen pixels in a screenshot at the zoom players normally play at** (the zoom the game opens with; not in SVG units) and put it in `size_px`. Look at what it will stand on: background color, text, other marks.
2. **Shape first (free, 2 seconds).** Write `shape` with 3-14 big parts, call preview, and look at the picture. Could someone name it from the blocks alone? Fix it here until yes. Skip the shape for soft or natural single objects (sheaf, crystal) and icons: blocks make them boxy. Use it for several things, a fixed layout, a special figure, or when the object must face a certain way (an anvil seen from the side).
   For anything shown below 50 px: 4-6 plain areas, light colors, a nearly square outline, one oversized feature. A unit: two heads tall, big head, big shield or weapon, no cloak.
3. **Submit** with `candidates: 2`. Submit all pictures you need at once, then wait for all of them in one call (45 seconds at most per call, so repeat), and write game code meanwhile.
4. **Fetch with `tile_rgb` = the real color of the tile, and look at `sheet.png` and `on_tile.png`, even when accepted.** Look at the real size, not only the large one. Ask: Is it the right thing? Right number? Nothing extra? Readable at real size, and different from the neighbors it will stand next to?
   **If it is good enough, stop here.** If another candidate on the sheet is better than the best one, take it with `candidate`. A rejected picture that looks right to you (for example a wrong count of a bundle) is usable with `allow_rejected`. Both are faster than a new job.
5. **Fix by cause** with `revise` (table below). Change one thing at a time.
6. **Stop after 5 tries or 15 minutes per picture.** Use the best one, or keep the old picture, and say so in your report. Never ship a rejected picture without looking at it and saying why it is fine.
7. **Put it in the game**: fetch with `ship` (`long_side` = 3-4 times the display size, `max_kb` = your budget) and use `image_ship.png`; place it by the `anchor` in the answer's `ship`, or by its box where the tile is full of text. If the old mark is tiny, first make room on the tile. Colors of sides: fetch the same job once per side with `civ_rgb` and look for skin that got colored or cloth that stayed red. Also tell sides apart without color, with a base shape drawn in code. Save each file with its own `curl` command from the download URLs (valid for 30 minutes) and check each one. Keep the fetched files with `manifest.json` and your request in a source folder such as `art/<name>/`, put only the scaled picture into the folder the game ships, and never put a download URL or the token into the game. Then look at the running game, not only at the file.

## What to change

| what you see | change |
|---|---|
| wrong number of things | separate them clearly in `shape`; put `count` in `must_have` |
| not recognizable | one huge typical feature first; remove small parts; name the subject in the first words of `description` |
| form is good, one detail is wrong | `edit` with one sentence |
| form is ignored | description and shape disagree; make them say the same |
| blurry mush at real size | fewer and thicker parts, stronger light/dark contrast, or a larger `size_px` |
| text, smoke, odd colors, broken background | only change `seed` |
| background color inside the subject or on thin edges | other `background` |
| inspector counts the parts of a bundle or pile | remove `count` |
| boxy, looks like blocks | `"shape": null` |
| looks like another tile | change the outline or the main color, not details |
| same color as the tile it stands on | ask for another main color in `description` (orange wheat on a yellow tile) |
| dark outline melts into the art around it | add a thin light outline in code |
| after `civ_rgb`: skin is colored, or a piece of roof stays red | the mask is wrong there; fix those pixels of `civ_mask.png` and recolor with the formula in the guide |
| `error` | not your fault: submit again once, then report it |
| `too_many_jobs` | wait for your open jobs to finish, then submit the rest |
| `rate_limited` | the message says how many minutes to wait; meanwhile use what you have |
| `not_found` for a job you made | it was made with another token; use the same token for the whole task |
| two different pictures should match | same `size_px`, same camera, same wording for common parts |

## Music

The factory cannot hear. You probably cannot either, so the checks and the sheet are what you have; say in your report that **a person must listen** before release.

1. One request per piece: `description` as English tags (genre, instruments, mood), `bpm`, `key`, `seconds` 30-90 for loops, 3-10 with `loop: false` for jingles. Several pieces that belong together: same instruments and `key` in each.
2. Submit with `candidates: 2`. Look at `sheet.png`: the shaded part repeats. A loop much shorter than you need, or `loop_seam`/`length` failed: revise with another `seed`; `vary: "structure"` gives different pieces to choose from.
3. Put `music.ogg` into the game and loop it with the numbers in the answer's `audio` (`loop_start_s`, `loop_length_s`), e.g. Web Audio `loopStart`/`loopEnd`; not `<audio loop>`. Keep `music.wav`, `manifest.json` and your request in the source folder.
4. Keep the request, so a person who dislikes it can ask for another seed.

## Sound effects

The factory cannot hear. You probably cannot either, so the checks and the waveform `sheet.png` are what you have; say in your report that **a person must listen** before release.

1. One request per sound effect: `kind: "sfx"`, `description` in English (source, action, timbre, room/decay; e.g. `"sharp metallic sword clash hitting wooden shield, crisp dry impact"`), `seconds` (usually `0.1` to `3.0`; allowed `0.1` to `5.0`), optional `loudness_lufs` (default `-18`).
2. Submit with `candidates: 2`. Leading silence is trimmed, the end is faded out, and loudness is leveled automatically with peaks at or below `-1 dBFS`.
3. Look at `sheet.png`: cyan line = 20 ms onset limit, yellow line = asked length. If `onset`, `length`, `not_silent`, or `peak` fails (or the envelope looks wrong), revise with another `seed` or tighten `description` / `seconds`.
4. Put `sfx.ogg` into the game (Web Audio `AudioBuffer` decoded at load time works best for zero-latency playback) and keep `sfx.wav`, `manifest.json` (which records the Stable Audio 3 Small-SFX license note and that nobody listened), and your request in the source folder.
