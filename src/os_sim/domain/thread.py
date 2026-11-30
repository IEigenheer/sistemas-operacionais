from collections.abc import Iterable

from .operations import Operation, OperationType
from .state import THREAD_TRANSITIONS, InvalidStateTransition, State, validate_transition
from .tcb import TCB


class Thread:
    """Thread simulada, escalonável e sem vínculo com threads do Python."""

    def __init__(self, thread_id: str, process_id: str, cpu_bursts: Iterable[int | Operation]) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id must be a non-empty string")
        if not isinstance(process_id, str) or not process_id.strip():
            raise ValueError("process_id must be a non-empty string")
        operations = []
        for value in cpu_bursts:
            if isinstance(value, Operation):
                op = value
            elif type(value) is int:
                op = Operation(OperationType.CPU, duration=value)
            else:
                raise TypeError("CPU burst durations must be integers")
            if op.kind is OperationType.CPU and (type(op.duration) is not int or op.duration <= 0):
                raise ValueError("CPU burst durations must be positive integers")
            operations.append(op)
        if not any(op.kind is OperationType.CPU for op in operations):
            raise ValueError("a thread must have at least one CPU burst")
        self._tcb = TCB(thread_id=thread_id, process_id=process_id)
        self._operations = tuple(operations)
        self._remaining = self._operations[0].duration
        self.priority = 0

    @property
    def tcb(self) -> TCB:
        return self._tcb

    @property
    def thread_id(self) -> str:
        return self._tcb.thread_id

    @property
    def process_id(self) -> str:
        return self._tcb.process_id

    @property
    def state(self) -> State:
        return self._tcb.state

    @property
    def operations(self) -> tuple[Operation, ...]:
        return self._operations

    @property
    def cpu_bursts(self) -> tuple[int, ...]:
        return tuple(op.duration for op in self.operations if op.kind is OperationType.CPU)

    @property
    def remaining_bursts(self) -> tuple[int, ...]:
        return tuple(op.duration for op in self.operations[self.tcb.instruction_index:] if op.kind is OperationType.CPU)

    @property
    def current_operation(self) -> Operation | None:
        index = self.tcb.instruction_index
        return self.operations[index] if index < len(self.operations) else None

    def advance_operation(self) -> None:
        if self.current_operation is None:
            raise InvalidStateTransition("thread has no operation remaining")
        self.tcb.instruction_index += 1
        self._remaining = self.current_operation.duration if self.current_operation else 0

    def current_burst(self) -> int:
        if self.current_operation is None or self.current_operation.kind is not OperationType.CPU:
            raise InvalidStateTransition("thread has no current CPU burst")
        return self._remaining

    def consume_cpu(self, duration: int) -> None:
        if not 0 < duration <= self.current_burst():
            raise ValueError("invalid CPU interval")
        self._remaining -= duration
        self.tcb.program_counter += duration
        self.tcb.registers["cpu_ticks"] = self.tcb.program_counter

    def complete_current_burst(self) -> None:
        self.current_burst()
        self.advance_operation()

    def transition_to(self, state: State) -> None:
        if not isinstance(state, State):
            raise TypeError("state must be a State")
        validate_transition(self.state, state, THREAD_TRANSITIONS)
        self._tcb._set_state(state)
