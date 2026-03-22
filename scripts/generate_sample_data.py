"""
Create a standalone sample binary blob under data/sample_test_data/
for quick carving demos without running the full simulator UI.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from recovery_engine.simulator import FsFlavor, SimulationConfig, VirtualStorageSimulator


def main() -> None:
    out = ROOT / "data" / "sample_test_data"
    out.mkdir(parents=True, exist_ok=True)
    cfg = SimulationConfig(root=out / "volume", flavor=FsFlavor.NTFS)
    sim = VirtualStorageSimulator(cfg)
    sim.create_volume(with_samples=True)
    img = sim.build_raw_image_from_workspace(out_path=out / "sample_image.bin")
    print("Wrote:", img)


if __name__ == "__main__":
    main()
