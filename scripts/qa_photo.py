"""Paid check of jacket reading with a hard limit. Run only after the owner approves the cost.

The folder holds public cover images and covers.json: [{"file", "title", "artist", "text"}].
`text` is false for a picture that shows no single album, where a confident answer is a guess.
The app's own size and format rules are applied first, as they are in the upload form.
"""
import argparse
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
code = next((sys.argv[i + 1] for i, value in enumerate(sys.argv[:-1]) if value == '--code'), str(HERE))
sys.path[:0] = [str(Path(code).resolve()), str(Path(__file__).resolve().parent)]
from listening import music  # noqa: E402
from listening.links import MusicError  # noqa: E402
from qa_live_ai import PRICES, Meter  # noqa: E402
from streamlit_app import photo_bytes  # noqa: E402

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model', choices=PRICES, required=True)
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--dollars', type=float, default=.05)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--code', help='checkout of the app to test')
    parser.add_argument('--approved', action='store_true', help='the owner approved this cost')
    args = parser.parse_args()
    if not args.approved:
        parser.error('This makes paid calls. Get the owner\'s approval first.')
    meter = Meter(args.ledger, args.limit, args.dollars)
    with patch('requests.post', meter):
        covers = json.loads((args.folder / 'covers.json').read_text())
        for attempt, cover in [(i + 1, cover) for i in range(args.repeat) for cover in covers]:
            before, clue, error = len(meter.rows), {}, None
            try:
                picture = photo_bytes(io.BytesIO((args.folder / cover['file']).read_bytes()))
                clue = music.photo_clues(os.environ.get('OPENAI_API_KEY') or 'placeholder', args.model,
                                         picture)
            except (MusicError, ValueError, OSError) as problem:
                error = str(problem)
            query = clue.get('query', '')
            print(json.dumps(dict(cover, model=args.model, attempt=attempt, **clue, error=error,
                                  title_read=music.contains_name(query, cover['title']),
                                  artist_read=music.contains_name(query, cover['artist']),
                                  calls=meter.rows[before:]), ensure_ascii=False), flush=True)
    print(json.dumps(dict(total_calls=len(meter.rows), dollars=round(meter.spent(), 5))), file=sys.stderr)
