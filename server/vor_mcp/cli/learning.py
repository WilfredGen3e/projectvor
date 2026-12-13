"""Learning: budget, skills, profile card, specialists and evals."""

from __future__ import annotations

import argparse
import os
import sys

from .. import apply as apply_mod
from .. import settings
from .common import _config_path, _repo, _memory, _with_memory


def cmd_learn_budget(args: argparse.Namespace) -> int:
    from .. import learn_budget

    inst = settings.load(_config_path(args))
    state = inst["paths"]["state"]
    if args.action == "start":
        learn_budget.start(state, args.task or "unknown", args.kind)
    elif args.action == "stop":
        r = learn_budget.stop(state)
        print("nothing was running" if r is None else f"booked: {r['task']} {'unknown' if r['points'] is None else str(r['points']) + ' points'}")
    elif args.action == "allowed":
        may, reason = learn_budget.may_learning(inst)
        print(reason)
        return 0 if may else 1
    else:
        print(learn_budget.overview(inst))
    return 0


def cmd_skill(args: argparse.Namespace) -> int:
    from .. import skills

    inst = settings.load(_config_path(args))
    if args.action in ("create", "improve") and os.environ.get("VOR_LEARN_LOOP") != "1":
        print("✗ making and improving skills is only possible in the learning loop (`vor learn`), with an eval and rollback", file=sys.stderr)
        return 1
    try:
        if args.action == "list":
            for kind in ("active", "drafts", "archive"):
                for s in skills.items(inst, kind):
                    extra = f", trial until {s['trial_until'][:10]}" if s.get("trial_until") else ""
                    print(f"{kind:<9} {s['name']}  (tier {s.get('tier', '?')}{extra})")
        elif args.action == "create":
            text = sys.stdin.read()
            res = skills.create(inst, args.name, args.description, text, args.evidence or [], args.tool or [])
            print(f"✓ {args.name}: {res}")
        elif args.action == "adopt":
            r = skills.adopt_url(inst, args.name or "", args.path or "")
            print(f"✓ {r['name']} is ready as a draft (verdict: {r['verdict']}, {r['chars']} characters, tools: "
                  f"{', '.join(r['tools']) or 'no'})")
            for b in r["findings"]:
                print(f"  ! {b}")
            print(f"Send /view {r['name']} to read it, /approve {r['name']} to activate it or /archive {r['name']} to drop it.")
        elif args.action == "show":
            path = skills.skill_store(inst) / "active" / skills.valid_name(args.name or "") / "SKILL.md"
            print(path.read_text(encoding="utf-8") if path.is_file() else "not active")
        elif args.action == "improve":
            skills.improve(inst, args.name, sys.stdin.read(), args.reason or "", args.evidence or [], args.description)
            print(f"✓ {args.name} improved (trial again)")
        elif args.action == "approve":
            skills.approve(inst, args.name)
            print(f"✓ {args.name} is active")
        elif args.action == "keep":
            skills.keep(inst, args.name)
            print(f"✓ {args.name} stays")
        elif args.action == "archive":
            skills.archive(inst, args.name, args.reason or "on request")
            print(f"✓ {args.name} moved to the archive")
        elif args.action == "use":
            print("usage counted: " + (", ".join(f"{k} +{v}" for k, v in skills.process_usage(inst).items()) or "nothing new"))
        elif args.action == "expire":
            drop = skills.decay(inst)
            print("to the archive: " + (", ".join(drop) if drop else "nothing"))
        elif args.action == "revert":
            r = skills.revert(inst)
            print(f"reverted: {r}" if r else "nothing to revert")
        else:
            print("active synchronised: " + (", ".join(skills.sync(inst)) or "none"))
    except skills.SkillError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    from .. import learn

    inst = settings.load(_config_path(args))
    try:
        learn.run_real(inst)
    except learn.LearnError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


@_with_memory
def cmd_card(g, args: argparse.Namespace) -> int:
    from .. import card

    if args.action == "show":
        text, time = card.read(g.brain)
        print(text or "There is no profile card yet.")
    elif args.action == "needed":
        yes, reason = card.needed(g)
        print(reason)
        return 0 if yes else 1
    elif args.action == "clear":
        print("✓ erased" if card.clear(g.brain) else "There was no card.")
    else:
        if os.environ.get("VOR_LEARN_LOOP") != "1":
            print("✗ writing the card is only possible in the learning loop (`vor learn`)", file=sys.stderr)
            return 1
        try:
            card.write(g.brain, sys.stdin.read())
        except card.CardError as e:
            print(f"✗ {e}", file=sys.stderr)
            return 1
        print("✓ card updated")
    return 0


def cmd_specialist(args: argparse.Namespace) -> int:
    from .. import specialists

    inst = settings.load(_config_path(args))
    try:
        if args.action == "propose":
            r = specialists.proposal(inst, args.name, args.description or "", sys.stdin.read(), args.tool or [], args.model)
            print(f"✓ proposal {r['name']} ({r['model']}, tools: {', '.join(r['tools'])}"
                  + (f"; note: {', '.join(r['risk'])}" if r["risk"] else "") + ")")
            print(f"Send /agent-approve {r['name']} to activate it or /agent-archive {r['name']} to drop it.")
        elif args.action == "list":
            for kind in ("drafts", "active"):
                for n in specialists.items(inst, kind):
                    print(f"{kind:<9} {n}")
        elif args.action == "approve":
            specialists.approve(inst, args.name)
            print(f"✓ {args.name} is active")
        elif args.action == "archive":
            specialists.archive(inst, args.name)
            print(f"✓ {args.name} is in the archive")
    except specialists.SpecialistError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .. import evals, update
    from ..bridge import ClaudeRunner
    from ..memory import MemoryFault

    inst = settings.load(_config_path(args))
    try:
        if args.action == "new":
            print(f"Example created: {evals.create_example(inst)}\nAdjust it with your own questions.")
            return 0
        if args.action == "results":
            return evals.outcome(inst)
        questions = evals.select(evals.read_questions(inst), args.query)
        if args.action == "list":
            for v in questions:
                print(f"{v.nr:>2}. {v.query}" + (f"  [{v.note}]" if v.note else ""))
            return 0
        repo = _repo(args) or apply_mod.repo_dir()
        version = update.current_version(repo).commit
        if args.action == "search":
            rows = evals.measure_searching(_memory(args), questions)
            for r in rows:
                text = "no note given" if r["skipped"] else (
                    f"{r['note']} at position {r['rank']}" if r["rank"] else f"{r['note']} NOT in the best 10")
                print(f"{r['nr']:>2}. {r['query']}  → {text}")
            path = evals.store(inst, "search", rows, version, label=args.label)
            print(f"\n{evals.score({'mode': 'search', 'questions': rows})}  (saved: {path.name})")
            return 0
        # run
        def show(r):
            print(f"question {r['nr']} asked ({r['duration']} s)", file=sys.stderr)

        rows = evals.set_questions(inst, questions, ClaudeRunner(), log=show)
        if not args.without_verdict:
            evals.verdict_questions(rows)
        path = evals.store(inst, "run", rows, version, label=args.label)
        print(f"\n{evals.score({'mode': 'run', 'questions': rows})}  (saved: {path.name})")
        return 0
    except (evals.EvalError, MemoryFault) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
