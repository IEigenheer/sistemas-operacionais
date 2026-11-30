import json
from pathlib import Path
from os_sim.domain import Process, Thread, Operation, OperationType


class WorkloadValidationError(ValueError):
    pass


class WorkloadLoader:
    def load(self, path):
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise WorkloadValidationError(f'cannot load {path}: {exc}') from exc
        return self._build_processes(data)

    @staticmethod
    def _object(value, loc):
        if not isinstance(value, dict):
            raise WorkloadValidationError(f'{loc}: expected object')
        return value

    @staticmethod
    def _string(obj, key, loc):
        value = obj.get(key)
        if not isinstance(value, str) or not value.strip():
            raise WorkloadValidationError(f'{loc}.{key}: expected non-empty string')
        return value

    @staticmethod
    def _integer(obj, key, loc, minimum=None):
        value = obj.get(key)
        if type(value) is not int or minimum is not None and value < minimum:
            raise WorkloadValidationError(f'{loc}.{key}: expected integer' + (f' >= {minimum}' if minimum is not None else ''))
        return value

    @staticmethod
    def _list(obj, key, loc):
        value = obj.get(key)
        if not isinstance(value, list) or not value:
            raise WorkloadValidationError(f'{loc}.{key}: expected non-empty list')
        return value

    @staticmethod
    def _keys(obj, allowed, loc):
        extra = set(obj) - set(allowed)
        if extra:
            raise WorkloadValidationError(f'{loc}: unknown fields {sorted(extra)}')

    def _operation(self, raw, loc):
        obj = self._object(raw, loc)
        try:
            kind = OperationType(obj.get('type'))
        except (ValueError, TypeError) as exc:
            raise WorkloadValidationError(f'{loc}.type: expected CPU, MEM, IO or FS') from exc
        if kind is OperationType.CPU:
            self._keys(obj, ('type', 'duration'), loc)
            return Operation(kind, duration=self._integer(obj, 'duration', loc, 1))
        if kind is OperationType.MEM:
            self._keys(obj, ('type', 'address'), loc)
            return Operation(kind, address=self._integer(obj, 'address', loc, 0))
        if kind is OperationType.IO:
            self._keys(obj, ('type', 'device', 'blocking', 'track'), loc)
            device = self._string(obj, 'device', loc)
            blocking = obj.get('blocking', True)
            if device not in ('block', 'char') or type(blocking) is not bool:
                raise WorkloadValidationError(f'{loc}: invalid device or blocking flag')
            track = self._integer(obj, 'track', loc, 0) if 'track' in obj else 0
            if device == 'char' and 'track' in obj:
                raise WorkloadValidationError(f'{loc}: char has no track')
            return Operation(kind, device=device, blocking=blocking, track=track)
        action = self._string(obj, 'action', loc)
        fields = {'create': ('path', 'permissions'), 'mkdir': ('path', 'permissions'),
                  'open': ('path', 'mode', 'fd'), 'read': ('fd', 'size'), 'write': ('fd', 'data'),
                  'close': ('fd',), 'remove': ('path',), 'list': ('path',)}
        if action not in fields:
            raise WorkloadValidationError(f'{loc}: invalid FS action')
        self._keys(obj, ('type', 'action', *fields[action]), loc)
        args = {'action': action}
        for key in ('path', 'fd'):
            if key in fields[action]:
                args[key] = self._string(obj, key, loc)
        if 'path' in args and (not args['path'].startswith('/') or any(p in ('.', '..') for p in args['path'].split('/'))):
            raise WorkloadValidationError(f'{loc}.path: expected absolute path without . or ..')
        if 'permissions' in fields[action]:
            args['permissions'] = obj.get('permissions', 'rw')
            if args['permissions'] not in ('r', 'w', 'rw', ''):
                raise WorkloadValidationError(f'{loc}: invalid permissions')
        if 'mode' in fields[action]:
            args['mode'] = obj.get('mode', 'r')
            if args['mode'] not in ('r', 'w', 'rw'):
                raise WorkloadValidationError(f'{loc}: invalid mode')
        if action == 'read':
            args['size'] = self._integer(obj, 'size', loc, 0) if 'size' in obj else 0
        if action == 'write':
            args['data'] = obj.get('data')
            if not isinstance(args['data'], str):
                raise WorkloadValidationError(f'{loc}.data: expected string')
        return Operation(kind, **args)

    def _build_processes(self, data):
        root = self._object(data, 'root')
        self._keys(root, ('processes',), 'root')
        processes, pids, tids = [], set(), set()
        for i, raw in enumerate(self._list(root, 'processes', 'root')):
            loc = f'processes[{i}]'
            obj = self._object(raw, loc)
            self._keys(obj, ('id', 'arrival_time', 'priority', 'threads'), loc)
            pid = self._string(obj, 'id', loc)
            if pid in pids:
                raise WorkloadValidationError(f'{loc}: duplicate process ID')
            pids.add(pid)
            arrival = self._integer(obj, 'arrival_time', loc, 0)
            priority = self._integer(obj, 'priority', loc)
            threads = []
            for j, raw_thread in enumerate(self._list(obj, 'threads', loc)):
                tl = f'{loc}.threads[{j}]'
                tr = self._object(raw_thread, tl)
                self._keys(tr, ('id', 'bursts'), tl)
                tid = self._string(tr, 'id', tl)
                if tid in tids:
                    raise WorkloadValidationError(f'{tl}: duplicate thread ID')
                tids.add(tid)
                ops = [self._operation(b, f'{tl}.bursts[{k}]') for k, b in enumerate(self._list(tr, 'bursts', tl))]
                if not any(op.kind is OperationType.CPU for op in ops):
                    raise WorkloadValidationError(f'{tl}: needs at least one CPU burst')
                threads.append(Thread(tid, pid, ops))
            processes.append(Process(pid, arrival, priority, threads, arrival))
        return processes
