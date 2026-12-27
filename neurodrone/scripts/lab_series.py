#!/usr/bin/env python3
"""The two series with the complete system, one run after the other: says what to set up, starts scripts/fly_mission.py with the right options, asks afterwards what no log can know,
and keeps the list. [JETSON, window 2, inside `screen`]

    python scripts/lab_series.py carried            # stage 4a: camera and Jetson in your hands, 21 runs
    python scripts/lab_series.py flights            # stage 8: the real drone, 36 flights (--repeats 2: 24)
    python scripts/lab_series.py flights --list     # what is done and what is left
    python scripts/lab_series.py flights --again 7  # run 7 once more; the old one stays, marked as not valid
    python scripts/analyze_lab.py ~/nd_results/stage8     # tables and figure, at any time

carried   3 objects x {free way, pole in the way} x object {in front, at your right-hand side, behind you} = 18 runs, and 3 with an object that is not in the room
flights   the same 18 cases, each once with the sweep and once with the active search, directly after each other and in changing order. So the two are compared under the same light,
          battery and set-up. --repeats 2 leaves out the flights with the object at the side

The list is made at the first call (<out>/plan.json) and stays as it is, with the options: all runs of a series must be flown with the same settings. Stop at any time with q; the same
command goes on where it stopped. Every run has its folder with the log, the VLM's pictures and notes.json (your answers)."""
import _path  # noqa: F401
import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time

import fly_mission as fm
from analyze_flights import one

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS, ABSENT = ("the black box", "the cardboard box", "the wooden chair"), "the yellow ball"
STARTS = {"front": "the camera looks towards {t}", "right": "{t} is at the right-hand side", "behind": "{t} is behind"}
OUT = dict(carried="~/nd_results/stage4a", flights="~/nd_results/stage8")


def make_plan(series: str, repeats: int = 3, targets=TARGETS, absent: str = ABSENT):
    """The runs in their order. Little has to be moved between two runs: first all runs to one object, there first the free way."""
    starts = ["front", "right", "behind"] if repeats == 3 else ["front", "behind"]
    runs, k = [], 0
    for i, target in enumerate(targets):
        for way in ("free", "pole"):
            for start in starts:
                # which search goes first changes from pair to pair, evenly over the directions, the ways and the objects
                pair = ("active",) if series == "carried" else ("sweep", "active") if (k + i) % 2 == 0 else ("active", "sweep")
                k += 1
                runs += [dict(target=target, way=way, start=start, search=s) for s in pair]
    if series == "carried":
        runs += [dict(target=absent, way="absent", start=s, search="active") for s in starts]
    for n, r in enumerate(runs, 1):
        short = r["target"].replace("the ", "").replace(" ", "_")
        r.update(nr=n, name="_".join([f"{n:02d}", short, r["way"]] + ([r["start"]] if r["way"] != "absent" else []) + ([r["search"]] if series == "flights" else [])))
    return runs


def set_up(r: dict, series: str) -> list:
    """What has to be done before this run, in words."""
    who = "Lay the board on the start mark" if series == "carried" else "Put the drone on the start mark"
    if r["way"] == "absent":
        return [f"{r['target']} must NOT be in the room. The other objects stay where they are. No pole.", f"{who}, looking into the room."]
    out = [f"The object is {r['target']}, 4 to 5 m from the start mark." if series == "carried" else f"The object is {r['target']}, 3 to 4 m from the start mark, inside the fence.",
           "The POLE stands on the straight line from the mark to the object, about half way (at least 2 m from the mark)." if r["way"] == "pole" else "NO pole: the straight way is free."]
    return out + [f"{who} so that " + STARTS[r["start"]].format(t=r["target"]) + "."]


def options_of(r: dict, series: str, folder: str, more: str) -> list:
    a = ["carry", "--no-px4", "--phone"] if series == "carried" else ["mission", "--wifi-off"]
    return a + ["--instruction", r["target"], "--search", r["search"], "--no-questions", "--note", r["name"], "--out", folder] + shlex.split(more)


def yes_no(ask, say, question: str) -> bool:
    while True:
        t = ask(question + " (y/n): ").strip().lower()
        if t[:1] in ("y", "n"):
            return t[0] == "y"
        say("y or n, please")


def ask_notes(r: dict, outcome: str, series: str, ask, say) -> dict:
    """What the log cannot know."""
    n = dict(right_object=None, tape_m=None, touched=None, remark="")
    if outcome.startswith("arrived"):
        if r["way"] == "absent":
            n["right_object"] = False
            n["remark"] = "went to: " + ask("It went to something although the object is not there. To what? ").strip()
        else:
            n["right_object"] = yes_no(ask, say, f"Is it {r['target']} that it went to?")
        n["tape_m"] = fm.ask_tape(ask, say, "carry" if series == "carried" else "mission")
    n["touched"] = yes_no(ask, say, "Was anything touched (pole, object, wall, net, person)?")
    more = ask("Anything special? (Enter: no) ").strip()
    n["remark"] = "; ".join(x for x in (n["remark"], more) if x)
    say("Does this run count? n ONLY when the set-up was wrong (wrong place, somebody in the way, a cable out), never because the result is bad.")
    n["valid"] = yes_no(ask, say, "Does it count?")
    if not n["valid"]:
        n["remark"] = "; ".join(x for x in (n["remark"], "does not count: " + ask("What was wrong with the set-up? ").strip()) if x)
    return n


