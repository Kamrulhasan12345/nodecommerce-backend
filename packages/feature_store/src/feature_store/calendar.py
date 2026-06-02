import datetime
from typing import Any

# Approximate lunar dates for BD context (2024-2026)
# In production, use a library like hijridate or a dedicated API, 
# but hardcoded ranges are standard for quick BD supply chain implementations.

RAMADAN_RANGES = [
    (datetime.date(2024, 3, 11), datetime.date(2024, 4, 9)),
    (datetime.date(2025, 3, 1),  datetime.date(2025, 3, 30)),
    (datetime.date(2026, 2, 18), datetime.date(2026, 3, 19)),
]

EID_UL_FITR = [
    datetime.date(2024, 4, 11),
    datetime.date(2025, 3, 31),
    datetime.date(2026, 3, 20),
]

EID_UL_ADHA = [
    datetime.date(2024, 6, 17),
    datetime.date(2025, 6, 6),
    datetime.date(2026, 5, 27),
]

def get_bd_calendar_features(target_date: datetime.date) -> dict[str, Any]:
    """
    Returns a dictionary of boolean and distance features for BD-specific events.
    """
    
    # 1. Solar Events (Fixed)
    is_pahela_baishakh = 1 if (target_date.month == 4 and target_date.day == 14) else 0
    
    # Harvest Cycles (Roughly monthly boundaries)
    is_boro_harvest = 1 if target_date.month == 5 else 0
    is_aus_harvest = 1 if target_date.month == 8 else 0
    is_aman_harvest = 1 if target_date.month == 11 else 0

    # 2. Lunar Events (Shifting)
    is_ramadan = 0
    for start, end in RAMADAN_RANGES:
        if start <= target_date <= end:
            is_ramadan = 1
            break
            
    # Distance to Eids (very important for demand spikes/drops)
    # We cap the distance at 30 days. If >30, we consider it 30.
    
    def min_dist_to_events(events: list[datetime.date]) -> int:
        dists = [(ev - target_date).days for ev in events]
        # Only care about upcoming events (positive days)
        future_dists = [d for d in dists if 0 <= d <= 30]
        return min(future_dists) if future_dists else 30

    days_to_eid_fitr = min_dist_to_events(EID_UL_FITR)
    days_to_eid_adha = min_dist_to_events(EID_UL_ADHA)

    return {
        "is_ramadan": is_ramadan,
        "is_pahela_baishakh": is_pahela_baishakh,
        "is_boro_harvest": is_boro_harvest,
        "is_aus_harvest": is_aus_harvest,
        "is_aman_harvest": is_aman_harvest,
        "days_to_eid_fitr": days_to_eid_fitr,
        "days_to_eid_adha": days_to_eid_adha,
    }
