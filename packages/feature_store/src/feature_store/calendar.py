"""v3 BD calendar features — f_cal_week_of_year, f_cal_month, f_cal_is_monsoon, f_cal_is_cyclone_season."""

import datetime
from typing import Any


def get_bd_calendar_features(target_date: datetime.date) -> dict[str, Any]:
    week_of_year = target_date.isocalendar()[1]
    month = target_date.month
    return {
        "f_cal_week_of_year": week_of_year,
        "f_cal_month": month,
        "f_cal_quarter": (month - 1) // 3 + 1,
        "f_cal_is_monsoon": 1 if 6 <= month <= 10 else 0,
        "f_cal_is_cyclone_season": 1 if 5 <= month <= 11 else 0,
    }
