from .date_time import (
    local_time_12h,
    time_in_place_from_local_12h,
    local_date,
    date_in_place_from_local,
)

def get_automation_tools():
    return [
        local_time_12h,
        time_in_place_from_local_12h,
        local_date,
        date_in_place_from_local,
    ]
