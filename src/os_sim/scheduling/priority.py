from itertools import count
from os_sim.domain import State, Thread
from .base import SchedulingPolicy


class PriorityPolicy(SchedulingPolicy):
    """Non-preemptive. Lower number is better; ties use ready insertion order."""
    name = 'priority'

    def __init__(self, aging_interval: int | None = None):
        if aging_interval is not None and (type(aging_interval) is not int or aging_interval <= 0):
            raise ValueError('aging interval must be positive')
        self.aging_interval = aging_interval
        if aging_interval is not None:
            self.name = 'aging'
        self._queue = []
        self._sequence = count()
        self.now = 0
        self.last_effective = None

    def set_time(self, now):
        self.now = now

    def enqueue(self, thread):
        if not isinstance(thread, Thread) or thread.state is not State.READY:
            raise ValueError('priority accepts only READY threads')
        self._queue.append((next(self._sequence), self.now, thread))

    def effective(self, item):
        seq, entered, thread = item
        bonus = (self.now - entered) // self.aging_interval if self.aging_interval else 0
        return thread.priority - bonus, seq

    def dequeue_next(self):
        if not self._queue:
            return None
        index = min(range(len(self._queue)), key=lambda i: self.effective(self._queue[i]))
        self.last_effective = self.effective(self._queue[index])[0]
        return self._queue.pop(index)[2]

    def is_empty(self):
        return not self._queue

    def __len__(self):
        return len(self._queue)

    def waiting(self):
        return tuple(item[2] for item in sorted(self._queue, key=self.effective))
