# Battlegrounds advisor: wrap-up

Nov 26, 2026. The project is archived. This page says what was built, what it achieved, what we
learned, why it stopped, and what a restart would need. The details are in
[EXPERIMENTS.md](EXPERIMENTS.md), [TRAINING_PLAN.md](TRAINING_PLAN.md), [AUDIT.md](AUDIT.md) and
[ROADMAP.md](ROADMAP.md).

## In one paragraph

From Oct 24 to Nov 26 we built a Battlegrounds advisor on the AutoTavern recipe: a fast simulator
(TavernGym, Rust), a log reader that rebuilds your live game in it, a PPO-trained network, and an
overlay that showed a recommended plan at every recruit decision. The simulator became accurate
and the network kept getting stronger in the simulator (R7, the last release, beat R6, which beat
R3). But it never showed that it helped your real games, it moved further from how strong players
build (tribe commitment), and every idea to close that gap failed. Training was paused on Nov 10.
Battlegrounds Season 15 (patch 37.2, Dec 1: 162 new cards, three new keywords, Trinkets and Dark
Gifts out) would need weeks of simulator work and a retrain just to get back to R7's level, so the
advice switches itself off on Dec 1.

## What was built (and still works)

| Part | Where | State |
| --- | --- | --- |
| Simulator (37.0.2 content: minions, spells, Dark Gifts, trinkets, Hero Powers) | `crates/`, `python/` (TavernGym) | accurate on your logs (below); not updated for 37.2 |
| Log reader and live rebuild | `advisor/logs.py`, `decisions.py`, `bridge.py`, `live.py` | legal actions match the client's 95.9%; never allows an action the client refuses |
| Training (PPO, entity network, library opponents, real-position starts) | `advisor/train.py`, `scripts/office/` | stopped; checkpoints kept |
| Judging (paired gate, exams, audits) | `advisor/gate.py`, `post_audit.py`, `mid_exam.py`, `engine_exam.py`, `plan_check.py` | reusable as is |
| Overlay | `plugin/TavernAdvisor.Overlay` (standalone since Nov 26; the HDT plugin retired) | installed; advice off from Dec 1 |

Fidelity reached (AUDIT.md, REPLAY.md):
- **Combat:** the most likely result matches the log in 95% of 106 logged combats.
- **One action:** 93.6% of 1,550 logged actions replay exactly.
- **Whole turns and growth:** 84.6% of whole turns never diverge; late-game warband growth over the turn change is exact (1.00x in rounds 10+).
- **What it took:** about 30 fixes, most of them in rebuilding positions from the log rather than in card scripts.

## Results

| Release | Date | Network | Measured against the one before |
| --- | --- | --- | --- |
| R1 | Oct 31 | first trained network in the overlay | the display and audit tools; strength unchanged |
| R2 | Nov 1 | big3 it 180 | your positions 2.36 average place in the simulator |
| R3 | Nov 2 | big3 it 510 | -0.26 places over R1; then nine runs in a row failed to beat it |
| R6 | Nov 6 | main1 it 1400 | -0.18 ± 0.02 places vs R3 |
| R7 | Nov 9 | main1 it 5200 | -0.19 ± 0.03 vs R6 (your positions -0.15 ± 0.05) |

These are all measured in the simulator, against our own earlier networks and simulated opponents.
Nothing measured strength against real players:
- **Your games:** about 27 logged games, far too few to see a 0.2-place change.
- **Following the advice:** you took the advice's first step 6-43% of the time (about 20% typically), so even a better network changed little of your play.

## What we learned

