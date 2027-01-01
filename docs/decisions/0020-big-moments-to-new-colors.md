# 0020: Big moments can go to new colors, by chance or to a mood

Status: Accepted 2026-12-31; on the Pi since then, but tested and measured on the Mac only
Source: user request; part B of [music moves the colors](../history.md#evolvi-music-sound-and-colors-2026-12-27-to-12-31)

## Context

A big moment ([ADR-0018](0018-big-moments-and-staying.md)) only turned the colors that were there. The user wants it to
change the whole look: to a saved mood ([ADR-0019](0019-moods.md)), to colors by chance that fit the scheme, or to any
at all. The same two kinds of chance belong under the wheel, as buttons. With the free scheme, Colors 2 to 4 should
move by themselves too, not only turn together with Color 1.

## Decision

- `music_moments_to` in `colors` says what a big moment does: `turn` (as before, and the default), `scheme`, `random`,
  or `moods`. With the free scheme `turn` moves each of the four colors by a turn of its own.
- **Two kinds of chance**, worked out in one place, the program (`shuffled` in `themes/color_map.py`). `scheme` gives
  Color 1 a hue at least 60° away and a shade that is neither gray nor very dark; the scheme and its distance hold.
  `random` takes any hue for each color and any shade at all, so the scheme becomes free.
- The page's **Shuffle** and **Random** are the steering command `shuffle` with that kind. It carries the page's look,
  so that a scheme that was picked and not sent yet counts.
- `music_moods` has up to 8 **copies** of moods' looks, each with its name. So a scene holds all it needs, and the
  program doesn't read the controller's file. The page renews the copies when it saves, renames, or deletes a mood.
- A mood that a big moment goes to gives only its look. What the music does stays as it is set; otherwise a
  mood without big moments would end the switching. A mood from a theme has no look and can't be chosen.
- The next mood is by chance, but never the one before. With one mood and Stay it goes there and back to the start colors.
- A saved mood doesn't have `music_moods`, as it would hold itself. Loading one leaves the running list alone.
- **Come back** goes there at once and glides back over Return Speed, as an ordinary move of the map to where the
  colors were. So a color that is picked meanwhile wins, and an edit doesn't disturb it. **Stay** makes the new look the
  one that is steered; Reset still goes to the start colors.
- Going to new colors isn't scaled by Music influence, but needs some.
- **Freeze** stops the way back too: the map's clock stands still. The report has the colors as they show, so Save as theme keeps them.
- **Reset** now hurries colors that are already on a longer way home; before, they kept their old time.

## Consequences

- Programs from before refuse scenes that have the new settings.
- A copy in a scene, or one of a mood that another page changed, stays as it was until this page saves a mood or the
  mood is marked again.
- On the way back the colors change 20 times a second, one color a frame, as when they follow the music.

## Evidence

- `tests/test_fft_color_motion.py` (`SwitchTests`): the moods in turn, the way back in the time that is set, one mood, none, both kinds of
  chance, the free scheme, Freeze, an edit, a pick on the way, and lists that are refused. `tests/test_fft_color_map.py`:
  `shuffled`, Reset, and the look between two others.
- The page checks `fft-mood-switching`, `fft-color-driver`, and `fft-color-music`.
