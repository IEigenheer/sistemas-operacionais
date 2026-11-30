from dataclasses import replace
from pathlib import Path
import json
import pytest
from os_sim.config import Config
from os_sim.core import SimulationEngine, EventType as E
from os_sim.domain import Process, Thread, State, Operation, OperationType
from os_sim.workload import WorkloadLoader, WorkloadValidationError
from os_sim.cli import main

ROOT=Path(__file__).resolve().parents[2]


def execute(name, config=Config(), capture=False):
    engine=SimulationEngine(WorkloadLoader().load(ROOT/'workloads'/f'{name}.json'),config=config,capture=capture)
    return engine,engine.run()


def test_ma1_regression_and_metrics():
    a,m=execute('verification_fcfs'); b,n=execute('verification_fcfs')
    assert a.get_records()==b.get_records() and m==n
    assert [r.thread_id for r in a.get_records() if r.event_type is E.DISPATCH]==['T1','T2','T3']
    assert [x['finish'] for x in m['threads']]==[4,6,7]
    assert [x['waiting'] for x in m['threads']]==[0,3,5]
    assert [x['response'] for x in m['threads']]==[0,3,5]
    assert m['final_clock']==7 and m['cpu_utilization']==1 and m['throughput']==3/7


def test_rr_quantum_context_and_waiting():
    e,m=execute('verification_fcfs',Config(scheduler='rr',quantum=2,context_cost=1))
    assert [r.thread_id for r in e.get_records() if r.event_type is E.DISPATCH]==['T1','T2','T3','T1']
    assert [x['finish'] for x in m['threads']]==[11,6,8]
    assert m['context_switches']==4 and m['context_time']==4 and m['cpu_time']==7 and m['idle_time']==0
    assert any(r.event_type is E.QUANTUM_EXPIRED for r in e.get_records())


def test_simultaneous_arrivals_priority_nonpreemptive():
    ps=[Process('A',0,5,[Thread('A','A',[4])]),Process('B',0,1,[Thread('B','B',[2])]),Process('C',1,0,[Thread('C','C',[1])])]
    e=SimulationEngine(ps,config=Config(scheduler='priority')); e.run()
    assert [r.thread_id for r in e.get_records() if r.event_type is E.DISPATCH]==['B','C','A']


def test_memory_blocks_replaces_and_translates():
    e,m=execute('verification_memory',Config(frames=1,fault_time=2),True)
    assert m['memory']=={'references':4,'hits':1,'faults':3,'fault_rate':.75,'replacements':2}
    assert m['final_clock']==8 and m['cpu_time']==2
    assert sum(r.event_type is E.MEMORY_TRANSLATE for r in e.get_records())==4
    assert sum(r.event_type is E.THREAD_BLOCKED for r in e.get_records())==3
    assert any('BLOCKED' in s['threads'].values() for s in e.snapshots)
    assert all(f is None for f in e.memory.frames)


def test_shared_faults_with_one_frame_do_not_livelock():
    def t(name): return Thread(name,'P',[Operation(OperationType.MEM,address=0),Operation(OperationType.CPU,duration=1)])
    e=SimulationEngine([Process('P',0,0,[t('T1'),t('T2')])],config=Config(frames=1,fault_time=2));m=e.run()
    assert m['memory']['faults']==2 and m['memory']['references']==2 and m['memory']['replacements']==0
    assert m['final_clock']==5


def test_blocking_nonblocking_io_other_thread_runs_and_mailbox():
    e,m=execute('verification_io',capture=True)
    records=e.get_records()
    assert m['cpu_time']==5 and m['final_clock']==7
    assert sum(r.event_type is E.THREAD_BLOCKED for r in records)==1
    assert sum(r.event_type is E.INTERRUPT for r in records)==2
    a,b=e.processes[0].threads
    assert len(a.tcb.io_results)==len(b.tcb.io_results)==1
    assert a.tcb.logical_stack==b.tcb.logical_stack==[]
    assert any(s['threads']['P1/T1']=='BLOCKED' and s['threads']['P1/T2']=='RUNNING' for s in e.snapshots)


