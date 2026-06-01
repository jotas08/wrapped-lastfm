from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from wrapped_lastfm.pipeline import build_all_medallions, build_medallion


if __name__ == "__main__":
    if len(sys.argv) > 1:
        outputs = build_medallion(Path(sys.argv[1]))
        for name, path in outputs.items():
            print(f"{name}: {path}")
    else:
        outputs_by_dataset = build_all_medallions()
        for dataset_id, outputs in outputs_by_dataset.items():
            print(f"\n{dataset_id}")
            for name, path in outputs.items():
                print(f"{name}: {path}")
