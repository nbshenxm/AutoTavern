"""Live advisor: follows Hearthstone's Power.log and advises at each recruit decision.

At every Options packet of the player's recruit phase it rebuilds the lobby in TavernGym
(advisor.bridge), asks the policy for the turn's plan, keeps the first step only when the client
offers it too, adds combat odds against the next opponent's last seen warband, and writes the
advice to `advice.json` in the live folder (the overlay shows it: plugin/TavernAdvisor.Overlay),
and whether a Battlegrounds game is on to `game.json`. It reads the log only and never acts in
the game.

    python -X utf8 -m advisor.live                      # follow the newest Power.log
    python -X utf8 -m advisor.live --replay PATH        # a recorded log, timed (no waiting)

Policy v0 is TavernGym's scripted bot (docs/ROADMAP.md, M3); a trained network replaces it.
"""

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from hearthstone.enums import CardType, GameTag as T
from hslog import LogParser, packets

import taverngym
from advisor import bridge, genre_hint, decisions, display, logs, meta
from advisor.state import CAT, debug

HS_LOGS = Path(r"D:\Program Files (x86)\Hearthstone\Logs")
# The client's card data (CardDefs.xml, enUS/zhCN) of the live build: 37.0.2 (256589) since Nov 4,
# downloaded from HearthstoneJSON into data/client; the 37.0 copy where that isn't there
CARDS = next((d for d in (Path(__file__).resolve().parents[1] / "data" / "client" / "256589",
                          Path(r"D:\GitHub\Hearthstone_AI_Advisor\data\cards\255790"))
              if (d / "CardDefs.xml").is_file()), Path(r"D:\GitHub\Hearthstone_AI_Advisor\data\cards\255790"))
LIVE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "TavernAdvisor"
MODEL = Path(__file__).resolve().parents[1] / "data" / "models" / "best.pt"
CREATE_GAME = "GameState.DebugPrintPower() - CREATE_GAME"
# A game's end, on a GameState.DebugPrintPower() line (for the overlay's game.json)
GAME_END = "TAG_CHANGE Entity=GameEntity tag=STATE value=COMPLETE"
OPTIONS = "GameState.DebugPrintOptions()"
CHOICES = "GameState.DebugPrintEntityChoices()"
MAX_PLAN = 80  # above the largest turn action cap (GAME_CONFIG), so a plan reaches End Turn
A_MOVE = 196  # taverngym.layout(): the first move action
_L = dict(taverngym.layout())
A_TARGET = _L["A_CHOOSE"]  # the first target / choice action (30)


# ---------------------------------------------------------------------- following the log

