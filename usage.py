"""Token use and cost of every task, in usage.jsonl (this computer only): numbers, model and time, never what was asked.

Cost is what Claude Code reports (list prices). With a Claude subscription it shows what the same work would cost
through the API; it is not an amount that is billed."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

FILE = Path(__file__).parent / "usage.jsonl"
KINDS = ("input", "output", "cache_read", "cache_write")
_lock = threading.Lock()


def tokens(metrics: dict) -> dict:
    """Tokens of one task. A stopped task has no final report, so its model calls are added up."""
    u = metrics.get("usage")
    if u:
        return {"input": u.get("input_tokens") or 0, "output": u.get("output_tokens") or 0,
                "cache_read": u.get("cache_read_input_tokens") or 0,
                "cache_write": u.get("cache_creation_input_tokens") or 0}
    return {k: sum(c.get(k) or 0 for c in metrics.get("calls", [])) for k in KINDS}


def record(metrics: dict, connection: str):
    """Adds one task; `cost` is null when the task was stopped before Claude Code reported it."""
    n = tokens(metrics)
    if not any(n.values()):
        return  # the model was never reached
    entry = {"t": datetime.now().isoformat(timespec="seconds"), "model": metrics.get("model_name"),
             "connection": connection, **n, "cost": metrics.get("cost_usd")}
    try:
        with _lock, FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # counting must never break a task


def read() -> list[dict]:
    out = []
    try:
        lines = FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            e = json.loads(line)
            e["t"] = datetime.fromisoformat(e["t"])
            out.append(e)
        except (ValueError, KeyError, TypeError):
            pass  # half-written line
    return out


def summary(entries: list[dict], days: int | None = None) -> dict:
    """Totals of the last `days` calendar days (1 = today, None = everything), also per model."""
    if days:
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
        entries = [e for e in entries if e["t"] >= start]

    def total(es):
        n = {k: sum(e.get(k) or 0 for e in es) for k in KINDS}
        return {**n, "tokens": sum(n.values()), "tasks": len(es), "cost": sum(e.get("cost") or 0 for e in es),
                "no_cost": sum(e.get("cost") is None for e in es)}
    models: dict[str, list] = {}
    for e in entries:
        models.setdefault(e.get("model") or "?", []).append(e)
    return {**total(entries), "api_cost": total([e for e in entries if e.get("connection") == "api"])["cost"],
            "connections": {e.get("connection") for e in entries},
            "models": sorted(((m, total(es)) for m, es in models.items()), key=lambda x: -x[1]["tokens"])}
