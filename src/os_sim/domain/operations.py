from dataclasses import dataclass
from enum import Enum


class OperationType(str, Enum):
    CPU = "CPU"
    MEM = "MEM"
    IO = "IO"
    FS = "FS"


@dataclass(frozen=True, slots=True)
class Operation:
    kind: OperationType
    duration: int = 0
    address: int = 0
    device: str = ""
    track: int = 0
    blocking: bool = True
    action: str = ""
    path: str = ""
    permissions: str = "rw"
    mode: str = "r"
    fd: str = ""
    data: str = ""
    size: int = 0