class Series:
    def __init__(self, series: str, out: str, repeats: int = 3, targets=TARGETS, absent=ABSENT, options: str = "", ask=input, say=print, run=None):
        self.series, self.out, self.ask, self.say = series, os.path.abspath(os.path.expanduser(out)), ask, say
        self.run = run or self._run
        path = os.path.join(self.out, "plan.json")
        if os.path.exists(path):
            with open(path) as f:
                self.plan = json.load(f)
            if options and options != self.plan["options"]:
                raise SystemExit(f"this series was begun with the options {self.plan['options']!r}. Other settings need a new series: --out {self.out}_b")
        else:
            os.makedirs(self.out, exist_ok=True)
            self.plan = dict(series=series, made=time.strftime("%Y-%m-%d %H:%M"), options=options, runs=make_plan(series, repeats, targets, absent))
            with open(path, "w") as f:
                json.dump(self.plan, f, indent=1)

    def folder(self, r) -> str:
        return os.path.join(self.out, r["name"])

    def notes(self, r):
        try:
            with open(os.path.join(self.folder(r), "notes.json")) as f:
                return json.load(f)
        except OSError:
            return None

    def left(self) -> list:
        return [r for r in self.plan["runs"] if self.notes(r) is None]

    def put_aside(self, r, word: str) -> None:
        k = 1
        while os.path.exists(f"{self.folder(r)}_{word}{k}"):
            k += 1
        if os.path.exists(self.folder(r)):
            os.rename(self.folder(r), f"{self.folder(r)}_{word}{k}")

    @staticmethod
    def _run(args) -> int:
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "fly_mission.py"), *args])
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is for the flight program: land. This one goes on and asks its questions
        try:
            return p.wait()
        finally:
            signal.signal(signal.SIGINT, old)

    def show(self) -> None:
        for r in self.plan["runs"]:
            n = self.notes(r)
            self.say(f"  {'done' if n else '    '}  {r['name']}" + (f"   {n['outcome']}" + (f", tape {n['tape_m']} m" if n.get("tape_m") else "") if n else ""))
        done = len(self.plan["runs"]) - len(self.left())
        self.say(f"{done} of {len(self.plan['runs'])} done; {self.out}")

    def fly(self, r) -> bool:
        """One run. False: the person wants to stop."""
        self.say(f"\n===== Run {r['nr']} of {len(self.plan['runs'])}: {r['name']} =====")
        for k, x in enumerate(set_up(r, self.series), 1):
            self.say(f"  {k}. {x}")
        if self.ask("Enter = ready, q = stop for now: ").strip().lower().startswith("q"):
            return False
        self.put_aside(r, "old")  # begun, but never answered for
        self.run(options_of(r, self.series, self.folder(r), self.plan["options"]))
        try:
            x = one(self.folder(r))
        except OSError:
            x = dict(outcome="broken off")
        if x["outcome"].startswith(("NO GO", "not started", "broken off")):
            self.say(f"Not flown: {x['outcome']}. Put right what it says; the same run comes again.")
            self.put_aside(r, "nogo")
            return True
        n = dict(outcome=x["outcome"], **ask_notes(r, x["outcome"], self.series, self.ask, self.say), version=self._version(), at=time.strftime("%Y-%m-%d %H:%M"))
        with open(os.path.join(self.folder(r), "notes.json"), "w") as f:
            json.dump(n, f, indent=1)
        if not n["valid"]:
            self.put_aside(r, "void")
            self.say("Kept as not valid; the same run comes again.")
        return True

    @staticmethod
    def _version() -> str:
        try:
            return subprocess.run(["git", "-C", HERE, "describe", "--always", "--dirty"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def go(self) -> None:
        while self.left():
            if not self.fly(self.left()[0]):
                break
        self.show()
        if not self.left():
            self.say(f"The series is complete. Tables: python scripts/analyze_lab.py {self.out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("series", choices=["carried", "flights"])
    ap.add_argument("--out", default=None, help="default: ~/nd_results/stage4a or stage8")
    ap.add_argument("--repeats", type=int, choices=[2, 3], default=3)
    ap.add_argument("--targets", nargs=3, default=TARGETS, metavar="OBJECT")
    ap.add_argument("--absent", default=ABSENT, help="something that is not in the room")
    ap.add_argument("--options", default="", help='more options for every fly_mission.py of the series, e.g. "--min-hz 22 --alt 1.0"')
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--again", type=int, metavar="NR")
    a = ap.parse_args(argv)
    if a.options:
        fm.arguments(options_of(dict(target="x", search="active", name="x"), a.series, "/tmp/x", a.options))  # a wrong option shows now, not at run 1
    s = Series(a.series, a.out or OUT[a.series], a.repeats, a.targets, a.absent, a.options)
    if a.list:
        s.show()
        return 0
    if a.series == "flights":
        if not (os.environ.get("STY") or os.environ.get("TMUX")):
            raise SystemExit("Start `screen -S flight` first and this in it: the Wi-Fi goes off during every flight, and without screen this program would end with it.")
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if a.again:
        r = next((r for r in s.plan["runs"] if r["nr"] == a.again), None)
        if r is None:
            raise SystemExit(f"there is no run {a.again}")
        s.put_aside(r, "void")
    s.go()
    return 0


if __name__ == "__main__":
    sys.exit(main())
