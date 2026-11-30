"""Compare shield outputs on labelled source messages; defaults to a one-case preflight."""
import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.common import add_limits
from eval.shield_common import run_shield


def load_cases(data_dir):
    truth = json.loads((data_dir / 'ground_truth.json').read_text(encoding='utf-8'))['reports']
    with (data_dir / 'scam_reports.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    texts = {row['report_id']: row['raw_text'] for row in rows}
    if len(rows) != len(texts) or set(texts) != set(truth):
        raise ValueError('Source text IDs and ground-truth IDs must match exactly, without duplicate source IDs')
    return [{'case_id': key, 'text': texts[key], 'truth': value, 'source_kind': 'synthetic_generator'}
            for key, value in truth.items()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, nargs='?', default=Path('data/shield-evaluation.json'))
    add_limits(parser)
    args = parser.parse_args(argv)
    return asyncio.run(run_shield(args, load_cases(args.data_dir), input_scope='Synthetic generator reports; not real customer messages'))


if __name__ == '__main__':
    main()
