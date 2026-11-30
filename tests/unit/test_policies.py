import pytest
from os_sim.scheduling import FCFSPolicy, RoundRobinPolicy, PriorityPolicy
from os_sim.domain import Thread, State
from os_sim.memory import MemoryManager, PageTable
from os_sim.devices import Device, IORequest
from os_sim.config import Config


def ready(name, priority):
    t=Thread(name,'P',[3]); t.priority=priority; t.transition_to(State.READY); return t


@pytest.mark.parametrize('policy',[FCFSPolicy, lambda: RoundRobinPolicy(2)])
def test_fifo_order(policy):
    p=policy(); a,b=ready('A',3),ready('B',1)
    p.enqueue(a); p.enqueue(b)
    assert p.dequeue_next() is a and p.dequeue_next() is b and p.dequeue_next() is None
    assert a.state is State.READY
    with pytest.raises(ValueError): p.enqueue(Thread('X','P',[1]))


def test_priority_fifo_ties():
    p=PriorityPolicy(); a,b,c=ready('A',3),ready('B',1),ready('C',1)
    for t in [a,b,c]: p.enqueue(t)
    assert [p.dequeue_next(),p.dequeue_next(),p.dequeue_next()] == [b,c,a]


def test_aging_prefers_old_waiter():
    p=PriorityPolicy(2); a,b=ready('A',4),ready('B',0)
    p.enqueue(a); p.set_time(10); p.enqueue(b)
    assert p.dequeue_next() is a and p.last_effective == -1


def test_memory_translation_isolation_and_fifo():
    m=MemoryManager(64,2); a,b=PageTable(),PageTable(); m.register('A',a); m.register('B',b)
    assert m.access('A',7) is None
    assert m.load('A',7)==(0,7,None)
    assert m.access('A',7)==7 and m.access('B',7) is None
    assert m.load('B',7)==(1,71,None)
    assert m.access('A',69) is None
    assert m.load('A',69)==(0,5,('A',0))
    assert not a.entries[0].present and b.entries[0].present
    assert (m.hits,m.faults,m.replacements)==(1,3,1)
    m.release('B'); assert m.frames[1] is None and not b.entries[0].present


@pytest.mark.parametrize('policy,victim',[('fifo',0),('lru',1),('clock',0)])
def test_page_replacement(policy,victim):
    m=MemoryManager(1,2,policy); m.register('P',PageTable())
    for x in (0,1): m.load('P',x)
    m.access('P',0)
    assert m.load('P',2)[2] == ('P',victim)


def test_clock_second_chance():
    m=MemoryManager(1,3,'clock'); m.register('P',PageTable())
    for x in (0,1,2,3): m.load('P',x)
    m.access('P',1)
    assert m.load('P',4)[2]==('P',2)


@pytest.mark.parametrize('policy,expected,distance',[('fcfs',[90,10,60],170),('sstf',[60,90,10],120),('scan',[60,90,10],138)])
def test_disk_policies(policy,expected,distance):
    d=Device('block',2,policy,100,50,1)
    for i,x in enumerate([90,10,60]): d.submit(IORequest(i,'P','T','block',False,x,0))
    order=[]; clock=0
    while d.queue:
        r,dur,_=d.start_next(clock); order.append(r.track); clock+=dur; d.complete()
    assert order==expected and d.distance==distance and d.busy_time==distance+6


@pytest.mark.parametrize('kw',[{'quantum':0},{'frames':-1},{'context_cost':-1},{'page_size':True},{'disk_head':100},{'disk_policy':'bad'}])
def test_invalid_config(kw):
    with pytest.raises(ValueError): Config(**kw)
