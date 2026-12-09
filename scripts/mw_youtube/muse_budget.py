"""Bound new calls using settled token usage and full unresolved reservations."""

import json
from decimal import Decimal


def exposure(ledger):
    total = Decimal(0)
    for path in ledger.glob("*.json"):
        row = json.loads(path.read_text(), parse_float=Decimal)
        charge = Decimal(str(row["charged_bound_usd"]))
        if row["status"] == "valid":
            rates = row["rates_usd_per_million"]
            usage = row["usage"]
            prompt = usage["prompt_tokens"]
            output = usage["completion_tokens"]
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
            if not 0 <= cached <= prompt or output < 0 or min(rates.values()) < 0:
                raise ValueError(f"Invalid settled usage or rates in {path}")
            charge = (
                (prompt - cached) * rates["input"]
                + cached * rates["cached"]
                + output * rates["output"]
            ) / Decimal(1_000_000)
            if abs(charge - row["estimated_cost_usd"]) > Decimal("0.000000001"):
                raise ValueError(f"Usage and ledger price disagree in {path}")
        total += charge
    return float(total)


def meal_client(**kwargs):
    from museclient import Client

    class MealClient(Client):
        def exposure(self):
            # The parent calls this under its reservation lock before sending.
            return exposure(self.ledger)

    return MealClient(**kwargs)
