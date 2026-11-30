import pytest
from os_sim.core.clock import LogicalClock


def test_clock_starts_at_zero_and_advances():
    c=LogicalClock();assert c.now==0;c.advance_to(4);c.advance_to(4);assert c.now==4


def test_clock_rejects_negative_and_backward_values():
    c=LogicalClock()
    with pytest.raises(ValueError): c.advance_to(-1)
    c.advance_to(3)
    with pytest.raises(ValueError,match='backwards'): c.advance_to(2)


def test_clock_requires_integer_targets():
    with pytest.raises(TypeError): LogicalClock().advance_to(1.5)
