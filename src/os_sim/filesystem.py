"""In-memory hierarchical file system: chained blocks, OFT, LRU cache and redo journal."""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import PurePosixPath


class FileSystemError(ValueError):
    pass


@dataclass(slots=True)
class FCB:
    name: str
    kind: str
    permissions: str
    created: int
    modified: int
    size: int = 0
    first_block: int | None = None
    children: dict[str, 'FCB'] = field(default_factory=dict)


@dataclass(slots=True)
class DataBlock:
    data: bytes
    next_block: int | None = None


@dataclass(slots=True)
class OpenFile:
    node: FCB
    mode: str
    offset: int = 0


class BlockCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.entries = OrderedDict()
        self.hits = self.misses = 0

    def read(self, i, disk):
        if i in self.entries:
            self.hits += 1
            self.entries.move_to_end(i)
            return self.entries[i]
        self.misses += 1
        data = disk[i].data
        self.put(i, data)
        return data

    def put(self, i, data):
        if not self.capacity:
            return
        self.entries[i] = data
        self.entries.move_to_end(i)
        if len(self.entries) > self.capacity:
            self.entries.popitem(last=False)

    def invalidate(self, i):
        self.entries.pop(i, None)


class RedoJournal:
    """Logical write-ahead redo records: full post-images, commit markers, replay."""
    def __init__(self):
        self.records = []
        self.next_id = 1

    def prepare(self, action, image):
        tx = self.next_id
        self.next_id += 1
        self.records.append((tx, 'REDO', action, deepcopy(image)))
        return tx

    def commit(self, tx):
        self.records.append((tx, 'COMMIT', '', None))

    def recover(self, initial):
        image = deepcopy(initial)
        pending = {}
        for tx, kind, action, payload in self.records:
            if kind == 'REDO':
                pending[tx] = payload
            elif tx in pending:
                image = deepcopy(pending.pop(tx))
        return image


