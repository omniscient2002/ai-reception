from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

def ist_today(now_utc: datetime) -> date:
    return now_utc.astimezone(IST).date()

def resolve_relative(day_word: str, now_utc: datetime) -> date:
    today = ist_today(now_utc)
    word = day_word.lower().strip()
    if word == "today": return today
    if word == "tomorrow": return today + timedelta(days=1)
    if word in ("day_after_tomorrow", "day after tomorrow", "day after"): return today + timedelta(days=2)
    
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    if word in weekdays:
        target_wd = weekdays.index(word)
        current_wd = today.weekday()
        days_ahead = target_wd - current_wd
        if days_ahead <= 0:
            days_ahead += 7
        return today + timedelta(days=days_ahead)
        
    raise ValueError(f"Cannot resolve relative date: {day_word}")
