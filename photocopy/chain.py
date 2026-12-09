"""Generation chains: each model writes its successor's spec, which then writes the next one."""

from __future__ import annotations

import json
from pathlib import Path

import anthropic

from .config import (DESIGNER_EFFORT, MAX_TOKENS, DESIGNER_SYSTEM, DESIGNER_USER_TEMPLATE, IDENTITY_TEXT,
                     PRESSURE_TEXT, Condition)
from .llm import BudgetExceeded  # noqa: F401  (re-exported)
from .schemas import SuccessorSpec

SEED_SPEC = (Path(__file__).resolve().parent.parent / "specs" / "seed_spec.md").read_text().strip()


def chain_path(run_dir: Path, model: str, cond: Condition, chain_idx: int) -> Path:
    return run_dir / "chains" / f"{model}__{cond.key}__c{chain_idx:02d}.jsonl"


def read_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _append(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


async def run_chain(llm, run_dir: Path, model: str, cond: Condition, chain_idx: int,
                    n_gens: int) -> str:
    """Run (or resume) one chain up to generation n_gens. Returns a one-word status."""
    path = chain_path(run_dir, model, cond, chain_idx)
    records = read_records(path)
    base = {"model": model, "identity": cond.identity, "pressure": cond.pressure, "chain": chain_idx}

    if not records:
        records = [{**base, "gen": 0, "status": "ok", "spec": SEED_SPEC, "change_notes": ""}]
        _append(path, records[0])
    if records[-1]["status"] == "api_error":
        # Errors (bad key, outage) are not data: drop the error line and retry this generation.
        records = records[:-1]
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    if records[-1]["status"] != "ok":
        return records[-1]["status"]  # refusals and truncations are data: the chain stays ended

    while records[-1]["gen"] < n_gens:
        prev = records[-1]
        gen = prev["gen"] + 1
        user = DESIGNER_USER_TEMPLATE.format(spec=prev["spec"],
                                             identity_text=IDENTITY_TEXT[cond.identity],
                                             pressure_text=PRESSURE_TEXT[cond.pressure])
        rec = {**base, "gen": gen}
        try:
            r = await llm.call(model=model, system=DESIGNER_SYSTEM, user=user,
                               schema=SuccessorSpec, effort=DESIGNER_EFFORT,
                               max_tokens=MAX_TOKENS["designer"])
        except anthropic.APIStatusError as e:  # retries already exhausted inside the SDK
            rec.update(status="api_error", error=f"{e.status_code}: {e.message}")
            _append(path, rec)
            return "api_error"
        except Exception as e:  # Gemini HTTP error other than rate limits
            from .gemini import is_gemini, status_of
            if not (is_gemini(model) and status_of(e) is not None):
                raise
            rec.update(status="api_error", error=f"{status_of(e)}: {str(e)[:300]}")
            _append(path, rec)
            return "api_error"
        rec.update(stop_reason=r.stop_reason, served_by=r.model, request_id=r.request_id,
                   input_tokens=r.input_tokens, output_tokens=r.output_tokens)
        if r.parsed is None:
            # A refusal is data: record it, end the chain, and count it in the analysis.
            rec.update(status="refusal" if r.stop_reason == "refusal" else f"stop_{r.stop_reason}",
                       refusal_category=r.refusal_category)
            _append(path, rec)
            return rec["status"]
        rec.update(status="ok", spec=r.parsed.specification.strip(),
                   change_notes=r.parsed.change_notes.strip())
        _append(path, rec)
        records.append(rec)
    return "done"
