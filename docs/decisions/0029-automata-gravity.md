# 0029: Gravity can move the cells of Music automata down, like rain

Status: Accepted 2027-01-01; on the Pi since then (`6acc2c1`)
Source: user request of 2027-01-01; adds to [ADR-0025](0025-music-automata-factions.md)

## Decision

- **"Gravity" is a speed**, 0 to 60 pixels a second, 0 at first. It is steady: cells don't get faster as they fall, and all fall equally fast.
- **The whole board moves, a row at a time.** The rules look only at a cell's neighbors, so shapes fall and live on as they would in place. Columns with speeds of their own
  would look more like rain, but would tear every shape apart. The fall goes on between generations, also while a board waits for the next beat.
- **With gravity the board is open at the top and the bottom.** What reaches the bottom is gone, and nothing at one edge is a neighbor of the other. The sides still meet.
  At 0 the board wraps both ways as before.
- **New cells can come along the top**, a third choice of "Where": notes side by side from C to B, and ranges from faction 1 on. It is a choice of its own, as gravity also works with the
  places from before, but then the upper part stays mostly empty.

## Consequences

- Cells are on the panel for at most its height divided by the gravity: 3.2 seconds from the top at 20. With "Cells die after" longer than that, they reach the bottom before they have faded.
- Turning gravity on or off in an edit keeps the cells.
- Programs from before refuse scenes that have the new settings.

## Evidence

On the Mac, 2027-01-01; not measured on the Pi.

- **Songs**, the excerpts of ADR-0025, the Game of Life, seconds 4 to 12. Cells lit, in the top quarter of the panel and in the bottom one:

  | | Disco | Jazz |
  | --- | --- | --- |
  | No gravity | 19 %, 21 % | 14 %, 9 % |
  | 15 pixels/s, each in its place | 5 %, 19 % | 2 %, 10 % |
  | 15 pixels/s, along the top | 18 %, 10 % | 9 %, 11 % |
  | 25 pixels/s, along the top | 14 %, 15 % | 6 %, 7 % |

- **Cost:** a fall takes 3 µs on a 64 × 64 board, next to 26 µs for a generation. Each row fallen also makes the picture again, as a generation does.
- `tests/test_fft_music_automata.py`, and the page check `fft-music-automata`.
