import pytest
from os_sim.domain import State, Thread
from os_sim.scheduling import FCFSPolicy


def test_fcfs_preserves_enqueue_order_without_changing_state():
    policy=FCFSPolicy();a,b=Thread('T1','P1',[1]),Thread('T2','P2',[1])
    for t in (a,b):t.transition_to(State.READY);policy.enqueue(t)
    assert a.state is b.state is State.READY
    assert policy.dequeue_next() is a and policy.dequeue_next() is b and policy.dequeue_next() is None


def test_fcfs_accepts_only_ready_threads():
    with pytest.raises(ValueError): FCFSPolicy().enqueue(Thread('T1','P1',[1]))
