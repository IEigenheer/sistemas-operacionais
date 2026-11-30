from os_sim.core import EventType, SimulationEngine
from os_sim.domain import Process, State, Thread
from os_sim.scheduling import FCFSPolicy


def build_scenario():
    return SimulationEngine([Process('P1',0,2,[Thread('T1','P1',[4])]),
        Process('P2',1,2,[Thread('T2','P2',[2])]),Process('P3',1,2,[Thread('T3','P3',[1])])], FCFSPolicy())


def test_fcfs_scenario_is_deterministic_and_completes():
    a,b=build_scenario(),build_scenario(); a.run(); b.run()
    assert a.get_records()==b.get_records()
    assert [r.thread_id for r in a.get_records() if r.event_type is EventType.DISPATCH]==['T1','T2','T3']
    assert {r.thread_id:r.time for r in a.get_records() if r.event_type is EventType.THREAD_TERMINATED}=={'T1':4,'T2':6,'T3':7}
    assert a.clock.now==7 and all(p.state is State.TERMINATED for p in a.processes)
