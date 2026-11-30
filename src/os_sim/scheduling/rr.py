from .fcfs import FCFSPolicy


class RoundRobinPolicy(FCFSPolicy):
    """Reutiliza a fila FIFO; o motor aplica o limite temporal da política."""
    name = "rr"

    def __init__(self, quantum: int) -> None:
        if type(quantum) is not int or quantum <= 0:
            raise ValueError("quantum must be a positive integer")
        super().__init__()
        self.quantum = quantum
