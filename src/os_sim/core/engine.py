"""Central discrete-event coordination. All simulation time is logical."""
from dataclasses import asdict, replace
from collections.abc import Iterable
from types import SimpleNamespace
from os_sim.domain.pcb import PCB
import json
from copy import copy, deepcopy

from os_sim.config import Config
from os_sim.domain import Process, State, Thread, OperationType
from os_sim.scheduling import SchedulingPolicy, build_scheduler
from os_sim.memory import MemoryManager, PageRequest
from os_sim.devices import Device, IORequest
from os_sim.filesystem import FileSystem, FileSystemError
from os_sim.metrics import Metrics
from .clock import LogicalClock
from .event import Event, EventRecord, EventType as E
from .event_queue import EventQueue


class SimulationEngine:
    def __init__(self, processes: Iterable[Process], scheduler: SchedulingPolicy | None = None,
                 config: Config | None = None, capture=False, allow_empty=False):
        items = list(processes)
        if (not items and not allow_empty) or any(not isinstance(p, Process) for p in items):
            raise ValueError('simulation requires Process objects')
        if len({p.process_id for p in items}) != len(items):
            raise ValueError('duplicate process IDs')
        self.config = config or Config()
        if scheduler is not None:
            if not isinstance(scheduler, SchedulingPolicy):
                raise TypeError('invalid scheduler')
            self.config = replace(self.config, scheduler=scheduler.name,
                                  quantum=scheduler.quantum or self.config.quantum,
                                  aging_interval=getattr(scheduler, 'aging_interval', None) or self.config.aging_interval)
        self.scheduler = scheduler if scheduler is not None else build_scheduler(self.config)
        self.clock, self.events = LogicalClock(), EventQueue()
        self._processes = {p.process_id: p for p in items}
        self._threads = {(p.process_id, t.thread_id): t for p in items for t in p.threads}
        c = self.config
        self.memory = MemoryManager(c.page_size, c.frames, c.page_policy)
        self.devices = {'block': Device('block', c.block_time, c.disk_policy, c.tracks, c.disk_head, c.seek_cost),
                        'char': Device('char', c.char_time, seek_cost=0)}
        self.fs = FileSystem(c.block_size, c.disk_blocks, c.cache_blocks, c.journal)
        self.metrics = Metrics(items)
        self._current_thread = None
        self._switching = False
        self._quantum_left = None
        self._records = []
        self._io_id = 0
        self._ran = False
        self._finished = False
        session_id = "<session>"
        while session_id in self._processes:
            session_id += "_"
        self.session_pcb = PCB(session_id, 0, 0, 0)
        self._session_result = None
        self.capture = capture
        self.snapshots = []
        self.cpu_intervals = []
        for p in items:
            self.memory.register(p.process_id, p.pcb.address_space)
            for t in p.threads:
                if any(op.kind is OperationType.IO and op.device == 'block' and not 0 <= op.track < c.tracks for op in t.operations):
                    raise ValueError('disk track outside configured geometry')
            self.events.schedule(p.arrival_time, E.PROCESS_ARRIVAL, process_id=p.process_id)

    @property
    def current_thread(self):
        return self._current_thread

    @property
    def processes(self):
        return tuple(self._processes.values())

    def get_records(self):
        return tuple(self._records)

    def _record(self, kind, t=None, p=None, description=''):
        self._records.append(EventRecord(self.clock.now, kind,
                                         t.process_id if t else p.process_id if p else None,
                                         t.thread_id if t else None, description or kind.value))

    def _schedule(self, delay, kind, t=None, **payload):
        self.events.schedule(self.clock.now + delay, kind, process_id=t.process_id if t else None,
                             thread_id=t.thread_id if t else None, payload=payload)

    def _timing(self, t):
        return self.metrics.threads[(t.process_id, t.thread_id)]

    def _sync(self, p, cause):
        before = p.state
        after = p.update_aggregate_state()
        if after is not before:
            m = self.metrics.processes[p.process_id]
            if before is State.READY:
                m.leave_ready(self.clock.now)
            if after is State.READY:
                m.ready(self.clock.now)
            if after is State.RUNNING and m.first_cpu is None:
                m.first_cpu = self.clock.now
            if after is State.TERMINATED:
                m.finished = self.clock.now
            self._record(E.PROCESS_STATE, p=p, description=f'{before.value}->{after.value}; cause={cause}')

    def _ready(self, t, cause, sync=True):
        before = t.state
        t.transition_to(State.READY)
        if before is State.BLOCKED:
            t.tcb.logical_stack.pop()
        self._timing(t).ready(self.clock.now)
        self.scheduler.set_time(self.clock.now)
        self.scheduler.enqueue(t)
        self._record(E.THREAD_READY, t, description=f'{before.value}->READY; cause={cause}')
        if sync:
            self._sync(self._processes[t.process_id], cause)

    def _block(self, t, cause):
        t.transition_to(State.BLOCKED)
        t.tcb.logical_stack.append(t.tcb.instruction_index)
        self._current_thread = None
        self._record(E.THREAD_BLOCKED, t, description=f'RUNNING->BLOCKED; cause={cause}')
        self._sync(self._processes[t.process_id], cause)

    def _arrive(self, p):
        self._record(E.PROCESS_ARRIVAL, p=p)
        for t in p.threads:
            self._ready(t, 'admission', sync=False)
        self._sync(p, 'admission')

    def _dispatch_if_possible(self):
        if self._current_thread is not None or self._switching or self.scheduler.is_empty():
            return
        self._switching = True
        cost = self.config.context_cost
        self.metrics.context_switches += 1
        self.metrics.context_time += cost
        self._record(E.CONTEXT_START, description=f'cpu=0 cost={cost}')
        if cost and self.capture:
            self.cpu_intervals.append({'start': self.clock.now, 'end': self.clock.now+cost, 'label': 'context'})
        self._schedule(cost, E.CONTEXT_END)

    def _dispatch(self):
        self._switching = False
        self._record(E.CONTEXT_END, description='cpu=0 context restored')
        self.scheduler.set_time(self.clock.now)
        t = self.scheduler.dequeue_next()
        if t is None:
            raise RuntimeError('context end without a ready thread')
        timing = self._timing(t)
        timing.leave_ready(self.clock.now)
        if timing.first_cpu is None:
            timing.first_cpu = self.clock.now
        t.transition_to(State.RUNNING)
        self._current_thread = t
        self._quantum_left = self.scheduler.quantum
        priority = getattr(self.scheduler, 'last_effective', None)
        detail = 'READY->RUNNING' + (f'; effective_priority={priority}' if priority is not None else '')
        self._record(E.DISPATCH, t, description=detail)
        self._sync(self._processes[t.process_id], 'dispatch')
        self._execute(t)

    def _preempt(self, t):
        self._record(E.QUANTUM_EXPIRED, t)
        self._record(E.PREEMPT, t, description='quantum exhausted')
        self._current_thread = None
        self._ready(t, 'quantum expired')

    def _terminate(self, t):
        p = self._processes[t.process_id]
        t.transition_to(State.TERMINATED)
        self._timing(t).finished = self.clock.now
        self._current_thread = None
        self._record(E.THREAD_TERMINATED, t, description='RUNNING->TERMINATED')
        self._sync(p, 'thread termination')
        if p.all_threads_terminated():
            for alias in list(p.pcb.file_aliases):
                fd = self.fs.close(p.pcb, alias)
                self._record(E.FS_CLOSE, p=p, description=f'auto close fd={fd} alias={alias}')
            self.memory.release(p.process_id)
            self._record(E.MEMORY_RELEASE, p=p)
            self._record(E.PROCESS_TERMINATED, p=p)

    def _execute(self, t):
        while t is self._current_thread:
            op = t.current_operation
            if op is None:
                self._terminate(t)
                return
            if self._quantum_left == 0:
                self._preempt(t)
                return
            if op.kind is OperationType.CPU:
                remaining = t.current_burst()
                duration = min(remaining, self._quantum_left) if self._quantum_left is not None else remaining
                kind = E.CPU_BURST_COMPLETE if duration == remaining else E.QUANTUM_EXPIRED
                self._schedule(duration, kind, t, duration=duration)
                if self.capture:
                    self.cpu_intervals.append({'start': self.clock.now, 'end': self.clock.now+duration,
                                               'label': f'{t.process_id}/{t.thread_id}'})
                return
            if op.kind is OperationType.MEM:
                physical = self.memory.access(t.process_id, op.address)
                page, offset = self.memory.split(op.address)
                if physical is None:
                    self._record(E.PAGE_FAULT, t, description=f'address={op.address} page={page} offset={offset}')
                    self._block(t, 'page fault')
                    self.memory.submit(PageRequest(t.process_id, t.thread_id, op.address))
                    self._start_page()
                    return
                self._record(E.MEMORY_HIT, t, description=f'page={page}')
                self._translation(t, op.address, physical)
            elif op.kind is OperationType.IO:
                self._io_id += 1
                req = IORequest(self._io_id, t.process_id, t.thread_id, op.device,
                                op.blocking, op.track, self.clock.now)
                d = self.devices[op.device]
                d.submit(req)
                self._record(E.IO_REQUEST, t, description=f'device={d.name} id={req.id} blocking={req.blocking} track={req.track}')
                t.advance_operation()
                if req.blocking:
                    self._block(t, f'IO {req.id}')
                self._start_io(d)
                if req.blocking:
                    return
                continue
            elif op.kind is OperationType.FS:
                self._file(t, op)
            t.advance_operation()

    def _cpu_complete(self, event, t):
        if t is not self._current_thread:
            raise RuntimeError('CPU event for non-running thread')
        duration = event.payload['duration']
        t.consume_cpu(duration)
        self.metrics.cpu_time += duration
        self._timing(t).cpu += duration
        self.metrics.processes[t.process_id].cpu += duration
        pcb = self._processes[t.process_id].pcb
        pcb.program_counter += duration
        pcb.registers['cpu_ticks'] = pcb.program_counter
        if self._quantum_left is not None:
            self._quantum_left -= duration
        if event.type is E.CPU_BURST_COMPLETE:
            self._record(E.CPU_BURST_COMPLETE, t, description=f'executed={duration}; pc={t.tcb.program_counter}')
            t.advance_operation()
        self._execute(t)

    def _translation(self, t, address, physical):
        t.tcb.registers['last_physical_address'] = physical
        self._record(E.MEMORY_TRANSLATE, t, description=f'logical={address} physical={physical} frame={physical // self.config.page_size}')

    def _start_page(self):
        req = self.memory.start_next()
        if req:
            t = self._threads[(req.process_id, req.thread_id)]
            self._record(E.PAGE_SERVICE_START, t, description=f'address={req.address}')
            self._schedule(self.config.fault_time, E.PAGE_SERVICE_COMPLETE, t)

    def _page_complete(self, t):
        req = self.memory.active
        page = req.address // self.config.page_size
        resident = self.memory.tables[req.process_id].frame_for(page) is not None
        i, physical, victim = self.memory.load(req.process_id, req.address)
        self._record(E.PAGE_SERVICE_COMPLETE, t, description=f'address={req.address}')
        if victim:
            self._record(E.PAGE_REPLACE, t, description=f'frame={i} victim={victim[0]}:{victim[1]}')
        self._record(E.PAGE_REUSE if resident else E.PAGE_LOAD, t, description=f'frame={i} page={page}')
        self._translation(t, req.address, physical)
        self.memory.active = None
        t.advance_operation()
        self._ready(t, 'page service complete')
        self._start_page()

    def _start_io(self, d):
        started = d.start_next(self.clock.now)
        if started:
            req, duration, distance = started
            t = self._threads[(req.process_id, req.thread_id)]
            self._record(E.IO_START, t, description=f'device={d.name} id={req.id} distance={distance} duration={duration}')
            self._schedule(duration, E.IO_COMPLETE, t, device=d.name)

    def _io_complete(self, d):
        req = d.complete()
        t = self._threads[(req.process_id, req.thread_id)]
        self._record(E.IO_COMPLETE, t, description=f'device={d.name} id={req.id}')
        t.tcb.io_results[req.id] = f'{d.name}:OK'
        self._record(E.INTERRUPT, t, description=f'device={d.name} id={req.id}; mailbox delivered; blocking={req.blocking}')
        if req.blocking:
            self._ready(t, 'IO interrupt')
        self._start_io(d)

    def _file(self, t, op, session=False):
        pcb = self.session_pcb if session else self._processes[t.process_id].pcb
        action = op.action
        before_hits, before_misses = self.fs.cache.hits, self.fs.cache.misses
        journal_count = len(self.fs.journal.records) if self.fs.journal else 0
        try:
            if action in ('create', 'mkdir'):
                result = self.fs.create(op.path, 'file' if action == 'create' else 'directory', op.permissions, self.clock.now)
            elif action == 'open':
                result = self.fs.open(pcb, op.path, op.mode, op.fd)
            elif action == 'read':
                result = self.fs.read(pcb, op.fd, op.size).decode('utf-8', errors='replace')
            elif action == 'write':
                result = self.fs.write(pcb, op.fd, op.data, self.clock.now)
            elif action == 'close':
                result = self.fs.close(pcb, op.fd)
            elif action == 'remove':
                result = self.fs.remove(op.path, self.clock.now)
            elif action == 'list':
                result = self.fs.list(op.path)
            else:
                raise FileSystemError('unknown file action')
            t.tcb.file_results[str(t.tcb.instruction_index)] = str(result)
            self._record(E['FS_'+action.upper()], t, description=f'path={op.path!r} alias={op.fd!r} result={result!r}')
            if action == 'read':
                self._record(E.FS_CACHE, t, description=f'hits={self.fs.cache.hits-before_hits} misses={self.fs.cache.misses-before_misses}')
            if self.fs.journal and len(self.fs.journal.records) > journal_count:
                self._record(E.FS_JOURNAL_COMMIT, t, description=f'tx={self.fs.journal.records[-1][0]} action={action}')
            return result
        except FileSystemError as exc:
            self.fs.errors += 1
            t.tcb.file_results[str(t.tcb.instruction_index)] = f'ERROR: {exc}'
            self._record(E.FS_ERROR, t, description=f'{action}: {exc}')
            if session:
                raise

    def _handle(self, event):
        t = self._threads.get((event.process_id, event.thread_id))
        if event.type is E.INTERACTIVE_FS:
            t = SimpleNamespace(process_id=self.session_pcb.process_id, thread_id=None, tcb=SimpleNamespace(file_results={}, instruction_index=0))
            try:
                self._session_result = (self._file(t, event.payload['operation'], session=True), None)
            except FileSystemError as exc:
                self._session_result = (None, exc)
        elif event.type is E.PROCESS_ARRIVAL:
            self._arrive(self._processes[event.process_id])
        elif event.type is E.CONTEXT_END:
            self._dispatch()
        elif event.type in (E.CPU_BURST_COMPLETE, E.QUANTUM_EXPIRED):
            self._cpu_complete(event, t)
        elif event.type is E.PAGE_SERVICE_COMPLETE:
            self._page_complete(t)
        elif event.type is E.IO_COMPLETE:
            self._io_complete(self.devices[event.payload['device']])
        else:
            raise RuntimeError(f'unsupported event {event.type}')

    def _snapshot(self):
        if not self.capture:
            return
        label = lambda t: f'{t.process_id}/{t.thread_id}'
        req = lambda r: f'{r.process_id}/{r.thread_id}' if r else None
        report = self.report()
        self.snapshots.append({'time': self.clock.now, 'record_count': len(self._records),
            'summary': {'cpu_utilization': report['cpu_utilization'],
                        'context_switches': report['context_switches'],
                        'page_faults': report['memory']['faults'],
                        'disk_distance': report['devices']['block']['distance'],
                        'cache_hits': report['files']['cache_hits']},
            'cpu': label(self._current_thread) if self._current_thread else 'context' if self._switching else 'idle',
            'threads': {label(t): t.state.value for t in self._threads.values()},
            'ready': [label(t) for t in self.scheduler.waiting()],
            'frames': [f'{f.process_id}:p{f.page}' if f else None for f in self.memory.frames],
            'pager': {'active': req(self.memory.active), 'queue': [req(r) for r in self.memory.queue]},
            'devices': {name: {'active': req(d.active), 'queue': [req(r) for r in d.queue],
                               'head': d.head if name == 'block' else None} for name, d in self.devices.items()}})

    def _start(self):
        if not self._ran:
            self._ran = True
            self._record(E.CONFIG, description=json.dumps(asdict(self.config), sort_keys=True))
            self._snapshot()

    @property
    def finished(self):
        return self._finished

    def step(self):
        self._start()
        if self.events.is_empty():
            self._finish()
            return None
        event = self.events.pop_next()
        self.clock.advance_to(event.time)
        self.scheduler.set_time(self.clock.now)
        self._handle(event)
        nxt = self.events.peek()
        if nxt is None or nxt.time != self.clock.now:
            self._dispatch_if_possible()
        self._snapshot()
        if self.events.is_empty():
            self._finish()
        return event

    def _finish(self):
        if any(p.state is not State.TERMINATED for p in self.processes):
            raise RuntimeError('simulation ended with unfinished processes')
        self._finished = True

    def until(self, time):
        if type(time) is not int or time < self.clock.now:
            raise ValueError('target must be an integer at or after the current clock')
        self._start()
        while self.events.peek() is not None and self.events.peek().time <= time:
            self.step()
        return self.report()

    def interactive_file(self, operation):
        if not self._ran:
            # Preparation events must not consume scheduled workload arrivals.
            preparation = EventQueue()
            event = preparation.schedule(self.clock.now, E.INTERACTIVE_FS, payload={'operation': operation})
            self._session_result = None
            self._handle(event)
            self._snapshot()
            result, error = self._session_result
            if error:
                raise error
            return result
        self._start()
        event = self.events.schedule(self.clock.now, E.INTERACTIVE_FS, payload={'operation': operation})
        self._session_result = None
        while self._session_result is None:
            self.step()
        result, error = self._session_result
        if error:
            raise error
        return result

    def run(self):
        if self._finished:
            raise RuntimeError('engine is single-use')
        self._start()
        while not self.events.is_empty():
            self.step()
        if not self._finished:
            self._finish()
        return self.report()

    def report(self):
        if self._finished:
            return self.metrics.report(self.clock.now, self.memory, self.devices, self.fs)
        metrics = deepcopy(self.metrics)
        devices = {name: copy(device) for name, device in self.devices.items()}
        for device in devices.values():
            if device.finish_at is not None:
                device.busy_time -= max(0, device.finish_at - self.clock.now)
        for item in self.events._items:
            event = item.event
            if event.type is E.CONTEXT_END and self._switching:
                metrics.context_time -= max(0, event.time - self.clock.now)
            if event.type in (E.CPU_BURST_COMPLETE, E.QUANTUM_EXPIRED) and self._current_thread:
                elapsed = event.payload['duration'] - (event.time - self.clock.now)
                elapsed = max(0, elapsed)
                metrics.cpu_time += elapsed
                metrics.threads[(event.process_id, event.thread_id)].cpu += elapsed
                metrics.processes[event.process_id].cpu += elapsed
        return metrics.report(self.clock.now, self.memory, devices, self.fs, partial=True)
