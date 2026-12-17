"""IP-complaint risk signals for resellers.

1. Brands that sellers widely report as filing IP / inauthentic complaints against
   resellers. This list is a conservative seed, NOT exhaustive — check
   seller-union.com/ip-protective-brands and sellerjournal.com/greenlight and add
   brands here as you learn them.
2. Offer-count "cliff": many sellers disappearing at once (brand enforcement sweep).
"""
from __future__ import annotations

IP_RISK_BRANDS: set[str] = {
    "nike", "apple", "lego", "disney", "crocs", "yeti", "otterbox", "michael kors",
    "under armour", "the north face", "stanley", "hydro flask", "owala",
}

KEEPA_MIN_PER_DAY = 1440


def is_ip_risk_brand(brand: str) -> bool:
    return (brand or "").strip().lower() in IP_RISK_BRANDS


def offer_count_cliff(csv_count_new: list | None, now_keepa_min: float,
                      lookback_days: int = 180, window_days: int = 3,
                      min_prior: int = 10, min_drop: float = 0.50,
                      recovery_days: int = 30, recovered_ratio: float = 0.70) -> str | None:
    """Detect a brand enforcement sweep in Keepa's COUNT_NEW history ([t, v, t, v, ...]).

    Normal stock-outs make seller counts swing constantly, so a cliff must be:
      * big:        >= min_drop fall from a peak of >= min_prior sellers,
      * fast:       within window_days,
      * persistent: the count never gets back to recovered_ratio x peak in the
                    following recovery_days.
    """
    if not csv_count_new or len(csv_count_new) < 4:
        return None
    pts = [(csv_count_new[i], csv_count_new[i + 1]) for i in range(0, len(csv_count_new) - 1, 2)
           if csv_count_new[i + 1] is not None and csv_count_new[i + 1] >= 0]
    start = now_keepa_min - lookback_days * KEEPA_MIN_PER_DAY
    win, rec = window_days * KEEPA_MIN_PER_DAY, recovery_days * KEEPA_MIN_PER_DAY
    worst = None
    for idx, (t, v) in enumerate(pts):
        if t < start:
            continue
        prior = [pv for pt, pv in pts[:idx] if t - win <= pt < t]
        if not prior:
            continue
        peak = max(prior)
        if peak < min_prior or v > peak * (1 - min_drop):
            continue
        after = [av for at, av in pts[idx + 1:] if at <= t + rec]
        if after and max(after) >= peak * recovered_ratio:
            continue
        drop = 1 - v / peak
        if worst is None or drop > worst[0]:
            days_ago = int((now_keepa_min - t) / KEEPA_MIN_PER_DAY)
            worst = (drop, f"{peak}->{v} sellers within {window_days}d, {days_ago} days ago, not recovered")
    return worst[1] if worst else None
