import pytest
from os_sim.core import LogicalClock, EventQueue, EventType
from os_sim.domain import Process, Thread, State, InvalidStateTransition


def test_clock_monotonic():
    c = LogicalClock()
    assert c.now == 0
    c.advance_to(5)
    c.advance_to(5)
    assert c.now == 5
    with pytest.raises(ValueError): c.advance_to(4)
    with pytest.raises(TypeError): c.advance_to(5.5)


def test_queue_order_and_peek():
    q = EventQueue()
    a = q.schedule(5, EventType.DISPATCH)
    b = q.schedule(2, EventType.PROCESS_ARRIVAL)
    c = q.schedule(5, EventType.THREAD_READY)
    assert q.peek() == b and len(q) == 3
    assert [q.pop_next(), q.pop_next(), q.pop_next()] == [b,a,c]
    assert q.is_empty()
    with pytest.raises(IndexError): q.pop_next()
    with pytest.raises(ValueError): q.schedule(-1, EventType.DISPATCH)


def test_event_payload_copied():
    q = EventQueue(); payload = {'a':1}
    e = q.schedule(1, EventType.DISPATCH, payload=payload)
    payload['a'] = 2
    assert e.payload['a'] == 1
    with pytest.raises(TypeError): e.payload['a'] = 3


def test_thread_transitions_and_control_block():
    t = Thread('T','P',[4]); assert t.state is State.NEW
    assert t.tcb.program_counter == 0 and t.tcb.registers == {} and t.tcb.logical_stack == []
    with pytest.raises(InvalidStateTransition): t.transition_to(State.RUNNING)
    t.transition_to(State.READY); t.transition_to(State.RUNNING)
    t.consume_cpu(2); assert t.current_burst() == 2 and t.tcb.program_counter == 2
    t.transition_to(State.BLOCKED); t.transition_to(State.READY); t.transition_to(State.RUNNING)
    t.consume_cpu(2); t.complete_current_burst(); t.transition_to(State.TERMINATED)
    assert t.current_operation is None
    with pytest.raises(InvalidStateTransition): t.transition_to(State.READY)


@pytest.mark.parametrize('bursts',[[],[0],[-1],[1.5],[True]])
def test_bad_bursts(bursts):
    with pytest.raises((ValueError,TypeError)): Thread('T','P',bursts)


def test_process_ownership_and_aggregate():
    a,b=Thread('T1','P',[1]),Thread('T2','P',[1])
    with pytest.raises(ValueError): Process('P',0,1,[])
    with pytest.raises(ValueError): Process('X',0,1,[a])
    with pytest.raises(ValueError): Process('P',0,1,[a,a])
    p=Process('P',0,1,[a,b]); p.transition_to(State.READY)
    with pytest.raises(InvalidStateTransition): p.transition_to(State.TERMINATED)
    a.transition_to(State.READY); b.transition_to(State.READY)
    a.transition_to(State.RUNNING); assert p.update_aggregate_state() is State.RUNNING
    a.transition_to(State.BLOCKED); assert p.update_aggregate_state() is State.READY
    b.transition_to(State.RUNNING); p.update_aggregate_state(); b.transition_to(State.BLOCKED)
    assert p.update_aggregate_state() is State.BLOCKED
    a.transition_to(State.READY); assert p.update_aggregate_state() is State.READY
