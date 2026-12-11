"""Pure aggregations over a company's contract rows (no database), so they are easy to test."""
from collections import defaultdict


def _num(v, default=0.0):
    return default if v is None else float(v)


def kpis(contracts, buyers):
    """Headline numbers. `contracts` rows come from queries.CONTRACTS, `buyers` from queries.BUYERS."""
    n = len(contracts)
    total = sum(_num(c.get("share")) for c in contracts)
    known_offers = [c["offers"] for c in contracts if c.get("offers") is not None]
    single = [c for c in contracts if c.get("offers") == 1]
    dists = [c["distance_km"] for c in contracts if c.get("distance_km") is not None]
    dates = sorted(c["date"] for c in contracts if c.get("date"))
    top_buyer_share = None
    if buyers and total > 0:
        top_buyer_share = _num(buyers[0].get("total")) / total
    return {
        "contracts": n,
        "total": round(total, 2),
        "buyers": len(buyers),
        "avg_contract": round(total / n, 2) if n else None,
        "single_bid": len(single),
        "single_bid_amount": round(sum(_num(c.get("share")) for c in single), 2),
        "single_bid_known": len(known_offers),
        "avg_offers": round(sum(known_offers) / len(known_offers), 2) if known_offers else None,
        "avg_distance_km": round(sum(dists) / len(dists), 1) if dists else None,
        "top_buyer_share": round(top_buyer_share, 4) if top_buyer_share is not None else None,
        "first": dates[0] if dates else None,
        "last": dates[-1] if dates else None,
    }


def timeline(contracts):
    """Per month (YYYY-MM): count and amount won, with empty months filled in, oldest first."""
    acc = defaultdict(lambda: [0, 0.0])
    for c in contracts:
        if c.get("date"):
            m = c["date"][:7]
            acc[m][0] += 1
            acc[m][1] += _num(c.get("share"))
    if not acc:
        return []
    months = _month_range(min(acc), max(acc))
    return [{"month": m, "contracts": acc[m][0], "amount": round(acc[m][1], 2)} for m in months]


def _month_range(start, end):
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def breakdown(contracts, key, top=8):
    """Count and amount per value of `key` (e.g. type, procedure), largest amount first."""
    acc = defaultdict(lambda: {"contracts": 0, "amount": 0.0, "example": None})
    for c in contracts:
        k = c.get(key) or "Unknown"
        a = acc[k]
        a["contracts"] += 1
        a["amount"] += _num(c.get("share"))
        if a["example"] is None and c.get("object"):
            a["example"] = c["object"]
    rows = [{"key": k, **v, "amount": round(v["amount"], 2)} for k, v in acc.items()]
    rows.sort(key=lambda r: (-r["amount"], -r["contracts"]))
    if len(rows) > top:
        rest = rows[top:]
        rows = rows[:top] + [{
            "key": "Other", "example": None,
            "contracts": sum(r["contracts"] for r in rest),
            "amount": round(sum(r["amount"] for r in rest), 2),
        }]
    return rows


def cpv_division(contracts):
    """CPV divisions (first 2 digits) describe what was bought; codes ship with one example object."""
    rows = [dict(c, cpv_div=(c.get("cpv") or "")[:2] or None) for c in contracts]
    return breakdown(rows, "cpv_div")
