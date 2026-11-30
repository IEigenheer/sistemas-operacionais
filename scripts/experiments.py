"""Run controlled comparisons; save raw metrics, event logs and summary CSV."""
from dataclasses import asdict, replace
from pathlib import Path
import csv
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from os_sim.config import Config
from os_sim.core import SimulationEngine
from os_sim.workload import WorkloadLoader
from os_sim.viewer import export_html

BASE = Config(context_cost=1, quantum=3, page_size=64, frames=3, fault_time=4, seed=42)


def cases():
    for policy in ('fcfs', 'rr', 'priority'):
        yield 'E1', policy, 'cpu_bound', replace(BASE, scheduler=policy)
    for quantum in (1, 3, 8):
        yield 'E2', f'q{quantum}', 'cpu_bound', replace(BASE, scheduler='rr', quantum=quantum)
    for frames in (2, 3, 4):
        yield 'E3', f'f{frames}', 'memory_trace', replace(BASE, frames=frames)
    for policy in ('fifo', 'lru', 'clock'):
        yield 'E4', policy, 'memory_trace', replace(BASE, page_policy=policy)
    for policy in ('priority', 'aging'):
        yield 'E5', policy, 'aging_trace', replace(BASE, scheduler=policy, aging_interval=3)
    for policy in ('fcfs', 'sstf', 'scan'):
        yield 'E6', policy, 'disk_trace', replace(BASE, disk_policy=policy)
    for cache in (0, 4):
        yield 'E7', f'cache{cache}', 'files_trace', replace(BASE, cache_blocks=cache)
    for enabled in (False, True):
        yield 'E8', f'journal{int(enabled)}', 'files_trace', replace(BASE, journal=enabled)
    yield 'E9', 'mixed', 'mixed', replace(BASE, scheduler='rr', page_policy='lru', disk_policy='sstf', cache_blocks=4, journal=True)
    yield 'E9', 'io', 'io_bound', BASE


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for group, label, workload, config in cases():
        tag = f'{group}_{label}'
        engine = SimulationEngine(WorkloadLoader().load(ROOT/'workloads'/f'{workload}.json'), config=config, capture=group=='E9' and label=='mixed')
        m = engine.run()
        details = {'config':asdict(config), 'workload':workload, 'metrics':m}
        if config.journal:
            before = engine.fs._image()
            engine.fs.journal.prepare('uncommitted synthetic crash', engine.fs.initial_image)
            engine.fs.recover()
            details['recovery_ok'] = before == engine.fs._image()
        else:
            details['recovery_ok'] = None
        (output/f'{tag}.json').write_text(json.dumps(details,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        (output/f'{tag}.jsonl').write_text(''.join(json.dumps(asdict(r),ensure_ascii=False)+'\n' for r in engine.get_records()),encoding='utf-8')
        if engine.capture:
            export_html(engine, output/'replay_mixed.html')
        low = next((t['waiting'] for t in m['threads'] if t['pid']=='LOW'), None)
        rows.append({'experiment':group,'case':label,'workload':workload,'clock':m['final_clock'],
            'mean_wait':m['mean_wait'],'mean_response':m['mean_response'],'mean_turnaround':m['mean_turnaround'],
            'cpu_utilization':m['cpu_utilization'],'context_switches':m['context_switches'],'context_time':m['context_time'],
            'throughput':m['throughput'],'references':m['memory']['references'],'faults':m['memory']['faults'],
            'fault_rate':m['memory']['fault_rate'],'replacements':m['memory']['replacements'],'low_wait':low,
            'disk_distance':m['devices']['block']['distance'],'disk_wait':m['devices']['block']['mean_wait'],
            'disk_util':m['devices']['block']['utilization'],'char_util':m['devices']['char']['utilization'],
            'cache_hits':m['files']['cache_hits'],'cache_misses':m['files']['cache_misses'],
            'journal_commits':m['files']['journal_commits'],'recovery_ok':details['recovery_ok'],'fs_errors':m['files']['errors']})
    with (output/'summary.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(f'{len(rows)} executions; summary: {output / "summary.csv"}')
    return rows


if __name__ == '__main__':
    run(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'results')
