from .base import SchedulingPolicy
from .fcfs import FCFSPolicy
from .rr import RoundRobinPolicy
from .priority import PriorityPolicy


def build_scheduler(config):
    if config.scheduler == 'fcfs':
        return FCFSPolicy()
    if config.scheduler == 'rr':
        return RoundRobinPolicy(config.quantum)
    return PriorityPolicy(config.aging_interval if config.scheduler == 'aging' else None)
