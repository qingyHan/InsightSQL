from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any


class TrainingDataSplitter:
    def split_jsonl(
        self,
        dataset_path: Path,
        *,
        output_dir: Path,
        train_ratio: float = 0.8,
        valid_ratio: float = 0.1,
        seed: int = 42,
    ) -> dict[str, Any]:
        rows = self._load_jsonl(dataset_path)
        rng = random.Random(seed)
        shuffled_rows = list(rows)
        rng.shuffle(shuffled_rows)

        total = len(shuffled_rows)
        train_count = int(total * train_ratio)
        valid_count = int(total * valid_ratio)
        if total >= 3:
            train_count = max(train_count, 1)
            valid_count = max(valid_count, 1)
        if train_count + valid_count > total:
            valid_count = max(0, total - train_count)
        test_count = max(0, total - train_count - valid_count)

        train_rows = shuffled_rows[:train_count]
        valid_rows = shuffled_rows[train_count : train_count + valid_count]
        test_rows = shuffled_rows[
            train_count + valid_count : train_count + valid_count + test_count
        ]

        output_dir.mkdir(parents=True, exist_ok=True)
        train_path = output_dir / "train.jsonl"
        valid_path = output_dir / "valid.jsonl"
        test_path = output_dir / "test.jsonl"
        train_path.write_text(self._to_jsonl(train_rows), encoding="utf-8")
        valid_path.write_text(self._to_jsonl(valid_rows), encoding="utf-8")
        test_path.write_text(self._to_jsonl(test_rows), encoding="utf-8")

        manifest = {
            "dataset_path": str(dataset_path),
            "output_dir": str(output_dir),
            "seed": seed,
            "ratios": {
                "train": train_ratio,
                "valid": valid_ratio,
                "test": round(1.0 - train_ratio - valid_ratio, 4),
            },
            "counts": {
                "total": total,
                "train": len(train_rows),
                "valid": len(valid_rows),
                "test": len(test_rows),
            },
            "files": {
                "train": str(train_path),
                "valid": str(valid_path),
                "test": str(test_path),
            },
        }
        (output_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _load_jsonl(self, dataset_path: Path) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for line in dataset_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if isinstance(payload, dict):
                rows.append(payload)
        return rows

    def _to_jsonl(self, rows: list[dict[str, Any]]) -> str:
        return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + (
            "\n" if rows else ""
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Split JSONL training data into train/valid/test subsets."
    )
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Path to JSONL dataset.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "splits" / "nl_ir"),
        help="Where to write split JSONL files.",
    )
    parser.add_argument("--train-ratio", type=float, default=0.8)
    parser.add_argument("--valid-ratio", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = TrainingDataSplitter().split_jsonl(
        Path(args.dataset),
        output_dir=Path(args.output_dir),
        train_ratio=args.train_ratio,
        valid_ratio=args.valid_ratio,
        seed=args.seed,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
