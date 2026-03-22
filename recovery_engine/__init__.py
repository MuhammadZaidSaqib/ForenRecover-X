"""
Universal Data Recovery — recovery engine package.
File carving, virtual storage simulation, and signature database.
"""

from recovery_engine.carver import FileCarver, CarvedFile, RecoveryResult
from recovery_engine.signatures import FILE_SIGNATURES, get_signature_for_extension
from recovery_engine.simulator import SimulationConfig, VirtualStorageSimulator

__all__ = [
    "FileCarver",
    "CarvedFile",
    "RecoveryResult",
    "FILE_SIGNATURES",
    "get_signature_for_extension",
    "VirtualStorageSimulator",
    "SimulationConfig",
]
