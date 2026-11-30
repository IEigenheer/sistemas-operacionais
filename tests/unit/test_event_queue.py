import pytest
from os_sim.core.event import EventType
from os_sim.core.event_queue import EventQueue


def test_queue_orders_by_time_then_sequence():
    q=EventQueue();a=q.schedule(5,EventType.DISPATCH);b=q.schedule(2,EventType.PROCESS_ARRIVAL);c=q.schedule(5,EventType.THREAD_READY)
    assert [q.pop_next(),q.pop_next(),q.pop_next()]==[b,a,c]


def test_peek_does_not_remove_and_empty_queue_is_documented():
    q=EventQueue();assert q.peek() is None
    with pytest.raises(IndexError): q.pop_next()
    e=q.schedule(0,EventType.PROCESS_ARRIVAL);assert q.peek()==e and len(q)==1 and not q.is_empty()


def test_queue_rejects_negative_time():
    with pytest.raises(ValueError): EventQueue().schedule(-1,EventType.DISPATCH)
