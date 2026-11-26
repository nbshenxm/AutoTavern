# Now

Short and current: the progress page shows the first three "Next up" items at the top. Goal: 14k+
MMR (master play). Releases: [ROADMAP.md](ROADMAP.md#releases-from-2026-10-31); training:
[TRAINING_PLAN.md](TRAINING_PLAN.md); simulator: [AUDIT.md](AUDIT.md).

**Archived (Nov 26): see [WRAPUP.md](WRAPUP.md).** The advice switches itself off on Dec 1 (Season 15); the hourly model sync is disabled. **Paused (Nov 10, your decision).** The advisor stays on R7 (main1 it 5200); no BG job runs on the office, which is the constructed track's for now. Why: main1's gains in the simulator are shrinking (R3->R6 took 1,400 iterations for -0.18 places, R6->R7 3,800 for -0.19), they are measured only against our own networks and bots, and the known gap to master play (tribe commitment in the mid-game) is widening (on-tribe buys R6 36%, R7 22%, you 58%); every experiment aimed at it failed, plan2's plan effect faded by it 5000. A restart needs a new way to measure strength against human-level play or a new idea for the commitment gap, not more of the same training.

## Running

- (none) The office supervisor cron stays, with no active runs in data/overnight.conf; the home hourly sync keeps the progress page

## To restart

- [ ] Saved: main1 data/train/main1/last.pt = it 5200 (with the optimizer; 5201-5833 in badcurve_5201_5833), plan2 data/models/archive/plan2_pause_it5553.pt; R6 and R7 in data/models/archive. Before starting anything on the office, message the constructed session and agree on CPUs (scripts/office/bg_cpus.sh)

## Later

- [ ] Type commitment (on-type buys 35%, you 62-69%)
- [ ] Training speed: observe only the slots that act (about 4 s of a 72 s iteration); Freeze toggles are 6% of mid/late decisions (15-20% of turns hit the cap of 10; the advice has had none since Oct 31)
- [ ] Bob's Buddy disagreements: 8 combat Hero Powers and 2 trinkets (none in your logs)
- [ ] A Hero Power exam; a rating ladder and league

## Done (Nov 26)

- [x] **Archived:** the advice off from Dec 1 00:00 (overlay.json `advisor_until`; Season 15 brings 162 cards the simulator and network don't know), the "TavernAdvisor Model Sync" task disabled, the wrap-up written (docs/WRAPUP.md)
- [x] **The advice has its own overlay** (HDT ends plugins on Nov 30): plugin/TavernAdvisor.Overlay, installed and started at logon; same look and settings as the plugin, Ctrl+Shift+B to flag; the HDT plugin retired (its DLL kept as a backup). First real game with it still to come

## Done (Nov 10)

- [x] **Project paused** (your decision): plan2 stopped at it 5553 after its plan_check at it 5000 (the plan effect faded: plan minions at round 8 +0.11 ± 0.17, was +0.58; planned seats place worse); main1 stays at it 5200; the office handed to the constructed track
- [x] Office split from plan2's end (Nov 12 20:00, your choice): BG on CPUs 0-7, the constructed track on 8-23 (scripts/office/bg_cpus.sh switches by itself)
- [x] plan2 it 5000 vs main1 it 5001: **level overall** (gate -0.056 ± 0.046), **better against the library's real warbands** (-0.185 ± 0.062), level on your positions (-0.007 ± 0.069); on-tribe buys on your positions not visibly moved. plan2 runs on to its end

## Done (Nov 9)

- [x] **R7 released (your OK): main1 it 5200 is the advisor's network** (-0.194 ± 0.033 vs R6); the overlay picks the file up by itself, the Freeze fix at the advisor's next start
- [x] **R7 check complete: main1 it 5200 beats R6** (gate -0.194 ± 0.033 on clean data, audit -0.200 ± 0.076, mostly made in rounds 6-9). It buys on-tribe less (22% vs R6 36%, you 58%) and its value no longer prefers your play (43% vs R6 70%); the advice's plan shows Freeze toggles across other steps as one Freeze or none

- [x] Data bug found and fixed: since Nov 8 20:20 the office's top-1% hero stats had no warband curve (a bad Firestone download), so the library opponents weren't scaled and there were no comp starts (training place 4.5 -> 3.2). The download now keeps the last good copy; training and gates refuse to run without the curve. main1's last 633 iterations (5200-5833) were trained on it
- [x] plan2 at 850 iterations: **the plans became real** (planned seats build their tribe: 2.06 vs 1.47 minions at round 8, place no worse); moved to the office (main1 paused, your OK)

## Done (Nov 8)

- [x] The Freeze test (partial, 387 frozen turns): R6's Freeze habit neither pays nor costs (+0.10 ± 0.09 places): no Freeze guardrail
- [x] plan1 at 1,000 iterations: **the plans weren't followed** (11.8% vs 12.8% unplanned), level with main1 on your positions (audit -0.18 ± 0.12, gate -0.00 ± 0.08), worse on the library (+0.19 ± 0.07): stopped for plan2 (your OK)
- [x] Plan picker fix: it compares each plan's value plus its potential (the shaping makes the learned value the return less it); advisor.plan_check written

## Done (Nov 7)

- [x] spec1 stopped (no gain at 8 h and 24 h); the disagreement audit: one decision at a time R6 is as good as you under its own follow-through: the gap is a local optimum (your committed style), so plan1

- [x] Advice guardrails (live.Waste), from the mistake audit and your logs: no buff on a Tavern minion it then refreshes away or leaves (3-4% of turns), no buff on a minion it then sells (up to 2.4%), no Freeze undone by a Refresh; 1% of plans change, each as intended (from the advisor's next start)

## Done (Nov 6)

- [x] **R6 released (your OK): main1 it 1400 is the advisor's network** (-0.182 ± 0.020 vs R3); the runs keep R3 as their opponent (the advisor's file is now apart: data/models/advisor.pt on the office)

- [x] Your report: the advice buffed a Tavern minion it couldn't buy (Suspicious Prisonguard on a Mechagnome Interpreter at 1 gold). The client allows Tavern targets, but the network weighs them like warband ones (41% vs 40%; main1 29%) and you never use them (0 of 11). The plan now re-plans a buff on a Tavern minion it neither buys nor freezes (from the next advisor start)

- [x] wide1 (twice the feed-forward width) vs main1 at the same iteration: **a tie** (audit -0.008 ± 0.075; gate +0.048 ± 0.035), scaling and the exams the same: capacity isn't the limit; spec1 stays narrow
- [x] spec1 3x faster loading of your positions: 155 -> 72 s an iteration

## Done (Nov 5)

- [x] main1 at 22 h: -0.189 ± 0.024 vs R3 (still climbing); keeping the tribe forced on it: worse in every lobby (+0.30..+0.45); the lessons of every run written into the plan (no more variants of failed ideas)
- [x] Buy audit: offered an on-tribe minion in rounds 7-9, main1 takes it 35% of the time (you 72%, R3 44%) and sells on-tribe ones more: it doesn't value the synergy
- [x] comp2 (twice the comps' midgame starts): worse than main1 (+0.133 ± 0.043), scaling unchanged; stopped for wide1
- [x] Why main1 doesn't move toward your play: one Upgrade pays it in no lobby (+0.05..+0.14), and its value head is right about it (your mid-game End Turn ends no better under its play-on). The gap is its own mid-game play: what it buys and keeps in rounds 5-9
- [x] Audit, main1 vs R3: its gain is efficiency in R3's own style; levelling, tribe commitment and the engine unchanged (Upgrade probability 1e-6..1e-13 at your positions)

- [x] main1 12 h: -0.097 ± 0.020 against R3 on every suite (your positions -0.10, library -0.10, fresh -0.09)
- [x] Opening rules in realistic lobbies: still worse (+0.18, +0.19); forcing tempo onto R3 is off the queue
- [x] main1 4 h: the first gate pass since R3; act1 at 4 seeds: -0.051 ± 0.017, also better than R3
- [x] main1 faster: bfloat16 collection, 81 → 68 s an iteration (chunk 512 was slower on the office's GPU); `--overlap` dropped (unstable)

## Done (Nov 4)

- [x] Simulator: legality 100% of your decisions, early carry 0.69x -> 0.87x, combats attack by attack 54.9% -> 57.7% (AUDIT.md: about 15 fixes)
- [x] act1 end: even with R3 (-0.05 ± 0.03), late1: worse (+0.19); neither ships
- [x] Training plan: one mainline plus one experiment, the champion ladder on the progress page