def test_async_interrupt_after_thread_termination():
    e,m=execute('disk_trace')
    t=e.processes[0].threads[0]
    assert t.state is State.TERMINATED and len(t.tcb.io_results)==8
    assert m['threads'][0]['finish']<m['final_clock'] and m['devices']['block']['completed']==8


def test_fs_errors_and_release():
    e,m=execute('verification_files',Config(journal=True,cache_blocks=2))
    assert m['files']['errors']==1 and m['files']['open_handles']==0 and m['files']['used_blocks']==0
    assert any(r.event_type is E.FS_READ and 'hello world' in r.description for r in e.get_records())
    assert e.fs.list('/')==[] and m['files']['journal_commits']==5


@pytest.mark.parametrize('scheduler',['fcfs','rr','priority','aging'])
@pytest.mark.parametrize('page',['fifo','lru','clock'])
def test_mixed_invariants_and_determinism(scheduler,page):
    cfg=Config(scheduler=scheduler,page_policy=page,context_cost=1,frames=2,cache_blocks=3,journal=True,disk_policy='scan')
    a,m=execute('mixed',cfg);b,n=execute('mixed',cfg)
    assert a.get_records()==b.get_records() and m==n
    assert all(p.state is State.TERMINATED for p in a.processes)
    assert m['files']['errors']==0 and not a.fs.open_table and all(f is None for f in a.memory.frames)
    assert m['cpu_time']==32 and m['cpu_time']+m['context_time']+m['idle_time']==m['final_clock']
    assert 0<=m['cpu_utilization']+m['context_utilization']<=1
    assert all(x['turnaround']>=x['waiting']+x['cpu'] for x in m['threads'])
    assert all(0<=x['utilization']<=1 for x in m['devices'].values())
    assert [r.time for r in a.get_records()]==sorted(r.time for r in a.get_records())


@pytest.mark.parametrize('op',[{'type':'IO','duration':1},{'type':'MEM','address':-1},{'type':'CPU','duration':0},{'type':'FS','action':'open','path':'relative','fd':'x'},{'type':'IO','device':'block','blocking':'true'}])
def test_invalid_workloads(op):
    raw={'processes':[{'id':'P','arrival_time':0,'priority':0,'threads':[{'id':'T','bursts':[{'type':'CPU','duration':1},op]}]}]}
    with pytest.raises(WorkloadValidationError): WorkloadLoader()._build_processes(raw)


def test_cli_output_validation_and_html(tmp_path,capsys):
    w=ROOT/'workloads'/'verification_fcfs.json'; log=tmp_path/'log.jsonl'; metrics=tmp_path/'metrics.json'; html=tmp_path/'replay.html'
    assert main(['--workload',str(w),'--scheduler','fcfs','--log',str(log),'--metrics',str(metrics),'--html',str(html)])==0
    assert 'DISPATCH process=P1 thread=T1' in capsys.readouterr().out
    assert json.loads(log.read_text().splitlines()[0])['event_type']=='CONFIG'
    assert json.loads(metrics.read_text())['final_clock']==7
    assert 'application/json' in html.read_text() and 'Linha do tempo' in html.read_text()
    assert main(['--workload',str(w),'--frames','0','--metrics',str(metrics)])==2
    assert json.loads(metrics.read_text())['final_clock']==7
    assert main(['--workload','missing.json'])==2
    assert 'error:' in capsys.readouterr().err


def test_demo_replay_snapshots_show_accumulated_metrics():
    cfg = Config(scheduler='rr', quantum=3, context_cost=1, page_policy='lru', frames=3, disk_policy='sstf', cache_blocks=4, journal=True)
    engine, report = execute('demo_replay', cfg, capture=True)
    summaries = [snapshot['summary'] for snapshot in engine.snapshots]
    for key, expected in [('page_faults', report['memory']['faults']), ('disk_distance', report['devices']['block']['distance']), ('cache_hits', report['files']['cache_hits'])]:
        assert summaries[0][key] == 0
        assert summaries[-1][key] == expected > 0
        assert [s[key] for s in summaries] == sorted(s[key] for s in summaries)