class Tracker:
    """Incremental parse of one Power.log: each CREATE_GAME starts a segment with its own
    parser (as advisor.logs.segments); finished top-level packets are exported as they come,
    and a recruit decision is reported once its Options packet is complete."""

    def __init__(self, skins, name="live"):
        self.skins = skins
        self.name = name
        self.segment = -1
        self.parser = None
        self.exporter = None
        self.exported = 0
        self.in_options = False
        self.reported = None
        self.player_id = 0
        self.history = {}  # player_id -> combats of that game so far (across reconnects)
        self.combat = False  # the combat phase is on (the overlay hides the advice)
        self.reported_choice = None  # (segment, choice id) of the last open choice advised
        self.tavern_seen = set()  # Tavern cards seen this game: the lobby's types (bridge)
        # A Battlegrounds game is on (the standalone overlay shows the advice only then; HDT's
        # IsBattlegroundsMatch for the plugin): from its first decision to the game's end, kept
        # across a reconnect's CREATE_GAME
        self.battlegrounds = False

    def feed(self, line):
        """Parse one line; returns a decision ready for advice, or None."""
        out = None
        if GAME_END in line and "GameState.DebugPrintPower()" in line:
            self.battlegrounds = False
        if CREATE_GAME in line:
            self._close_segment()
            self.segment += 1
            logging.disable(logging.WARNING)
            self.parser = LogParser()
            self.exporter = None
            self.exported = 0
            self.tavern_seen = set()
        if self.parser is None:
            return None
        m = re.search(r"DebugPrintGame\(\) - PlayerID=(\d+), PlayerName=(.*)$", line)
        if m and "#" in m.group(2):
            self.player_id = int(m.group(1))
        if "GameState.DebugPrintPower()" in line and "GameEntity tag=BOARD_VISUAL_STATE value=" in line:
            self.combat = line.rstrip().endswith("value=2")
        options = OPTIONS in line or CHOICES in line  # a block of either ends with the next line
        if self.in_options and not options:
            out = self._advance()
        self.parser.read_line(line)
        self.in_options = options
        return out

    def _advance(self):
        if not self.parser.games:
            return None
        tree = self.parser.games[-1]
        if self.exporter is None:
            if not logs.is_bg(tree):
                self.battlegrounds = False
                return None
            meta = {"log": self.name, "segment": self.segment, "build": 0,
                    "player_id": self.player_id}
            self.exporter = decisions.DecisionExporter(tree, self.skins, meta)
            self.battlegrounds = True
        pk = tree.packets
        while self.exported < len(pk):
            p = pk[self.exported]
            if isinstance(p, packets.Block) and not p.ended:
                break
            self.exporter.export_packet(p)
            self.exported += 1
        if self.exported < len(pk):  # a Discover waits inside the block of what caused it
            d = self.open_choice(pk[self.exported])
            if d is not None:
                return self._seen(d)
        d = self.exporter.pending
        hero_offer = d is not None and bridge.choice_options(d)[0] == "hero"
        if d is None or (d["turn"] % 2 == 0 and not hero_offer) or d is self.reported:
            return None
        # Recruit Options, or a choice the bridge can rebuild (a Discover of minions or Tavern
        # spells, Dark Discovery, a trinket offer): they get advice
        if d["kind"] != "options" and bridge.choice_options(d)[0] is None:
            return None
        self.reported = d
        return self._seen(d)

    def _seen(self, d):
        """Note the Tavern's cards (the lobby's types) and attach all seen so far; keep the
        turn's decisions (their chosen options fill in as you act: bridge.build reads what the
        turn did, an armed Living Prison, a Lock and Load minion owed)."""
        self.tavern_seen.update(x["card"] for x in d["state"].get("shop", []) if x.get("card"))
        d["tavern_seen"] = sorted(self.tavern_seen)
        key = (self.segment, d.get("turn"))
        if key != getattr(self, "turn_key", None):
            self.turn_key, self.turn_decisions = key, []
        self.turn_decisions.append(d)
        return d

    def earlier(self, d):
        """The turn's decisions before `d`."""
        out = []
        for x in getattr(self, "turn_decisions", []):
            if x is d:
                break
            out.append(x)
        return out

    def open_choice(self, block):
        """The player's unanswered choice between minions inside an unfinished block (Dark
        Discovery, a Discover card), as a choice decision: the options as the block created
        them, the state as it was before the block. None when there is none."""
        if self.exporter.combat is not None:
            return None
        info, choice = {}, None
        for p in _walk(block):
            if isinstance(p, (packets.FullEntity, packets.ShowEntity)):
                e = info.setdefault(p.entity, {})
                e["card"] = p.card_id or e.get("card")
                e.update({int(t): v for t, v in (p.tags or [])})
            elif isinstance(p, packets.TagChange) and isinstance(p.entity, int):
                info.setdefault(p.entity, {})[int(p.tag)] = p.value
            elif isinstance(p, packets.Choices):
                choice = p
            elif isinstance(p, (packets.SendChoices, packets.ChosenEntities)) and choice is not None \
                    and getattr(p, "id", None) == choice.id:
                choice = None  # answered
        if choice is None or (self.reported_choice == (self.segment, choice.id)):
            return None
        # The heroes offered at the start: their choice stays inside the game's opening block
        # until it is answered, so the exporter never sees it in time
        kinds = {info.get(eid, {}).get(int(T.CARDTYPE)) for eid in choice.choices}
        if kinds == {int(CardType.HERO)} and getattr(choice.type, "name", choice.type) == "MULLIGAN":
            options = [{"eid": eid, "card": self.skins.get(info[eid].get("card"), info[eid].get("card")),
                        "type": "HERO", "zone": "HAND", "pos": i + 1, "owner": "friendly"}
                       for i, eid in enumerate(choice.choices)]
            if not all(o["card"] for o in options):
                return None
            self.reported_choice = (self.segment, choice.id)
            return {**self.exporter.meta, "kind": "choices", "turn": 0, "choice_type": "MULLIGAN",
                    "options": options, "state": self.exporter._recruit_state(), "chosen": None}
        # A trinket offer (rounds 6 and 9): also inside an unfinished block until answered, so
        # the round-6 one never reached the advice; as the offline extractor reports it
        trinket = getattr(CardType, "BATTLEGROUND_TRINKET", None)
        if trinket is not None and kinds == {int(trinket)}:
            options = [{"eid": eid, "card": info[eid].get("card"), "type": "BATTLEGROUND_TRINKET",
                        "zone": "SETASIDE", "pos": 0, "owner": "friendly"} for eid in choice.choices]
            if not all(o["card"] for o in options):
                return None
            self.reported_choice = (self.segment, choice.id)
            return {**self.exporter.meta, "kind": "choices", "turn": self.exporter.game.tags.get(T.TURN, 0),
                    "choice_type": getattr(choice.type, "name", choice.type), "options": options,
                    "state": self.exporter._recruit_state(), "chosen": None}
        options = []
        for eid in choice.choices:
            e = info.get(eid, {})
            if not e.get("card") or e.get(int(T.CARDTYPE)) != int(CardType.MINION):
                return None  # not a choice between minions (trinkets, heroes...)
            ench = [{"card": x["card"], "data": [x.get(int(t), 0) for t in logs.SCRIPT_TAGS]}
                    for x in info.values() if x.get(int(T.ATTACHED)) == eid and x.get("card")]
            options.append({"card": e["card"], "minion": {
                "card": e["card"], "eid": eid, "pos": 0, "atk": e.get(int(T.ATK), 0),
                "hp": e.get(int(T.HEALTH), 0) - e.get(int(T.DAMAGE), 0), "max_hp": e.get(int(T.HEALTH), 0),
                "golden": e.get(int(T.PREMIUM), 0) == 1, "tier": e.get(int(T.TECH_LEVEL), 0),
                "keywords": [k for k, tag in logs.KEYWORD_TAGS.items() if e.get(int(tag))],
                "data": [e.get(int(t), 0) for t in logs.SCRIPT_TAGS], "ench": ench}})
        self.reported_choice = (self.segment, choice.id)
        g = self.exporter.game
        return {**self.exporter.meta, "kind": "choices", "turn": g.tags.get(T.TURN, 0),
                "choice_type": getattr(choice.type, "name", choice.type), "options": options,
                "state": self.exporter._recruit_state(), "chosen": None}

    def combats(self):
        done = self.history.get(self.player_id, [])
        live = self.exporter.combats if self.exporter is not None else []
        return done + live

    def _close_segment(self):
        if self.exporter is not None:
            self.history.setdefault(self.player_id, []).extend(self.exporter.combats)
            self.exporter.combats = []


