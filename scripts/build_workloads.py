"""Generate the fixed, versioned, human-readable example workloads."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'workloads'
ROOT.mkdir(exist_ok=True)

def cpu(n): return {'type': 'CPU', 'duration': n}
def mem(page): return {'type': 'MEM', 'address': page*64+3}
def io(device, blocking=True, track=None):
    return {'type': 'IO', 'device': device, 'blocking': blocking, **({'track': track} if track is not None else {})}
def fs(action, **kw): return {'type': 'FS', 'action': action, **kw}
def thread(tid, *ops): return {'id': tid, 'bursts': list(ops)}
def p(pid, at, pr, *threads): return {'id': pid, 'arrival_time': at, 'priority': pr, 'threads': list(threads)}
def save(name, *ps): (ROOT / (name+'.json')).write_text(json.dumps({'processes':list(ps)}, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')

save('verification_fcfs', p('P1',0,2,thread('T1',cpu(4))), p('P2',1,2,thread('T2',cpu(2))),p('P3',1,2,thread('T3',cpu(1))))
save('cpu_bound', p('P1',0,4,thread('T1',cpu(18))),p('P2',1,1,thread('T2',cpu(4))),p('P3',2,2,thread('T3',cpu(9))),p('P4',3,0,thread('T4',cpu(3))),p('P5',5,3,thread('T5',cpu(12))))
save('io_bound', p('P1',0,2,thread('T1',cpu(1),io('block',track=60),cpu(1),io('char'),cpu(1))),
     p('P2',0,1,thread('T2',cpu(1),io('block',track=20),cpu(1),io('block',track=75),cpu(1))),
     p('P3',1,3,thread('T3',cpu(1),io('char'),cpu(1),io('block',track=90),cpu(1))))
save('mixed', p('P1',0,2,thread('T1',cpu(2),mem(0),fs('mkdir',path='/dados'),fs('create',path='/dados/a.txt'),fs('open',path='/dados/a.txt',mode='rw',fd='a'),fs('write',fd='a',data='Simulacao de sistemas operacionais.'),fs('close',fd='a'),io('block',track=60),cpu(3),fs('open',path='/dados/a.txt',fd='a'),fs('read',fd='a'),fs('close',fd='a'),mem(1),cpu(2)),
     thread('T2',cpu(3),mem(2),io('char',False),cpu(5),mem(0),cpu(1))),
     p('P2',1,1,thread('T3',cpu(3),mem(0),io('char'),mem(1),cpu(4),mem(2),cpu(1))),
     p('P3',3,3,thread('T4',cpu(6),io('block',track=25),mem(0),cpu(2))))
save('memory_trace', p('P1',0,1,thread('T1',cpu(1),*[op for page in [0,1,2,0,3,0,1,2,3,0,1,2,0,3,0,1] for op in (mem(page),cpu(1))])))
save('aging_trace', p('P0',0,0,thread('T0',cpu(10))),p('LOW',0,6,thread('TL',cpu(2))),
     *[p(f'H{i}',1+(i-1)*6,0,thread(f'TH{i}',cpu(5))) for i in range(1,9)])
save('disk_trace', p('P1',0,1,thread('T1',cpu(1),*[io('block',False,x) for x in [55,95,10,80,15,65,5,75]],cpu(1))))
save('files_trace', p('P1',0,1,thread('T1',cpu(1),fs('mkdir',path='/docs'),fs('create',path='/docs/a'),fs('open',path='/docs/a',mode='rw',fd='w'),fs('write',fd='w',data='abcdefghijklmnopqrstuvwxyz0123456789'),fs('close',fd='w'),
     *[op for i in range(3) for op in (fs('open',path='/docs/a',fd='r'),fs('read',fd='r'),fs('close',fd='r'))],fs('list',path='/docs'),cpu(1))))
save('verification_io', p('P1',0,1,thread('T1',cpu(1),io('char'),cpu(1)),thread('T2',cpu(2),io('char',False),cpu(1))))
save('verification_memory', p('P1',0,1,thread('T1',cpu(1),mem(0),mem(0),mem(1),mem(0),cpu(1))))
save('verification_files',p('P1',0,1,thread('T1',cpu(1),fs('mkdir',path='/dir'),fs('create',path='/dir/f'),fs('open',path='/dir/f',mode='rw',fd='f'),fs('write',fd='f',data='hello world'),fs('close',fd='f'),fs('open',path='/dir/f',fd='f'),fs('read',fd='f'),fs('close',fd='f'),fs('read',fd='f'),fs('list',path='/dir'),fs('remove',path='/dir/f'),fs('remove',path='/dir'),cpu(1))))
