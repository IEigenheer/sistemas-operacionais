import pytest
from os_sim.domain import InvalidStateTransition, Process, State, Thread


def make_thread(tid='T1',pid='P1',duration=4):return Thread(tid,pid,[duration])


def test_thread_has_simulated_control_block_and_valid_transitions():
    t=make_thread();assert t.state is State.NEW and t.tcb.program_counter==0 and t.tcb.registers=={} and t.tcb.logical_stack==[]
    with pytest.raises(InvalidStateTransition):t.transition_to(State.RUNNING)
    t.transition_to(State.READY);t.transition_to(State.RUNNING);t.transition_to(State.TERMINATED)
    with pytest.raises(InvalidStateTransition):t.transition_to(State.READY)


def test_process_requires_owned_unique_threads():
    with pytest.raises(ValueError):Process('P1',0,1,[])
    with pytest.raises(ValueError):Process('P1',0,1,[make_thread(),make_thread()])
    with pytest.raises(ValueError):Process('P1',0,1,[make_thread(pid='P2')])


def test_process_terminates_only_after_all_threads():
    a,b=make_thread(),make_thread('T2');p=Process('P1',0,1,[a,b]);p.transition_to(State.READY)
    a.transition_to(State.READY);b.transition_to(State.READY);p.transition_to(State.RUNNING);a.transition_to(State.RUNNING);a.transition_to(State.TERMINATED)
    p.update_aggregate_state();assert p.state is State.READY and not p.all_threads_terminated()
    p.transition_to(State.RUNNING);b.transition_to(State.RUNNING);b.transition_to(State.TERMINATED);p.update_aggregate_state()
    assert p.state is State.TERMINATED and p.all_threads_terminated()


def test_process_cannot_be_terminated_before_all_threads():
    p=Process('P1',0,1,[make_thread()]);p.transition_to(State.READY)
    with pytest.raises(InvalidStateTransition,match='all threads'):p.transition_to(State.TERMINATED)


@pytest.mark.parametrize('bursts',[[],[0],[-1],[1.5]])
def test_invalid_cpu_bursts_are_rejected(bursts):
    with pytest.raises((TypeError,ValueError)):Thread('T1','P1',bursts)
