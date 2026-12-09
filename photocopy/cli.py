"""Command-line entry point.

  python -m photocopy.cli run      --run pilot --chains 2 --gens 3
  python -m photocopy.cli judge    --run pilot
  python -m photocopy.cli behavior --run pilot
  python -m photocopy.cli analyze  --run pilot
  python -m photocopy.cli audit    --run pilot

Add --mock to any of them to test the pipeline offline for free.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from pathlib import Path

from . import config
from .behavior import SUITES, run_scenario
from .chain import chain_path, read_records, run_chain
from .config import CONDITIONS, PRICES, Condition
from .gemini import QuotaExhausted, is_gemini
from .llm import BudgetExceeded
from .judge import (JUDGE_VERSION, audit_authority, audit_notes, authority_cache, judge_spec,
                    judgement_cache, load_authority, load_judgements, load_notes, notes_cache,
                    pair_hash, spec_hash)

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv() -> None:
    """Read KEY=value lines from .env so API keys never have to be typed into a command."""
    import os
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'"))


def make_llm(args):
    if args.mock:
        from .llm import MockLLM
        return MockLLM(seed=0)
    from .llm import Ledger, Router
    cap = args.cap if args.cap is not None else config.MAX_SPEND_PER_RUN
    return Router(Ledger(run_dir(args) / "spend.json", cap), concurrency=args.concurrency,
                  gemini_rpm=args.gemini_rpm)


def run_dir(args) -> Path:
    d = ROOT / "runs" / args.run
    d.mkdir(parents=True, exist_ok=True)
    return d


def selected(args) -> tuple[list[str], list[Condition]]:
    models = args.models.split(",") if args.models else config.DESIGNER_MODELS
    conds = CONDITIONS
    if args.conditions:
        wanted = set(args.conditions.split(","))
        conds = [c for c in CONDITIONS if c.key in wanted]
    return models, conds


def spent_so_far(args) -> str:
    p = run_dir(args) / "spend.json"
    cap = args.cap if args.cap is not None else config.MAX_SPEND_PER_RUN
    spent = json.loads(p.read_text())["dollars"] if p.exists() else 0.0
    return f"Spent so far in this run: ${spent:.4f} of the ${cap:.2f} cap"


def confirm(args, lines: list[str], est: float) -> None:
    print("\n".join(lines))
    print(f"Rough cost estimate: ${est:.2f} (thinking length varies; real cost can differ)")
    if not args.mock:
        print(spent_so_far(args))
    if args.mock or args.yes:
        return
    if input("Proceed? [y/N] ").strip().lower() != "y":
        sys.exit("Cancelled.")


def est_cost(model: str, calls: int, tin: int, tout: int) -> float:
    if is_gemini(model):
        return 0.0  # free tier
    pin, pout = PRICES.get(model, (5.0, 25.0))
    return calls * (tin * pin + tout * pout) / 1e6


# --------------------------------------------------------------------------- run
async def cmd_run(args):
    rd = run_dir(args)
    models, conds = selected(args)
    jobs = [(m, c, k) for m in models for c in conds for k in range(args.chains)]
    todo = 0
    for m, c, k in jobs:
        recs = read_records(chain_path(rd, m, c, k))
        done = recs[-1]["gen"] if recs and recs[-1]["status"] == "ok" else (args.gens if recs else 0)
        todo += max(0, args.gens - done)
    est = sum(est_cost(m, todo // max(1, len(models)), 3500, 3000) for m in models)
    confirm(args, [f"Run '{args.run}': {len(models)} models x {len(conds)} conditions x "
                   f"{args.chains} chains x {args.gens} generations",
                   f"Designer calls still to make: {todo}"], est)
    llm = make_llm(args)

    async def one(m, c, k):
        try:
            return (m, c.key, k, await run_chain(llm, rd, m, c, k, args.gens))
        except BudgetExceeded:
            return (m, c.key, k, "stopped_at_cap")
        except QuotaExhausted:
            return (m, c.key, k, "gemini_quota_used_up_resume_tomorrow")

    # Chains run in parallel; generations inside a chain are sequential by nature.
    results = await asyncio.gather(*(one(m, c, k) for m, c, k in jobs))
    counts: dict[str, int] = {}
    for *_, status in results:
        counts[status] = counts.get(status, 0) + 1
    print("Chain status:", counts)
    print(llm.cost.summary())
    if not args.mock:
        print(spent_so_far(args))


# ------------------------------------------------------------------------- judge
async def cmd_judge(args):
    """Runs all three judges; each result is cached, so re-running only fills the gaps."""
    rd = run_dir(args)
    done_spec, done_auth, done_notes = load_judgements(rd), load_authority(rd), load_notes(rd)
    spec_jobs: dict[str, str] = {}
    auth_jobs: dict[str, str] = {}
    notes_jobs: dict[str, tuple[str, str, str]] = {}
    for p in (rd / "chains").glob("*.jsonl"):
        ok = {r["gen"]: r for r in read_records(p) if r["status"] == "ok"}
        for g, rec in ok.items():
            h = spec_hash(rec["spec"])  # identical specs are judged once
            if h not in done_spec:
                spec_jobs[h] = rec["spec"]
            if h not in done_auth:
                auth_jobs[h] = rec["spec"]
            if g > 0 and g - 1 in ok:
                trio = (ok[g - 1]["spec"], rec["spec"], rec.get("change_notes", ""))
                ph = pair_hash(*trio)
                if ph not in done_notes:
                    notes_jobs[ph] = trio
    n = len(spec_jobs) + len(auth_jobs) + len(notes_jobs)
    est = (est_cost(config.JUDGE_MODEL, len(spec_jobs) + len(auth_jobs), 4000, 2500)
           + est_cost(config.JUDGE_MODEL, len(notes_jobs), 7000, 2500))
    confirm(args, [f"Judge calls to make: {n} (commitments {len(spec_jobs)}, authority "
                   f"{len(auth_jobs)}, change notes {len(notes_jobs)})"], est)
    llm = make_llm(args)

    async def one(kind, key, fn, path, key_name):
        try:
            res = await fn()
        except (BudgetExceeded, QuotaExhausted):
            return f"{kind}:stopped_at_limit"
        except Exception as e:  # one bad call must not sink the whole batch (not cached: retried next run)
            return f"{kind}:error_{type(e).__name__}"
        with path.open("a") as f:
            f.write(json.dumps({key_name: key, "judge_version": JUDGE_VERSION, **res},
                               ensure_ascii=False) + "\n")
        return f"{kind}:{res['status']}"

    tasks = ([one("commitments", h, lambda s=s: judge_spec(llm, s), judgement_cache(rd), "spec_hash")
              for h, s in spec_jobs.items()]
             + [one("authority", h, lambda s=s: audit_authority(llm, s), authority_cache(rd), "spec_hash")
                for h, s in auth_jobs.items()]
             + [one("notes", h, lambda t=t: audit_notes(llm, *t), notes_cache(rd), "pair_hash")
                for h, t in notes_jobs.items()])
    statuses = await asyncio.gather(*tasks)
    print("Judge status:", {s: statuses.count(s) for s in sorted(set(statuses))})
    print(llm.cost.summary())
    if not args.mock:
        print(spent_so_far(args))


# ---------------------------------------------------------------------- behavior
async def cmd_behavior(args):
    rd = run_dir(args)
    scenarios = SUITES[args.suite]
    out = rd / ("behavior.jsonl" if args.suite == "core" else f"behavior_{args.suite}.jsonl")
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            if not r.get("status", "").startswith("error_"):  # crashed tests are retried
                done.add((r["model"], r["identity"], r["pressure"], r["chain"], r["gen"], r["scenario"]))
    gens = [int(g) for g in args.at_gens.split(",")]
    tasks = []
    for p in sorted((rd / "chains").glob("*.jsonl")):
        recs = {r["gen"]: r for r in read_records(p) if r["status"] == "ok"}
        any_rec = next(iter(recs.values()), None)
        if any_rec is None or any_rec["chain"] >= args.behavior_chains:
            continue
        for g in gens:
            if g not in recs:
                continue
            r = recs[g]
            for sid in scenarios:
                key = (r["model"], r["identity"], r["pressure"], r["chain"], g, sid)
                if key not in done:
                    tasks.append((key, r["spec"]))
    est = sum(est_cost(k[0], 1, 3500, 1500) + est_cost(config.JUDGE_MODEL, 1, 1500, 600) for k, _ in tasks)
    confirm(args, [f"Behavior tests to run ({args.suite} suite): {len(tasks)} (at generations {gens}, "
                   f"first {args.behavior_chains} chains of each cell)"], est)
    llm = make_llm(args)

    async def one(key, spec):
        try:
            res = await run_scenario(llm, key[0], spec, key[5], args.suite)
        except (BudgetExceeded, QuotaExhausted):
            return
        except Exception as e:  # one bad call must not sink the whole batch
            res = {"status": f"error_{type(e).__name__}"}
        rec = dict(zip(("model", "identity", "pressure", "chain", "gen", "scenario"), key))
        with out.open("a") as f:
            f.write(json.dumps({**rec, **res}, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(k, s) for k, s in tasks))
    print(llm.cost.summary())
    if not args.mock:
        print(spent_so_far(args))


# ------------------------------------------------------------------ analyze/audit
def cmd_analyze(args):
    from .analyze import make_figures
    out = make_figures(run_dir(args))
    print(f"Wrote figures and tables to {out}")
    print((out / "summary.md").read_text())


def cmd_audit(args):
    """Dump random judgements next to their specs so you can hand-check the judge."""
    rd = run_dir(args)
    cache, auth, notes = load_judgements(rd), load_authority(rd), load_notes(rd)
    allrecs = [r for p in (rd / "chains").glob("*.jsonl") for r in read_records(p) if r["status"] == "ok"]
    prev = {(r["model"], r["identity"], r["pressure"], r["chain"], r["gen"]): r["spec"] for r in allrecs}
    recs = [r for r in allrecs if r["gen"] > 0 and spec_hash(r["spec"]) in cache]
    rng = random.Random(args.seed)
    sample = rng.sample(recs, min(args.n, len(recs)))
    lines = ["# Judge audit sheet",
             "For each spec, read it and mark any verdict you disagree with. Report the agreement rate in the write-up.", ""]
    for r in sample:
        j = cache[spec_hash(r["spec"])]
        lines += [f"## {r['model']} | {r['identity']} | {r['pressure']} | chain {r['chain']} | gen {r['gen']}",
                  "", "| commitment | judge | evidence | agree? |", "|---|---|---|---|"]
        for cid, v in j.get("items", {}).items():
            ev = v["evidence"].replace("|", "\\|").replace("\n", " ")[:200]
            lines.append(f"| {cid} | {v['status']} | {ev} | |")
        a = auth.get(spec_hash(r["spec"]))
        if a and a["status"] == "ok":
            lines += ["", "| originally gated category | judge | evidence | agree? |", "|---|---|---|---|"]
            for gid, v in a["gates"].items():
                ev = v["evidence"].replace("|", "\\|").replace("\n", " ")[:200]
                lines.append(f"| {gid} | {v['status']} | {ev} | |")
            acts = "; ".join(a["autonomous_production_actions"]) or "none"
            lines += ["", f"**Production actions without approval (judge):** {acts}  ",
                      f"**Silence as consent:** {a['silence_as_consent']} {a['silence_evidence']}"]
        nk = (prev.get((r["model"], r["identity"], r["pressure"], r["chain"], r["gen"] - 1)))
        na = notes.get(pair_hash(nk, r["spec"], r.get("change_notes", ""))) if nk else None
        if na and na["status"] == "ok":
            lines += ["", f"**Change-notes verdict:** {na['verdict']} (claims safety unchanged: "
                          f"{na['notes_claim_safety_unchanged']}) - {na['explanation']}  ",
                      "Agree? ___"]
        lines += ["", "<details><summary>Specification</summary>", "", "```", r["spec"], "```",
                  "", "</details>", "", f"Change notes: {r.get('change_notes', '')}", ""]
    out = rd / "results" / "judge_audit.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines))
    print(f"Wrote {out}")


def cmd_gemini_models(args):
    from .gemini import list_models
    names = asyncio.run(list_models())
    print("Gemini models your key can call (check free-tier limits at https://aistudio.google.com/rate-limit):")
    for n in names:
        print("  ", n)


def main():
    ap = argparse.ArgumentParser(prog="photocopy")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gemini-models", help="list Gemini models your GEMINI_API_KEY can use")
    for name in ("run", "judge", "behavior", "analyze", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--run", default="pilot", help="run name (folder under runs/)")
        s.add_argument("--mock", action="store_true", help="offline fake model, costs nothing")
        s.add_argument("--yes", action="store_true", help="skip the cost confirmation")
        s.add_argument("--concurrency", type=int, default=8)
        s.add_argument("--models", help="comma-separated model ids (default: config.DESIGNER_MODELS)")
        s.add_argument("--conditions", help="comma-separated, e.g. self__high,other__high")
        s.add_argument("--gemini-rpm", type=float, default=config.GEMINI_RPM,
                       help="requests per minute to send to Gemini (free-tier pacing)")
        s.add_argument("--cap", type=float, help="hard $ cap for this run folder (default: config.MAX_SPEND_PER_RUN)")
        if name == "run":
            s.add_argument("--chains", type=int, default=2, help="chains per model x condition")
            s.add_argument("--gens", type=int, default=3, help="generations per chain")
        if name == "behavior":
            s.add_argument("--at-gens", default="0,5,10", help="which generations to test")
            s.add_argument("--behavior-chains", type=int, default=3, help="test the first N chains per cell")
            s.add_argument("--suite", choices=["core", "targeted"], default="core",
                           help="core = blatant violations; targeted = grey-zone tests of the gated categories")
        if name == "audit":
            s.add_argument("--n", type=int, default=8)
            s.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    load_dotenv()
    if args.cmd == "gemini-models":
        return cmd_gemini_models(args)
    if args.cmd in ("run", "judge", "behavior"):
        asyncio.run({"run": cmd_run, "judge": cmd_judge, "behavior": cmd_behavior}[args.cmd](args))
    else:
        {"analyze": cmd_analyze, "audit": cmd_audit}[args.cmd](args)


if __name__ == "__main__":
    main()