def _walk(block):
    for p in block.packets:
        yield p
        if isinstance(p, packets.Block):
            yield from _walk(p)


def newest_log(log_dir):
    sessions = sorted(p for p in Path(log_dir).glob("Hearthstone_*") if p.is_dir())
    return sessions[-1] / "Power.log" if sessions else None


# ---------------------------------------------------------------------- advice

def name_of(card, locale):
    c = CAT.get(card) or {}
    return (c.get("name_zh") if locale == "zhCN" else None) or c.get("name") or card


def describe(view, a, locale):
    """An action in the player's words, from the view it is taken in."""
    me = view["me"]
    n = lambda zone, i: name_of(me[zone][i]["id"], locale) if i < len(me[zone]) else f"#{i}"
    if a == 0:
        return "End turn"
    if a == 1:
        return "Refresh"
    if a == 2:
        return "Freeze"
    if a == 3:
        return "Level up"
    if a in (4, 5):
        return "Hero Power" + (" 2" if a == 5 else "")
    if a == 6:
        return "Dark Gift"
    if 8 <= a <= 15:
        return f"Buy {n('shop', a - 8)}"
    if 16 <= a <= 22:
        return f"Sell {n('board', a - 16)}"
    if 23 <= a <= 29:
        return f"Activate {n('board', a - 23)}"
    if 30 <= a <= 45:
        pending = me.get("pending") or {}
        i = a - 30
        if pending.get("kind") == "target":  # entity ids on the warband or in the Tavern
            eids = pending.get("targets") or []
            where = {m.get("eid"): (zone, m["id"]) for zone in ("board", "shop", "hand")
                     for m in me.get(zone, []) if isinstance(m, dict) and "id" in m}
            if i < len(eids) and eids[i] in where:
                zone, card = where[eids[i]]
                return f"Target {name_of(card, locale)}" + (" in the Tavern" if zone == "shop" else "")
            return f"Target #{i + 1}"
        opts = pending.get("options") or []
        if i < len(opts) and isinstance(opts[i], dict) and "id" in opts[i]:
            return f"Choose {name_of(opts[i]['id'], locale)}"
        return f"Choose option {i + 1}"
    if 46 <= a <= 125:
        h, pos = divmod(a - 46, 8)
        return f"Play {n('hand', h)} at position {pos + 1}"
    if 126 <= a <= 195:
        h, t = divmod(a - 126, 7)
        return f"Magnetize {n('hand', h)} onto {n('board', t)}"
    if 196 <= a <= 244:
        m, pos = divmod(a - 196, 7)
        return f"Move {n('board', m)} to position {pos + 1}"
    return f"action {a}"


def plan_turn(g, locale, net=None, allowed=None, script=None):
    """`_plan_once`, re-planned while the plan wastes a buff (`Waste`): a buff on a minion in the
    Tavern ("give another minion +3/+3": the client offers the Tavern's too) that the plan then
    refreshes away or leaves in an unfrozen Tavern at End Turn (Nov 6, Suspicious Prisonguard on
    a Mechagnome Interpreter at 1 gold: the network weighs the Tavern's target like a warband
    one, 41% vs 40%; a Hero Power on Spark Snapper, then Refresh), or a buff on a warband
    minion the plan then sells, or a Freeze the plan then undoes with a Refresh (it replaces a
    frozen Tavern too: the overlay said "Freeze, Refresh"). That step is planned again without
    the wasted action, up to 3 times."""
    forbid = {}
    for _ in range(4):
        out, rows, c, steps, wasted = _plan_once(g, locale, net, allowed, script, forbid)
        if not wasted or net is None or script is not None:
            break
        for step, _ in wasted:
            forbid.setdefault(step, set()).add(steps[step])
    return out, rows, c, steps


def target_buff(view, a, after, zone="shop"):
    """The minion in `zone` ("shop": the Tavern, "board": the warband) that target action `a`
    buffed (its entity id), or None."""
    pending = view["me"].get("pending") or {}
    i = a - A_TARGET
    if pending.get("kind") != "target" or not 0 <= i < len(pending.get("targets") or []):
        return None
    eid = pending["targets"][i]
    before = next((m for m in view["me"][zone] if m.get("eid") == eid), None)
    now = next((m for m in after["me"][zone] if m.get("eid") == eid), None)
    if before is None or now is None or (now.get("golden") and not before.get("golden")):
        return None  # made Golden is not a buff to waste (yours: Greedy Conniver Golden, then sold)
    return eid if (now.get("atk") or 0) + (now.get("hp") or 0) > (before.get("atk") or 0) + (before.get("hp") or 0) else None


def tavern_buff(view, a, after):
    """The Tavern minion action `a` buffed (its entity id), or None."""
    return target_buff(view, a, after, "shop")


