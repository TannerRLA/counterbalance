"""Pure payoff simulator. Interest accrues monthly at APR/12, then payments are applied."""


def simulate(accounts, budget, strategy="planned", max_months=120):
    """accounts: list of dicts {name, balance, apr, payment} in cents / fraction.
    budget: total cents available for debt each month. strategy: planned | avalanche | snowball.
    Returns dict(months, total_interest, series[list of total remaining after each month], accounts[...])."""
    A = [dict(name=a["name"], b=float(a["balance"]), apr=a["apr"], pay=a["payment"], done=None, interest=0.0) for a in accounts]
    series, total_int, m = [], 0.0, 0
    while any(a["b"] > 0.5 for a in A) and m < max_months:
        m += 1
        for a in A:
            if a["b"] > 0:
                i = a["b"] * a["apr"] / 12
                a["b"] += i
                a["interest"] += i
                total_int += i
        pool = float(budget)
        live = [a for a in A if a["b"] > 0.5]
        if strategy == "planned":
            w = sum(a["pay"] for a in live) or 1
            share = pool
            for a in live:
                a["b"] -= min(a["b"], share * a["pay"] / w)
        else:
            for a in live:
                p = min(a["b"], a["pay"])
                a["b"] -= p
                pool -= p
            order = sorted((a for a in A if a["b"] > 0.5), key=(lambda a: -a["apr"]) if strategy == "avalanche" else (lambda a: a["b"]))
            for a in order:
                if pool <= 0:
                    break
                p = min(a["b"], pool)
                a["b"] -= p
                pool -= p
        for a in A:
            if a["b"] <= 0.5 and a["done"] is None:
                a["done"], a["b"] = m, 0.0
        series.append(sum(a["b"] for a in A))
    return {"months": m, "total_interest": round(total_int), "series": series,
            "accounts": [{"name": a["name"], "paid_off_month": a["done"], "interest": round(a["interest"])} for a in A],
            "paid_off": m < max_months}
