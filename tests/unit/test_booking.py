from datetime import UTC, datetime, timedelta

import pytest

from receptionist.domain.booking import (
    CancellationWindowExpired,
    assert_cancellable,
    make_confirmation_code,
)


def test_assert_cancellable():
    start = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    window = timedelta(hours=4)
    
    now_allowed = start - window
    assert_cancellable(now=now_allowed, start=start, window=window)
    
    now_expired = start - window + timedelta(seconds=1)
    with pytest.raises(CancellationWindowExpired):
        assert_cancellable(now=now_expired, start=start, window=window)

def test_make_confirmation_code():
    code = make_confirmation_code()
    assert code.startswith("SC-")
    assert len(code) == 9
    for c in code[3:]:
        assert c in "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
