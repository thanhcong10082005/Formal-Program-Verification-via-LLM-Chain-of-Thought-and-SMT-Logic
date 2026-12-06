"""Run the locked paired claim experiment and immediately write final metrics."""

import argparse
from pathlib import Path

from benchmark_claim250 import OUT, ROOT, exclusive_run
from run_claim250_methods import run
from score_claim250 import score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    args = parser.parse_args()
    with exclusive_run(args.out, "paired claim methods and final scoring"):
        run(args.out, args.api_key_file)
        score(args.out)


if __name__ == "__main__":
    main()
