"""Independent virtual address spaces and global fixed-size page frames."""
from dataclasses import dataclass, field
from collections import deque
from abc import ABC, abstractmethod


@dataclass(slots=True)
class PageEntry:
    present: bool = False
    frame: int | None = None


@dataclass(slots=True)
class PageTable:
    entries: dict[int, PageEntry] = field(default_factory=dict)

    def frame_for(self, page: int) -> int | None:
        entry = self.entries.get(page)
        return entry.frame if entry and entry.present else None

    def map(self, page: int, frame: int) -> None:
        self.entries[page] = PageEntry(True, frame)

    def invalidate(self, page: int) -> None:
        self.entries[page] = PageEntry()


@dataclass(slots=True)
class Frame:
    process_id: str
    page: int
    loaded: int
    touched: int
    referenced: bool = True


class ReplacementPolicy(ABC):
    @abstractmethod
    def victim(self, frames: list[Frame | None]) -> int: ...


class FIFO(ReplacementPolicy):
    def victim(self, frames):
        return min(range(len(frames)), key=lambda i: (frames[i].loaded, i))


class LRU(ReplacementPolicy):
    def victim(self, frames):
        return min(range(len(frames)), key=lambda i: (frames[i].touched, i))


class ClockReplacement(ReplacementPolicy):
    def __init__(self):
        self.hand = 0

    def victim(self, frames):
        while frames[self.hand].referenced:
            frames[self.hand].referenced = False
            self.hand = (self.hand + 1) % len(frames)
        i = self.hand
        self.hand = (self.hand + 1) % len(frames)
        return i


@dataclass(frozen=True, slots=True)
class PageRequest:
    process_id: str
    thread_id: str
    address: int


class MemoryManager:
    def __init__(self, page_size, frames, policy='fifo'):
        if type(page_size) is not int or type(frames) is not int or min(page_size, frames) <= 0:
            raise ValueError('invalid page geometry')
        self.page_size = page_size
        self.frames: list[Frame | None] = [None] * frames
        self.tables: dict[str, PageTable] = {}
        self.policy = {'fifo': FIFO, 'lru': LRU, 'clock': ClockReplacement}[policy]()
        self._order = 0
        self.hits = self.faults = self.replacements = 0
        self.queue: deque[PageRequest] = deque()
        self.active: PageRequest | None = None

    def register(self, pid, table):
        self.tables[pid] = table

    def split(self, address):
        if type(address) is not int or address < 0:
            raise ValueError('invalid logical address')
        return divmod(address, self.page_size)

    def _touch(self, i):
        self._order += 1
        self.frames[i].touched = self._order
        self.frames[i].referenced = True

    def access(self, pid, address):
        page, offset = self.split(address)
        i = self.tables[pid].frame_for(page)
        if i is None:
            self.faults += 1
            return None
        self.hits += 1
        self._touch(i)
        return i * self.page_size + offset

    def load(self, pid, address):
        """Complete original reference atomically; do not count a second reference."""
        page, offset = self.split(address)
        table = self.tables[pid]
        i = table.frame_for(page)
        victim = None
        if i is None:
            if None in self.frames:
                i = self.frames.index(None)
            else:
                i = self.policy.victim(self.frames)
                old = self.frames[i]
                victim = (old.process_id, old.page)
                self.tables[old.process_id].invalidate(old.page)
                self.replacements += 1
            self._order += 1
            self.frames[i] = Frame(pid, page, self._order, self._order)
            table.map(page, i)
        self._touch(i)
        return i, i * self.page_size + offset, victim

    def release(self, pid):
        table = self.tables[pid]
        for i, frame in enumerate(self.frames):
            if frame is not None and frame.process_id == pid:
                table.invalidate(frame.page)
                self.frames[i] = None

    def submit(self, request):
        self.queue.append(request)

    def start_next(self):
        if self.active is None and self.queue:
            self.active = self.queue.popleft()
            return self.active
        return None
