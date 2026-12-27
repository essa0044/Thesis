# Which search, when the object can be anywhere around the drone (27 Dec 2026)

**With the object anywhere around the drone the active search needs half the time of the sweep: 33 s instead of 65 s.** Most of this comes from the order of the views: a fixed list that goes once around needs 40 s. When the VLM misses the object in 3 of 10 pictures, the active search finds it in 66 of 72 flights, once around in 61, the sweep in 54. The active search is now the default of `scripts/fly_mission.py`. 360 simulated flights.

![Result](fig_directions.png)

*Three searches with the object anywhere around the drone. (a) Time until the place of the object is confirmed, against its direction; the VLM always sees it; one mark per flight, lines through the means. (b) Share of the flights in which the place was confirmed by then, all directions together. Dashed: the VLM always sees the object (48 flights per search). Solid: it misses it in 3 of 10 pictures (72 flights per search).*

## How it was flown

In the simulated series before (Chapter 5 of the thesis, stages 2a and 2c) the targets stood in front of the drone, at most just out of the picture. There the sweep and the active search hardly differed. In a real room the object can be anywhere.

The real drone's program flew in PX4 v1.17.0's own simulator, as in `../sim_flight_program/`, but nothing fails and the sensor noise is weak. Lab workstation, processor only, 12:29 to 13:59; commits d01842e (set 1, sweep and active), 2e966c5 (set 1, once around) and 2b635c3 (set 2), with the same flight program. The red box stands 4 m from the drone, in 24 directions, 15 degrees apart. The stand-in for the VLM answers after 4.7 s.

- **Set 1, 48 flights per search** (24 directions x 2): the VLM sees the box whenever it is in the picture. All flights reached the box.
- **Set 2, 72 flights per search** (24 directions x 3): it misses the box by chance in 3 of 10 pictures.

The three searches:

- **Sweep:** from side to side, 0, +30, -30, +60, -60 ... 180 degrees.
- **Active search:** a belief over the directions; turns towards a box that is cut off.
- **Once around** (new, `--search round`, only for this comparison): a fixed list, to the right in steps of 55 degrees, then a second time between the first views. It turns as little as possible and makes no use of what the VLM has seen except "nothing here, go on". Steps of 60 degrees were tried first and leave seams between the views: a box in a seam is cut off in both pictures.

**Measured:** seconds from the beginning of the search until two answers agreed on the place. A flight ends without success after 180 s in the air, or when every direction was in two pictures without the box ("not found").

## Comparison

| | Sweep | Once around | Active search |
|---|---|---|---|
| **VLM always sees the box, 48 flights each:** mean time | 65 s | 40 s | 33 s |
| longest | 135 s | 102 s | 56 s |
| VLM answers, mean | 6.9 | 5.5 | 4.4 |
| turned on the spot, mean | 509 deg | 190 deg | 169 deg |
| object up to 45 deg from straight ahead (14 flights): mean time | 17 s | 36 s | 21 s |
| object at the side, 60-105 deg (16 flights) | 53 s | 39 s | 39 s |
| object behind, from 120 deg on (18 flights) | 112 s | 45 s | 38 s |
| **VLM misses it in 3 of 10 pictures, 72 flights each:** found | 54 (75 %) | 61 (85 %) | 66 (92 %) |
| of these: mean time | 79 s | 62 s | 49 s |
| said wrongly that it is not there | 4 | 2 | 6 |
| ran out of time (180 s) | 14 | 8 | 0 |
| ended by a fault of the simulator (PX4 sent nothing any more) | 0 | 1 | 0 |
| **Nothing there** (5, 3 and 5 flights): answers / seconds in the air | 12 / 138 | 13 / 117 | 11 / 101 |

Differences in the mean time, direction by direction (sign-flip permutation test over the 24 directions, 95 % bootstrap interval over the directions):

| | VLM always sees the box | VLM misses it in 3 of 10 pictures |
|---|---|---|
| sweep - active | 32 s (17 to 47), p < 0.001 | 32 s (16 to 49), p < 0.001 |
| sweep - once around | 25 s (9 to 41), p = 0.008 | 17 s (1 to 34), p = 0.05 |
| once around - active | 7 s (-1 to 16), p = 0.15 | 16 s (4 to 28), p = 0.02 |

Found in set 2: active against sweep p = 0.013, active against once around p = 0.30 (Fisher's exact test).

## Findings

1. **The active search needs half the time of the sweep.** In front of the drone (up to 45 degrees) the sweep is as good.
2. **With a VLM that always sees the object, most of this comes from the order of the views and not from the belief.** The views of the sweep are 30 degrees apart and 69 wide, and it turns from side to side. So it sees most directions twice before it has seen all of them once. Once around comes close to the active search. What it lacks is the turn towards a box that is cut off: with the box at 30, 195, 315 and 330 degrees it needed 62-102 s, because it came back to that direction only on the second round.
3. **With a VLM that misses the object now and then, choosing by the answers pays.** The active search stays where it has seen something, the lists go on.
4. **The rule "not found" costs something when the VLM misses the object.** With the active search 6 of 72 flights (8 %) said wrongly that it is not there. `--looks 3` would look at every direction three times instead of twice (not flown).
5. **What follows.** The active search is the default. In the lab series and in the carried missions the three flights of every case begin with the object in front, at the side and behind.

## Limits

- One red box without rivals, at one distance, in an empty room.
- The VLM misses by pure chance (a real one misses the same view again and again) and never invents anything.
- PX4's simulator, no real picture.

## Files

- `sweep/`, `round/`, `active/`: set 1. `miss_sweep/`, `miss_round/`, `miss_active/`: set 2. Each with `flights.json`, `truth_10hz.npz` and `logs.tar.xz`, as in `../sim_flight_program/`. In `active/` lie 12 more flights (free way, pole, box behind, nothing there), in `round/` 3 with nothing there.
- `fig_directions.png`: the figure of the thesis.

The tables again (in `neurodrone/`), and how it was flown (with misses: `mission/miss0.3/at0 ...` and `N=3`):

    python scripts/analyze_search.py results/search_directions/sweep results/search_directions/round results/search_directions/active
    ONLY="mission/none/at0 mission/none/at15 ..." N=2 EXTRA="--extra --search round" OUT=... bash sim/run_flight_tests.sh