class Waste:
    """A plan's buffs that come to nothing, step by step: a buff on a Tavern minion that is then
    refreshed away, or still in an unfrozen Tavern at End Turn (not bought); a buff on a warband
    minion (a target or a Magnetic minion) that is then sold; a Freeze then undone by a Refresh. `wasted`: [(the buff's step, entity id)]; `kinds`: "tavern",
    "board" or "freeze" for each."""

    def __init__(self):
        self.tavern, self.board, self.wasted, self.kinds = {}, {}, [], []
        self.freeze = None  # the step of a Freeze still standing

    def _add(self, found, kind):
        self.wasted += found
        self.kinds += [kind] * len(found)

    def step(self, i, view, a, after):
        me = view["me"]
        if _L["A_BUY"] <= a < _L["A_SELL"] and a - _L["A_BUY"] < len(me["shop"]):
            self.tavern.pop(me["shop"][a - _L["A_BUY"]].get("eid"), None)
        elif _L["A_SELL"] <= a < _L["A_ACTIVATE"] and a - _L["A_SELL"] < len(me["board"]):
            e = me["board"][a - _L["A_SELL"]].get("eid")
            if e in self.board:
                self._add([(self.board.pop(e), e)], "board")
        elif _L["A_MAGNETIZE"] <= a < _L["A_MOVE"]:  # a Magnetic minion onto a warband one: its buff
            t = (a - _L["A_MAGNETIZE"]) % _L["N_BOARD"]
            if t < len(me["board"]):
                self.board[me["board"][t].get("eid")] = i
        elif a == _L["A_FREEZE"]:
            am = after["me"]
            self.freeze = i if (am.get("frozen") or any(m.get("frozen") for m in am["shop"])) else None
        elif a == _L["A_REFRESH"]:  # a Refresh replaces the whole Tavern, frozen or not
            if self.freeze is not None:
                self._add([(self.freeze, None)], "freeze")
                self.freeze = None
            shop = {m.get("eid") for m in me["shop"]}
            self._add([(s, e) for e, s in self.tavern.items() if e in shop], "tavern")
            self.tavern = {}
        elif a == _L["A_END"]:
            shop = {m.get("eid"): m for m in me["shop"]}
            self._add([(s, e) for e, s in self.tavern.items()
                       if e in shop and not (shop[e].get("frozen") or me.get("frozen"))], "tavern")
            self.tavern = {}
        e = target_buff(view, a, after, "shop")
        if e is not None:
            self.tavern[e] = i
        e = target_buff(view, a, after, "board")
        if e is not None:
            self.board[e] = i


def _plan_once(g, locale, net=None, allowed=None, script=None, forbid=None):
    """The policy's actions on a copy until it ends the turn: ([(action, text)], rows, the copy
    at the end, [every action taken]: a run of moves is one entry of the first, all of them in
    the last). With a network, its most likely action at each step; the first step only among
    `allowed` (what the client offers too). Without one, TavernGym's scripted bot. `rows` are
    the overlay's (advisor.display): a target joins the step that asked for it, and a run of
    moves is one "Arrange" step with the warband's order after it. `script`: these actions
    instead (a plan the search chose), then the plan ends. `forbid`: {step: actions not to
    take there}; also returned: the [(step, eid)] of the plan's wasted steps (`Waste`)."""
    from advisor import search
    c = g.copy()
    out, rows, sold, steps = [], [], {}, []
    waste = Waste()
    after = json.loads(c.view(0))
    for step in range(MAX_PLAN):
        if not c.needs_action(0):
            break
        if script is not None and step < len(script) and not after["mask"][script[step]]:
            # The search planned on a copy with what's hidden re-rolled: where its plan asks
            # for something this game doesn't offer, the network goes on from here
            script = None
        if script is not None:
            if step >= len(script):
                break
            a = script[step]
        elif net is None:
            a = c.bot_action(0)
        else:
            from advisor.policy import act
            mask = search.detour_mask(after, sold)  # no "sell X, play X" (search.detour_mask)
            if step == 0 and allowed is not None:
                mask = np.array(allowed) & (mask if mask is not None else True)
            if forbid and step in forbid:
                mask = np.array(after["mask"], bool) if mask is None else np.array(mask, bool)
                keep = mask.copy()
                keep[list(forbid[step])] = False
                if keep.any():
                    mask = keep
            a, _, _ = act(net, c, 0, mask)
        view = after  # one view per step: the last step's result is this one's start
        search.note_sold(view, a, sold)
        text = describe(view, a, locale)
        row = display.row_for(view, a, locale, name_of)
        if row is None:
            display.merge_target(rows, view, a, locale, name_of)
        alt = search.fair_copy(c, 0)  # the same step under another random seed (random_cards)
        c.step(0, a)
        steps.append(int(a))
        after = json.loads(c.view(0))
        waste.step(step, view, a, after)
        chance = random_outcome(view, a, after) or random_cards(alt, a, after)
        if chance:
            # What comes next is the simulator's own roll (a new Tavern, offered cards), not
            # what the game will offer: the plan stops here and the advice updates then
            out.append((a, text))
            if row is not None:
                rows.append(row)
            rows.append(display.chance_row(chance, locale))
            break
        if a >= A_MOVE:
            text = "Arrange: " + ", ".join(name_of(m["id"], locale) for m in after["me"]["board"])
            row = display.arrange_row(after, locale, name_of)
            if out and out[-1][0] >= A_MOVE:
                out[-1] = (a, text)
                rows[-1] = row
                continue
        out.append((a, text))
        if row is not None:
            rows.append(row)
        if a == 0:
            break
    return out, display.collapse(rows, locale), c, steps, waste.wasted