class FileSystem:
    def __init__(self, block_size=16, block_count=64, cache_blocks=0, journal=False):
        self.root = FCB('/', 'directory', 'rw', 0, 0)
        self.disk: dict[int, DataBlock] = {}
        self.block_size, self.block_count = block_size, block_count
        self.cache = BlockCache(cache_blocks)
        self.journal = RedoJournal() if journal else None
        self.initial_image = deepcopy((self.root, self.disk))
        self.open_table: dict[int, OpenFile] = {}
        self.next_handle = 1
        self.errors = 0

    @staticmethod
    def _parts(path):
        if not isinstance(path, str) or not path.startswith('/') or any(p in ('..', '.') for p in path.split('/')):
            raise FileSystemError('expected absolute canonical path without . or ..')
        return [part for part in path.split('/') if part]

    def _resolve(self, parts):
        node = self.root
        for part in parts:
            if node.kind != 'directory' or 'r' not in node.permissions:
                raise FileSystemError('directory traversal denied')
            if part not in node.children:
                raise FileSystemError('path not found')
            node = node.children[part]
        return node

    def resolve(self, path):
        return self._resolve(self._parts(path))

    def _parent(self, path):
        parts = self._parts(path)
        if not parts:
            raise FileSystemError('cannot modify root entry')
        parent = self._resolve(parts[:-1])
        if parent.kind != 'directory' or 'w' not in parent.permissions:
            raise FileSystemError('parent is not a writable directory')
        return parent, parts[-1]

    def _chain(self, node):
        ids = []
        i = node.first_block
        while i is not None:
            ids.append(i)
            i = self.disk[i].next_block
        return ids

    def _image(self):
        return deepcopy((self.root, self.disk))

    def _mutate(self, action, fn):
        # Validate and stage a post-image on a private copy; record redo + commit
        # before publishing to the live file system. Keep live FCB identities for OFT.
        if self.journal is None:
            return fn(self)
        staged = FileSystem(self.block_size, self.block_count, self.cache.capacity)
        staged.root, staged.disk, staged.open_table, staged.cache = deepcopy(
            (self.root, self.disk, self.open_table, self.cache))
        result = fn(staged)
        tx = self.journal.prepare(action, staged._image())
        self.journal.commit(tx)
        return fn(self)

    def create(self, path, kind, permissions, now):
        if kind not in ('file', 'directory') or permissions not in ('r', 'w', 'rw', ''):
            raise FileSystemError('invalid type or permissions')
        def mutate(fs):
            parent, name = fs._parent(path)
            if name in parent.children:
                raise FileSystemError('path already exists')
            parent.children[name] = FCB(name, kind, permissions, now, now)
            parent.modified = now
            return path
        return self._mutate('create', mutate)

    def list(self, path):
        node = self.resolve(path)
        if node.kind != 'directory' or 'r' not in node.permissions:
            raise FileSystemError('listing denied')
        return sorted(node.children)

    def open(self, pcb, path, mode, alias):
        node = self.resolve(path)
        if node.kind != 'file' or mode not in ('r', 'w', 'rw') or not set(mode) <= set(node.permissions):
            raise FileSystemError('open denied')
        if alias in pcb.file_aliases:
            raise FileSystemError('descriptor alias already open')
        fd, handle = pcb.next_fd, self.next_handle
        pcb.next_fd += 1
        self.next_handle += 1
        pcb.open_files[fd] = handle
        pcb.file_aliases[alias] = fd
        self.open_table[handle] = OpenFile(node, mode)
        return fd

    def _entry(self, pcb, alias):
        if alias not in pcb.file_aliases:
            raise FileSystemError('descriptor is closed or invalid')
        fd = pcb.file_aliases[alias]
        return fd, self.open_table[pcb.open_files[fd]]

    def close(self, pcb, alias):
        fd, _ = self._entry(pcb, alias)
        del self.open_table[pcb.open_files.pop(fd)]
        del pcb.file_aliases[alias]
        return fd

    def read(self, pcb, alias, size=0):
        _, entry = self._entry(pcb, alias)
        if 'r' not in entry.mode or 'r' not in entry.node.permissions:
            raise FileSystemError('read denied')
        start = entry.offset
        stop = min(entry.node.size, start + size) if size else entry.node.size
        if start >= stop:
            return b''
        chunks = self._chain(entry.node)
        first, last = start // self.block_size, (stop - 1) // self.block_size
        data = b''.join(self.cache.read(i, self.disk) for i in chunks[first:last+1])
        entry.offset = stop
        return data[start % self.block_size:start % self.block_size + stop - start]

    def _write_entry(self, entry, data, now):
        node = entry.node
        old_ids = self._chain(node)
        old = b''.join(self.disk[i].data for i in old_ids)
        start = entry.offset
        content = old[:start] + data + old[start + len(data):]
        n = (len(content) + self.block_size - 1) // self.block_size
        free = [i for i in range(self.block_count) if i not in self.disk]
        if n > len(old_ids) + len(free):
            raise FileSystemError('disk full')
        ids = (old_ids + free)[:n]
        for i in old_ids[n:]:
            del self.disk[i]
            self.cache.invalidate(i)
        for pos, i in enumerate(ids):
            chunk = content[pos*self.block_size:(pos+1)*self.block_size]
            self.disk[i] = DataBlock(chunk, ids[pos+1] if pos+1 < n else None)
            # Write-through: update existing cache entries; no write allocate.
            if i in self.cache.entries:
                self.cache.put(i, chunk)
        node.first_block = ids[0] if ids else None
        node.size = len(content)
        node.modified = now
        entry.offset += len(data)
        return len(data)

    def write(self, pcb, alias, text, now):
        fd, entry = self._entry(pcb, alias)
        if 'w' not in entry.mode or 'w' not in entry.node.permissions:
            raise FileSystemError('write denied')
        handle = pcb.open_files[fd]
        data = text.encode('utf-8')
        return self._mutate('write', lambda fs: fs._write_entry(fs.open_table[handle], data, now))

    def remove(self, path, now):
        def mutate(fs):
            parent, name = fs._parent(path)
            if name not in parent.children:
                raise FileSystemError('path not found')
            node = parent.children[name]
            if node.children or any(entry.node is node for entry in fs.open_table.values()):
                raise FileSystemError('directory not empty or file open')
            for i in fs._chain(node):
                del fs.disk[i]
                fs.cache.invalidate(i)
            del parent.children[name]
            parent.modified = now
            return path
        return self._mutate('remove', mutate)

    def recover(self):
        """Simulate restart: recover committed persistent objects, drop volatile OFT/cache."""
        if self.journal is None:
            raise FileSystemError('journal disabled')
        if self.open_table:
            raise FileSystemError('close all descriptors before offline recovery')
        self.root, self.disk = self.journal.recover(self.initial_image)
        self.cache.entries.clear()
