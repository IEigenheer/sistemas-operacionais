from dataclasses import dataclass, asdict
from statistics import mean


@dataclass(slots=True)
class Timing:
    arrival: int
    ready_since: int | None = None
    first_cpu: int | None = None
    finished: int | None = None
    waiting: int = 0
    cpu: int = 0

    def ready(self, now):
        self.ready_since = now

    def leave_ready(self, now):
        if self.ready_since is not None:
            self.waiting += now - self.ready_since
            self.ready_since = None

    def result(self, now=None):
        return {'arrival': self.arrival, 'finish': self.finished,
                'turnaround': self.finished - self.arrival if self.finished is not None else None,
                'waiting': self.waiting + (now - self.ready_since if now is not None and self.ready_since is not None else 0), 'response': self.first_cpu - self.arrival if self.first_cpu is not None else None,
                'cpu': self.cpu}


class Metrics:
    def __init__(self, processes):
        self.threads = {(p.process_id, t.thread_id): Timing(p.arrival_time) for p in processes for t in p.threads}
        self.processes = {p.process_id: Timing(p.arrival_time) for p in processes}
        self.cpu_time = self.context_time = self.context_switches = 0

    def report(self, end, memory, devices, fs, partial=False):
        threads = [{'pid': p, 'tid': t, **timing.result(end if partial else None)} for (p, t), timing in self.threads.items()]
        processes = [{'pid': p, **timing.result(end if partial else None)} for p, timing in self.processes.items()]
        refs = memory.hits + memory.faults
        ratio = lambda n, d: n / d if d else 0.0
        return {'final_clock': end, 'cpu_time': self.cpu_time, 'cpu_utilization': ratio(self.cpu_time, end),
                'context_switches': self.context_switches, 'context_time': self.context_time,
                'context_utilization': ratio(self.context_time, end),
                'idle_time': end - self.cpu_time - self.context_time,
                'throughput': ratio(sum(p['finish'] is not None for p in processes), end), 'threads': threads, 'processes': processes,
                'mean_wait': mean([t['waiting'] for t in threads] or [0]),
                'mean_turnaround': mean([t['turnaround'] for t in threads if t['turnaround'] is not None] or [0]),
                'mean_response': mean([t['response'] for t in threads if t['response'] is not None] or [0]),
                'memory': {'references': refs, 'hits': memory.hits, 'faults': memory.faults,
                           'fault_rate': ratio(memory.faults, refs), 'replacements': memory.replacements},
                'devices': {name: {'busy_time': d.busy_time, 'utilization': ratio(d.busy_time, end),
                                  'completed': d.completed, 'distance': d.distance,
                                  'mean_wait': ratio(d.total_wait, d.completed), 'service_order': d.service_order}
                            for name, d in devices.items()},
                'files': {'errors': fs.errors, 'cache_hits': fs.cache.hits, 'cache_misses': fs.cache.misses,
                          'cache_hit_rate': ratio(fs.cache.hits, fs.cache.hits + fs.cache.misses),
                          'journal_commits': sum(k == 'COMMIT' for _, k, _, _ in fs.journal.records) if fs.journal else 0,
                          'used_blocks': len(fs.disk), 'open_handles': len(fs.open_table)}}
