from dataclasses import dataclass, asdict


@dataclass(frozen=True, slots=True)
class Config:
    scheduler: str = 'fcfs'
    quantum: int = 3
    context_cost: int = 0
    aging_interval: int = 5
    page_size: int = 64
    frames: int = 3
    page_policy: str = 'fifo'
    fault_time: int = 4
    block_time: int = 5
    char_time: int = 3
    disk_policy: str = 'fcfs'
    tracks: int = 100
    disk_head: int = 50
    seek_cost: int = 1
    block_size: int = 16
    disk_blocks: int = 64
    cache_blocks: int = 0
    journal: bool = False
    seed: int = 42

    def __post_init__(self):
        choices = {'scheduler': ('fcfs', 'rr', 'priority', 'aging'),
                   'page_policy': ('fifo', 'lru', 'clock'), 'disk_policy': ('fcfs', 'sstf', 'scan')}
        for key, options in choices.items():
            if getattr(self, key) not in options:
                raise ValueError(f'{key}: expected one of {options}')
        for key in ('quantum', 'aging_interval', 'page_size', 'frames', 'fault_time', 'block_time',
                    'char_time', 'tracks', 'block_size', 'disk_blocks'):
            if type(getattr(self, key)) is not int or getattr(self, key) <= 0:
                raise ValueError(f'{key}: must be a positive integer')
        for key in ('context_cost', 'seek_cost', 'cache_blocks', 'disk_head', 'seed'):
            if type(getattr(self, key)) is not int or getattr(self, key) < 0:
                raise ValueError(f'{key}: must be a non-negative integer')
        if self.disk_head >= self.tracks:
            raise ValueError('disk_head must be smaller than tracks')
        if type(self.journal) is not bool:
            raise ValueError('journal must be boolean')
