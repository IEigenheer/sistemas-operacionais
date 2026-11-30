from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Mapping


class EventType(str, Enum):
    CONFIG = "CONFIG"
    PROCESS_ARRIVAL = "PROCESS_ARRIVAL"
    PROCESS_STATE = "PROCESS_STATE"
    THREAD_READY = "THREAD_READY"
    DISPATCH = "DISPATCH"
    CPU_BURST_COMPLETE = "CPU_BURST_COMPLETE"
    QUANTUM_EXPIRED = "QUANTUM_EXPIRED"
    PREEMPT = "PREEMPT"
    CONTEXT_START = "CONTEXT_START"
    CONTEXT_END = "CONTEXT_END"
    THREAD_BLOCKED = "THREAD_BLOCKED"
    THREAD_TERMINATED = "THREAD_TERMINATED"
    PROCESS_TERMINATED = "PROCESS_TERMINATED"
    MEMORY_HIT = "MEMORY_HIT"
    PAGE_FAULT = "PAGE_FAULT"
    PAGE_SERVICE_START = "PAGE_SERVICE_START"
    PAGE_SERVICE_COMPLETE = "PAGE_SERVICE_COMPLETE"
    PAGE_REPLACE = "PAGE_REPLACE"
    PAGE_LOAD = "PAGE_LOAD"
    PAGE_REUSE = "PAGE_REUSE"
    MEMORY_TRANSLATE = "MEMORY_TRANSLATE"
    MEMORY_RELEASE = "MEMORY_RELEASE"
    IO_REQUEST = "IO_REQUEST"
    IO_START = "IO_START"
    IO_COMPLETE = "IO_COMPLETE"
    INTERRUPT = "INTERRUPT"
    INTERACTIVE_FS = "INTERACTIVE_FS"
    FS_CREATE = "FS_CREATE"
    FS_MKDIR = "FS_MKDIR"
    FS_OPEN = "FS_OPEN"
    FS_READ = "FS_READ"
    FS_WRITE = "FS_WRITE"
    FS_CLOSE = "FS_CLOSE"
    FS_REMOVE = "FS_REMOVE"
    FS_LIST = "FS_LIST"
    FS_CACHE = "FS_CACHE"
    FS_JOURNAL_COMMIT = "FS_JOURNAL_COMMIT"
    FS_ERROR = "FS_ERROR"


@dataclass(frozen=True, slots=True)
class Event:
    time: int
    sequence: int
    type: EventType
    process_id: str | None = None
    thread_id: str | None = None
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.time, bool) or not isinstance(self.time, int):
            raise TypeError("event time must be an integer")
        if self.time < 0:
            raise ValueError("event time cannot be negative")
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, int):
            raise TypeError("event sequence must be an integer")
        if self.sequence < 0:
            raise ValueError("event sequence cannot be negative")
        if not isinstance(self.type, EventType):
            raise TypeError("event type must be an EventType")
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))


@dataclass(frozen=True, slots=True)
class EventRecord:
    time: int
    event_type: EventType
    process_id: str | None
    thread_id: str | None
    description: str