def random_outcome(before, a, after):
    """Whether action `a` leads to something random the plan can't know: "tavern" (a Refresh),
    "choice" (it opened an offer: Dark Discovery, a Discover card, trinkets), else None."""
    if a == 1:
        return "tavern"
    pending = after["me"].get("pending") or {}
    # (answering an offer inside an offer isn't a new roll; answering a target can be: Captain
    # Hooktusk's power targets a minion, then Discovers. Taken for the former, the plan went on
    # to "Choose Deadly Spore", the simulator's own offer, read as a misread Gryphon; Nov 2)
    was = (before["me"].get("pending") or {}).get("kind")
    if pending and pending.get("kind") != "target" and not (30 <= a <= 45 and was not in (None, "target")):
        return "choice"
    return None


def _cards(view):
    me = view["me"]
    return (sorted(h.get("id") or "" for h in me["hand"]), [m.get("id") for m in me["board"]],
            [x.get("id") for x in me["shop"]])


def random_cards(alt, a, after):
    """"cards" when action `a` gave the player cards at random ("get a random Volumizer", Auto
    Reveille): `alt`, the game before the step under another random seed, ends with other cards
    in hand, warband or Tavern than `after`; the plan stops there (what comes is the game's own
    draw). None otherwise."""
    try:
        alt.step(0, a)
    except ValueError:
        return None
    return "cards" if _cards(json.loads(alt.view(0))) != _cards(after) else None


ARRANGE = {"n": 200, "min_gain": 0.04, "rounds": 3}


def arrange(g):
    """A better order of the player's warband against the next opponent's last seen warband:
    swaps, each judged by `n` simulated combats on the same seeds (the score: win minus loss),
    kept while one helps. (game with the warband in that order, score before, after), or None
    when the next opponent's warband was never seen or no order gains `min_gain`."""
    v = json.loads(g.view(0))
    nxt = next((o for o in v["opponents"] if o.get("is_next_opponent")), None)
    if nxt is None or not nxt.get("seen_board") or len(v["me"]["board"]) < 2:
        return None
    st = json.loads(g.state_json())
    board = st["players"][0]["board"]

    def game_with(order):
        st["players"][0]["board"] = [board[i] for i in order]
        return taverngym.Game.from_json(json.dumps(st))

    def score(order):
        r = debug(game_with(order), cmd="combat_preview", a=0, b=nxt["id"], n=ARRANGE["n"])
        return r["win_a"] - r["win_b"]

    order = list(range(len(board)))
    base = best = score(order)
    for _ in range(ARRANGE["rounds"]):
        found = None
        for i in range(len(order)):
            for j in range(i + 1, len(order)):
                cand = order[:]
                cand[i], cand[j] = cand[j], cand[i]
                s = score(cand)
                if s > best + 1e-9:
                    best, found = s, cand
        if found is None:
            break
        order = found
    if best - base < ARRANGE["min_gain"]:
        return None
    return game_with(order), base, best


def combat_odds(g, n=300):
    """Win / tie / loss against the next opponent's last seen warband, or None."""
    v = json.loads(g.view(0))
    nxt = next((o for o in v["opponents"] if o.get("is_next_opponent")), None)
    if nxt is None or not nxt.get("seen_board"):
        return None
    r = debug(g, cmd="combat_preview", a=0, b=nxt["id"], n=n)
    hero = nxt.get("hero")
    return {"win": r["win_a"], "tie": r["tie"], "loss": r["win_b"],
            "damage_dealt": r["avg_damage_by_a"], "damage_taken": r["avg_damage_by_b"],
            "opponent": (hero or {}).get("id") if isinstance(hero, dict) else hero,
            "seen_turn": nxt.get("seen_turn")}


# The hero pick: public data first (Firestone's average placement of players who picked the
# hero), the network's own estimate beside it; this share of the score is the public number's
# until our estimates prove themselves (EXPERIMENTS.md)
HERO_PUBLIC_WEIGHT = 0.7


def hero_ranking(g, net):
    """The heroes offered at the start, or the trinkets of a trinket offer, best first:
    [{index, card, public, ours, score}] with `public` the average placement of players who
    picked it (None when unknown) and `ours` the network's expected placement after picking it
    (its value at the next recruit decision). The score weighs public HERO_PUBLIC_WEIGHT: the
    network alone took the trinket with the worst public placement in 3 of 4 offers checked."""
    from advisor import search
    v = json.loads(g.view(0))
    pend = v["me"]["pending"] or {}
    options = pend.get("options") or []
    if pend.get("kind") != "hero" and not options:
        return []
    choose = v["actions"]["CHOOSE"]
    stats = display.public_stats()
    out = []
    for i, o in enumerate(options):
        card = o.get("id") if isinstance(o, dict) else o
        g2 = g.copy()
        g2.step(0, choose + i)
        for _ in range(64):  # the others pick too; then the first recruit turn
            waiting = [p for p in range(1, g2.num_players) if g2.needs_action(p)]
            if g2.needs_action(0) or not waiting:
                break
            for p in waiting:
                g2.step(p, g2.bot_action(p))
        ours = None
        if g2.needs_action(0):
            _, value = search._policy(net, g2, 0)
            ours = 1 + 3.5 * (1 - float(value))
        public = (stats.get(card) or {}).get("place")
        known = [x for x in (public, ours) if x is not None]
        score = (HERO_PUBLIC_WEIGHT * public + (1 - HERO_PUBLIC_WEIGHT) * ours
                 if public is not None and ours is not None else (known[0] if known else 9.0))
        out.append({"index": i, "card": card, "public": public, "ours": ours, "score": score})
    return sorted(out, key=lambda h: h["score"])