What produced gains:
1. **One fixed setup trained for days.** R1 → R3, and main1 from R3 to R7. Gains came slowly and steadily, then shrank: R3 → R6 took 1,400 iterations for -0.18 places, R6 → R7 3,800 for -0.19.
2. **A more faithful simulator.** main1 broke R3's plateau only after the Nov 4 rule fixes.
3. **Early network and input changes:** the entity network, pair and triple flags, real-position starts and library opponents (AutoTavern's "largest single gain").

What never helped, each tested against a long-trained control:
- **Forcing a habit of yours onto the policy:**
  - forced steps or rules (opening tempo, upgrades);
  - forced tribes, engines, activations (act1);
  - your turns as an imitation target (human-data, late1, mid1);
  - exploration plus self-imitation (big3sil).
- **Changing what it trains on:** more comp starts (comp2), lobby and hero tweaks (big3ad, big3open, big3hero), learning-rate changes (lr3).
- **Bigger or narrower networks:** twice the width (wide1: a tie), a specialist (spec1: no gain).
- **Plan search as a teacher,** once the network outgrew it.
- **Plan-conditioned training:**
  - plan1: its plans weren't followed;
  - plan2: its plans became real at 850 iterations, then faded by 1,400.

Why, as far as we could tell:
- **The style is one whole.** The policy's style is consistent: putting one of your habits into it made it worse, and reinforcement learning pushed it back.
- **The gap is made in the mid-game.** Rounds 6-9 is where the network breaks up its tribe and doesn't hold an engine. At that point its value estimate is at chance on whether your turn is better, so search and training have nothing to climb.
- **Simulator gains don't carry to strong human play.** Getting stronger against our own networks and simulated lobbies made it more efficient in its own style, not more like a master: on-tribe buys went R6 36% → R7 22%, against your 58%.

## Why it stopped

- **Nov 10:** training paused, by your decision. The gains were shrinking, they couldn't be checked against real players, and the known gap was widening.
- **Nov 26:** HDT ends plugins (Nov 30), and the overlay was rebuilt as its own program. Season 15 arrives Dec 1. Keeping up with seasonal patches (every few months) and balance patches (every few weeks) would mean rebuilding most of the time, for advice that wasn't helping. We also chose against AutoTavern-scale compute, the one route known to reach top play.

## What a restart needs

Don't restart for a patch. Restart only for one of these:
- **A way to measure strength against human-level play.** For example, an opponent pool built from many real high-MMR games, or enough of your own games with and without the advice.
- **A new idea for the mid-game commitment gap,** one not on the failed list above. It must be tested against a long-trained control at the same iteration (TRAINING_PLAN.md's rules).

Then, for the current patch:
1. **Content:** add the patch's content to TavernGym. Start from `tools/patch_overlay.py`, the 37.0.2 pipeline ([patches/37.0.2_simulator.md](patches/37.0.2_simulator.md)). A season means new keywords, new shop mechanics (the Timewarped Tavern) and removed actions (Dark Gifts, Trinkets), so the action layout changes too.
2. **Fidelity:** check it on your new logs with the checks in AUDIT.md, before training anything.
3. **Retrain:** the network has never seen the new cards. Expect days on the office's GPU (agree on a CPU and GPU share with the constructed session first).
4. **Bring the advice back:** remove `advisor_until` from `%APPDATA%\TavernAdvisor\overlay.json` and re-enable the scheduled task "TavernAdvisor Model Sync".

## Where things are

| What | Where |
| --- | --- |
| Code and docs | this repo, branch `bg/client-diff-replay` (not merged into `main`) |
| R7, the last released network | home `data/models/best.pt`; office `~/autotavern/data/models/advisor.pt` and `archive/R7_main1_it5200.pt` |
| main1, to continue training | office `~/autotavern/data/train/main1/last.pt` (it 5200, with the optimizer); the bad-data iterations 5201-5833 are in `badcurve_5201_5833/` |
| plan2 and older networks | office `~/autotavern/data/models/archive/` (plan2_pause_it5553, R6, ...) |
| Overlay | `%LOCALAPPDATA%\TavernAdvisor\Overlay` (logon task "TavernAdvisor Overlay"); settings `%APPDATA%\TavernAdvisor\overlay.json`; the old HDT plugin's DLL in `%APPDATA%\TavernAdvisor\hdt_plugin_backup` |
| Your advice history and flags | `%LOCALAPPDATA%\TavernAdvisor\history.jsonl`, `flagged.jsonl` |
| Scheduled tasks | "TavernAdvisor Overlay" on (idles; no advice from Dec 1); "TavernAdvisor Model Sync" disabled Nov 26 |
| Office | used by the constructed track since Nov 10; the BG supervisor cron there is inert (no active runs in `data/overnight.conf`) |
| Cluster | no BG jobs; archives in `/fs1/projects/benchmarking_PIDS/HearthstoneAdvisor_BG` |

Loose ends, not fixed:
- **Fidelity check:** its last run on the office (Nov 26 15:20) exited with an error. Not looked into.
- **Freeze toggles:** R7 presses Freeze 6-8 times a turn from round 7. The overlay hid them; the training never fixed them.
- **Bob's Buddy disagreements:** 8 combat Hero Powers and 2 trinkets disagree with Bob's Buddy, though none appear in your logs.
