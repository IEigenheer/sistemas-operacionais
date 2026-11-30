"""Logical I/O devices, interchangeable request selection policies."""
from dataclasses import dataclass
from abc import ABC, abstractmethod


@dataclass(frozen=True, slots=True)
class IORequest:
    id: int
    process_id: str
    thread_id: str
    device: str
    blocking: bool
    track: int
    submitted: int


class DevicePolicy(ABC):
    @abstractmethod
    def select(self, queue, head, tracks): ...


class FCFSDevice(DevicePolicy):
    def select(self, queue, head, tracks):
        return 0, abs(queue[0].track - head)


class SSTF(DevicePolicy):
    def select(self, queue, head, tracks):
        i = min(range(len(queue)), key=lambda i: (abs(queue[i].track - head), queue[i].id))
        return i, abs(queue[i].track - head)


class SCAN(DevicePolicy):
    def __init__(self):
        self.direction = 1

    def select(self, queue, head, tracks):
        same = [i for i, req in enumerate(queue) if (req.track - head) * self.direction >= 0]
        if same:
            i = min(same, key=lambda i: (abs(queue[i].track - head), queue[i].id))
            return i, abs(queue[i].track - head)
        end = tracks - 1 if self.direction == 1 else 0
        self.direction *= -1
        i = min(range(len(queue)), key=lambda i: (abs(queue[i].track - end), queue[i].id))
        return i, abs(end - head) + abs(queue[i].track - end)


class Device:
    def __init__(self, name, service_time, policy='fcfs', tracks=100, head=50, seek_cost=1):
        self.name = name
        self.service_time = service_time
        self.policy = {'fcfs': FCFSDevice, 'sstf': SSTF, 'scan': SCAN}[policy]()
        self.tracks = tracks
        self.head = head
        self.seek_cost = seek_cost
        self.queue: list[IORequest] = []
        self.active: IORequest | None = None
        self.busy_time = self.distance = self.completed = self.total_wait = 0
        self.finish_at = None
        self.service_order = []

    def submit(self, request):
        if self.name == 'block' and not 0 <= request.track < self.tracks:
            raise ValueError('disk track out of range')
        self.queue.append(request)

    def start_next(self, now):
        if self.active is not None or not self.queue:
            return None
        i, distance = self.policy.select(self.queue, self.head, self.tracks) if self.name == 'block' else (0, 0)
        self.active = self.queue.pop(i)
        self.distance += distance
        self.total_wait += now - self.active.submitted
        duration = self.service_time + distance * self.seek_cost
        self.busy_time += duration
        self.finish_at = now + duration
        self.service_order.append(self.active.track if self.name == 'block' else self.active.id)
        return self.active, duration, distance

    def complete(self):
        request = self.active
        if request is None:
            raise RuntimeError('no active request')
        if self.name == 'block':
            self.head = request.track
        self.active = None
        self.finish_at = None
        self.completed += 1
        return request
