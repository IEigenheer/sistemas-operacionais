from dataclasses import dataclass, field

from .state import State
from os_sim.memory import PageTable


@dataclass(slots=True)
class PCB:
    process_id: str
    priority: int
    arrival_time: int
    created_at: int
    thread_ids: list[str] = field(default_factory=list)
    program_counter: int = 0
    registers: dict[str, int] = field(default_factory=dict)
    address_space: PageTable = field(default_factory=PageTable)
    open_files: dict[int, int] = field(default_factory=dict)
    next_fd: int = 3
    file_aliases: dict[str, int] = field(default_factory=dict)
    _state: State = field(default=State.NEW, init=False, repr=False)

    @property
    def state(self) -> State:
        return self._state

    def _set_state(self, state: State) -> None:
        self._state = state
