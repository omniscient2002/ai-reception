from datetime import UTC, datetime

from receptionist.domain.intervals import Interval, subtract


def test_interval_overlaps():
    base = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    from datetime import timedelta
    
    i1 = Interval(base, base + timedelta(hours=1)) # 10:00 - 11:00
    i2 = Interval(base + timedelta(hours=1), base + timedelta(hours=2)) # 11:00 - 12:00
    
    # Half-open semantics: [10, 11) and [11, 12) do NOT overlap
    assert not i1.overlaps(i2)
    assert not i2.overlaps(i1)
    
    i3 = Interval(base + timedelta(minutes=30), base + timedelta(minutes=90)) # 10:30 - 11:30
    assert i1.overlaps(i3)
    assert i2.overlaps(i3)

def test_subtract_empty_blocks():
    base = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    from datetime import timedelta
    
    windows = [Interval(base, base + timedelta(hours=2))]
    result = subtract(windows, [])
    assert result == windows

def test_subtract_full_cover():
    base = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    from datetime import timedelta
    
    windows = [Interval(base, base + timedelta(hours=2))]
    blocks = [Interval(base, base + timedelta(hours=3))]
    assert subtract(windows, blocks) == []

def test_subtract_multi_block():
    base = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    from datetime import timedelta
    
    windows = [Interval(base, base + timedelta(hours=4))] # 10-14
    blocks = [
        Interval(base + timedelta(hours=1), base + timedelta(hours=2)), # 11-12
        Interval(base + timedelta(hours=3), base + timedelta(minutes=210)) # 13-13:30
    ]
    result = subtract(windows, blocks)
    assert len(result) == 3
    assert result[0] == Interval(base, base + timedelta(hours=1))
    assert result[1] == Interval(base + timedelta(hours=2), base + timedelta(hours=3))
    assert result[2] == Interval(base + timedelta(minutes=210), base + timedelta(hours=4))