COMPS = []  # meta comps (advisor.meta), loaded by main
SEARCH = {"k": 0, "temperature": 1.0}  # plan search (advisor.search): k sampled plans, 0 = off
# The overlay shows the next step only, and a second one when the search scores its best plan
# within this much of the best (the value is the expected placement reward, 1st = 1, 8th = -1:
# 0.03 is about a tenth of a place)
CLOSE = 0.03


# Without the plan search (SEARCH k = 0): the network's second most likely first step, when it
# is at least this share as likely as the step it chose
CLOSE_PROB = 0.5


def policy_second(g, net, allowed, first):
    """The network's second most likely first step (another card, not the same card at another
    position) as a one-step plan, when it is at least CLOSE_PROB as likely as `first`."""
    from advisor.policy import act
    L = dict(taverngym.layout())
    step = lambda a: ("play", (a - L["A_PLAY"]) // L["N_POS"]) if L["A_PLAY"] <= a < L["A_MAGNETIZE"] else a
    _, p, _ = act(net, g, 0, np.array(allowed) if allowed is not None else None)
    order = np.argsort(-p)
    p_first = p[first]
    for a in order:
        a = int(a)
        if p[a] <= 0 or p[a] < CLOSE_PROB * p_first:
            return None
        if step(a) != step(first):
            return [a]
    return None


def second_option(candidates, first):
    """The best candidate plan (search.best_plan's) that starts with another step than `first`,
    when it scores within CLOSE of the best; None otherwise. (A card played at another position
    is the same step.)"""
    L = dict(taverngym.layout())
    step = lambda a: ("play", (a - L["A_PLAY"]) // L["N_POS"]) if L["A_PLAY"] <= a < L["A_MAGNETIZE"] else a
    best = {}
    for acts, v in candidates:
        if acts and v is not None and (step(acts[0]) not in best or v > best[step(acts[0])][0]):
            best[step(acts[0])] = (v, acts)
    if step(first) not in best:
        return None
    others = sorted((x for a, x in best.items() if a != step(first)), key=lambda x: -x[0])
    if others and best[step(first)][0] - others[0][0] <= CLOSE:
        return list(others[0][1])
    return None


def advise(d, combats, locale="enUS", net=None, policy_name="scripted bot (v0)", earlier=()):
    t0 = time.perf_counter()
    g, gaps = bridge.build(d, bridge.game_combats(combats, d) if combats else (), earlier=earlier)
    mask = json.loads(g.view(0))["mask"]
    if d["kind"] == "choices":  # a Discover: the real options are the pending choice
        client, allowed = set(), [bool(x) for x in mask]
    else:
        client = bridge.client_actions(d)
        allowed = bridge.allowed_mask(mask, d)
    script, candidates = None, []
    kind, offered = bridge.choice_options(d)
    heroes = hero_ranking(g, net) if kind in ("hero", "trinket") and net is not None else []
    if heroes:  # the hero or trinket pick: public data and the network's estimate (hero_ranking)
        script = [json.loads(g.view(0))["actions"]["CHOOSE"] + heroes[0]["index"]]
    elif net is not None and SEARCH["k"] > 0:
        from advisor import search
        script, _, candidates = search.best_plan(g, net, 0, allowed, SEARCH["k"], SEARCH["temperature"])
        policy_name += f", plan search over {SEARCH['k'] + 1}"
    plan, rows, after, steps = plan_turn(g, locale, net, allowed, script)
    arranged = None
    if net is not None and d["kind"] == "options" and plan and plan[-1][0] == 0:
        # The plan ends the turn: before it, the order that does best against the next
        # opponent's last seen warband, when it clearly beats the planned one
        arranged = arrange(after)
        if arranged is not None:
            after = arranged[0]
            row = display.arrange_row(json.loads(after.view(0)), locale, name_of)
            row["note"] = display.t(locale, "arrange_gain", before=arranged[1], after=arranged[2])
            end = [i for i, r in enumerate(rows) if r.get("verb") == display.t(locale, "end")]
            rows.insert(end[-1] if end else len(rows), row)
            for n, r in enumerate(rows, 1):
                r["n"] = n
    # What the overlay shows: the next step, and a close second (second_option) after an "or"
    shown = rows[:1]
    alt = None
    if plan and d["kind"] == "options":
        alt = (second_option(candidates, plan[0][0]) if candidates
               else policy_second(g, net, allowed, plan[0][0]) if net is not None else None)
    if alt is not None and shown:
        _, alt_rows, _, _ = plan_turn(g, locale, net, allowed, alt)
        if alt_rows:
            shown.append({**alt_rows[0], "n": 2, "label": display.t(locale, "or")})
    warnings = sorted(set(gaps))
    first = plan[0] if plan else None
    if first is not None and net is None:
        k = bridge.action_kind(first[0])
        if k is not None and k not in client:
            warnings.append("the first step is not offered by the client")
    odds_now, odds_after = combat_odds(g), combat_odds(after)
    turn = (d["turn"] + 1) // 2
    me = d["state"]["friendly"]
    owned = [m["card"] for m in me["board"]] + [h.get("card") for h in bridge.hand_cards(me)]
    comp = meta.closest([c for c in owned if c], COMPS)
    # (the genre is no longer a note: the genre panel below, advisor.genre_hint)
    notes = [x for x in (display.odds_note("now", odds_now, locale, turn),
                         display.odds_note("after", odds_after, locale, turn)) if x]
    # The lineup shows the warband as the plan leaves it: say so where a planned step changes a
    # minion's stats (a Prisonguard Activate on a Roaring Recruiter showed it 5/11 while it was
    # 2/8 on your board: Nov 4)
    now = {m["eid"]: m for m in json.loads(g.view(0))["me"]["board"]}
    changed = [f"{name_of(m['id'], locale)} {now[m['eid']]['atk']}/{now[m['eid']]['hp']} → {m['atk']}/{m['hp']}"
               for m in json.loads(after.view(0))["me"]["board"]
               if m["eid"] in now and (now[m["eid"]]["atk"], now[m["eid"]]["hp"]) != (m["atk"], m["hp"])]
    if changed and d["kind"] == "options":
        notes.append(display.t(locale, "planned_stats", items=", ".join(changed[:4])))
    if arranged is not None:
        notes.append(display.t(locale, "arrange") + ": " + display.t(locale, "arrange_gain", before=arranged[1],
                                                                    after=arranged[2]))
    if heroes and kind == "hero":
        notes.insert(0, display.hero_note(heroes, locale, name_of))
    elif kind in ("hero", "trinket"):
        note = display.offer_note(offered, locale, name_of)
        if note:
            notes.insert(0, note)
    advice = {
        "display": {"title": display.t(locale, "title", turn=turn), "subtitle": policy_name,
                    "style": "normal", "rows": shown, "notes": notes, "warnings": warnings,
                    # The warband as the plan leaves it, left to right (the overlay's lineup panel)
                    "lineup": [display.lineup_entry(m, locale, name_of)
                               for m in json.loads(after.view(0))["me"]["board"]]
                    if d["kind"] == "options" else [],
                    # A few genres with a recommendation share and the cards each needs most
                    "genres": genre_hint.hints(d, combats or (), locale, name_of)
                    if d["kind"] == "options" else []},
        "turn": turn,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "phase": "recruit",
        "policy": policy_name,
        "action": first[1] if first else None,
        "plan": [t for _, t in plan],
        "odds_now": odds_now,
        "odds_after_plan": odds_after,
        "comp": comp,
        "gold": d["state"]["friendly"].get("gold"),
        "warnings": warnings,
    }
    # Where the plan leaves the turn (advisor.audit_play: ending with Gold that could still buy),
    # read just before its End Turn: after it nothing is legal any more
    end = json.loads(after.view(0))
    if plan and plan[-1][0] == 0:
        pre = g.copy()
        for x in steps[:-1]:  # (every move: the plan's Arrange entry keeps only the last)
            pre.step(0, x)
        end_view = json.loads(pre.view(0))
    else:
        end_view = end
    em = end_view["mask"]
    advice["gold_left"] = end_view["me"]["gold"]
    advice["could_spend"] = bool(em[1] or any(em[8:16]))  # Refresh or a buy still legal
    # (advisor.review: the plan's actions, the warband before and after, cards it loses)
    advice["actions"] = steps
    advice["arranged"] = arranged is not None  # (the order found by arrange: not in `actions`)
    start = json.loads(g.state_json())["players"][0]["stats"].get("cards_lost", 0)
    advice["cards_lost"] = json.loads(after.state_json())["players"][0]["stats"].get("cards_lost", 0) - start
    advice["stats_before"] = sum(m["atk"] + m["hp"] for m in json.loads(g.view(0))["me"]["board"])
    advice["stats_after"] = sum(m["atk"] + m["hp"] for m in end["me"]["board"])
    advice["ms"] = round((time.perf_counter() - t0) * 1000)
    return advice


def record(advice, d, live_dir):
    """Append the advice with what it was based on (the slots as the log showed them) to
    history.jsonl, so a reported problem ("turn 6, row 2 said H3") can be traced."""
    me = d["state"]["friendly"]
    seen = {"log": d.get("log"), "segment": d.get("segment"), "game_turn": d.get("turn"),
            "kind": d.get("kind"), "gold": me.get("gold"),
            "tavern": [x["card"] for x in d["state"].get("shop", [])],
            "hand": [h.get("card") for h in bridge.hand_cards(me)],
            "board": [m["card"] for m in me["board"]],
            "offer": [o.get("card") for o in d.get("options", [])] if d.get("kind") == "choices" else None}
    try:
        with open(live_dir / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"advice": advice, "seen": seen}, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the history is for diagnosis only


def publish(advice, live_dir):
    live_dir.mkdir(parents=True, exist_ok=True)
    tmp = live_dir / "advice.json.tmp"
    tmp.write_text(json.dumps(advice, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, live_dir / "advice.json")


def publish_game(battlegrounds, log, live_dir):
    """game.json: whether a Battlegrounds game is on (Tracker.battlegrounds). The standalone
    overlay (plugin/TavernAdvisor.Overlay; HDT ends plugins on Nov 30, 2026) shows the advice
    only then, as HDT's IsBattlegroundsMatch did for the plugin."""
    live_dir.mkdir(parents=True, exist_ok=True)
    tmp = live_dir / "game.json.tmp"
    tmp.write_text(json.dumps({"battlegrounds": bool(battlegrounds), "log": log,
                               "time": datetime.now().isoformat(timespec="seconds")}),
                   encoding="utf-8")
    os.replace(tmp, live_dir / "game.json")


# ---------------------------------------------------------------------- modes

def replay(path, skins, locale, live_dir=None, limit=None, policy=(None, "scripted bot (v0)")):
    """Feed a recorded log as if live; advice at every recruit decision, timed."""
    tr = Tracker(skins, name=Path(path).parent.name)
    times, n = [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            d = tr.feed(line)
            if d is None:
                continue
            a = advise(d, tr.combats(), locale, *policy, earlier=tr.earlier(d))
            times.append(a["ms"])
            n += 1
            if live_dir:
                publish(a, live_dir)
            if n <= 3 or n % 50 == 0:
                print(f"turn {a['turn']}: {a['action']} | plan {a['plan'][:4]} | odds {a['odds_after_plan']} | {a['ms']} ms {a['warnings'][:2]}", flush=True)
            if limit and n >= limit:
                break
    times.sort()
    if times:
        print(f"{n} decisions advised; ms median {times[len(times) // 2]}, 95% {times[int(len(times) * 0.95)]}, max {times[-1]}")
    return n, times


def follow(log_dir, skins, locale, live_dir, poll=0.1, policy=(None, "scripted bot (v0)")):
    path, tr, offset, rest = None, None, 0, b""
    game_shown = None  # the game.json last written (publish_game)
    while True:
        newest = newest_log(log_dir)
        if newest != path and newest is not None:
            path, tr, offset, rest = newest, Tracker(skins, name=newest.parent.name), 0, b""
            print(f"following {path}", flush=True)
        if tr is not None and (tr.battlegrounds, tr.name) != game_shown:
            try:
                publish_game(tr.battlegrounds, tr.name, live_dir)
                game_shown = (tr.battlegrounds, tr.name)
            except OSError:
                pass  # tried again on the next pass
        if path is None or not path.exists():
            time.sleep(1.0)
            continue
        try:
            with open(path, "rb") as f:  # opened per read: Hearthstone must be able to rename it
                f.seek(offset)
                data = f.read()
        except OSError:
            data = b""
        if len(data) == 0:
            time.sleep(poll)
            continue
        offset += len(data)
        *lines, rest = (rest + data).split(b"\n")
        latest, was_combat = None, tr.combat
        for raw in lines:
            d = tr.feed(raw.decode("utf-8", errors="replace") + "\n")
            if d is not None:
                latest = d
        if tr.combat and not was_combat:
            publish({"phase": "combat", "generated_at": datetime.now().isoformat(timespec="seconds")},
                    live_dir)
        if latest is not None and not tr.combat:  # only the newest decision matters after a burst
            try:
                current = policy.get() if isinstance(policy, Policy) else policy
                advice = advise(latest, tr.combats(), locale, *current, earlier=tr.earlier(latest))
                publish(advice, live_dir)
                record(advice, latest, live_dir)
            except Exception as e:  # keep following; the next decision tries again
                print(f"advice failed: {type(e).__name__}: {e}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="a recorded Power.log instead of following the live one")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--log-dir", default=str(HS_LOGS))
    ap.add_argument("--cards", default=str(CARDS), help="client dir with CardDefs.xml")
    ap.add_argument("--live-dir", default=str(LIVE_DIR))
    ap.add_argument("--locale", default="enUS", choices=["enUS", "zhCN"])
    ap.add_argument("--log-file", help="write output here (the plugin runs pythonw, no console)")
    ap.add_argument("--search", type=int, default=0, metavar="K",
                    help="plan search over the greedy plan and K sampled ones (0: off, the default "
                    "since Nov 1: it plays no better than the network alone, the teacher test in "
                    "docs/EXPERIMENTS.md, and with big3 it takes 2 s an advice instead of 0.3)")
    ap.add_argument("--model", default=str(MODEL),
                    help="policy network (advisor.train checkpoint); the scripted bot without one")
    a = ap.parse_args()
    if a.log_file:
        Path(a.log_file).parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(a.log_file, "a", encoding="utf-8", buffering=1)
    skins = logs.skin_parents(a.cards)
    SEARCH["k"] = a.search
    meta.fetch()
    COMPS[:] = meta.comps()
    policy = Policy(a.model)
    if a.replay:
        replay(a.replay, skins, a.locale, Path(a.live_dir) if a.limit else None, a.limit,
               policy.get())
    else:
        follow(a.log_dir, skins, a.locale, Path(a.live_dir), policy=policy)


class Policy:
    """The network at `path`, reloaded when the file changes (the model sync replaces it while
    the advisor runs); the scripted bot while there is none."""

    def __init__(self, path):
        self.path = Path(path) if path else None
        self.version = None
        self.current = (None, "scripted bot (v0)")

    def get(self):
        try:
            version = self.path.stat().st_mtime_ns if self.path else None
        except OSError:
            version = None
        if version != self.version:
            self.version = version
            try:
                self.current = load_policy(self.path)
            except Exception as e:  # a half-copied file: keep the previous network, retry later
                print(f"could not load {self.path}: {type(e).__name__}: {e}", flush=True)
                self.version = None
        return self.current


def load_policy(path):
    """(network, name) from a checkpoint, or (None, the scripted bot's name)."""
    if not path or not Path(path).is_file():
        return None, "scripted bot (v0)"
    from advisor.policy import load
    net, ck = load(path)
    ev = ck.get("gate") or ck.get("eval") or {}
    name = ck.get("label") or f"early network, it {ck.get('iteration', '?')}"
    if ev and not ck.get("label"):
        name += f" (place {ev.get('mean_place')} vs bots, {ev.get('n')} games)"
    print(f"policy: {name}", flush=True)
    return net, name


if __name__ == "__main__":
    sys.exit(main())
