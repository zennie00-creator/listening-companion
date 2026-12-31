"""Paid AI QA with a hard call limit. Run only after the owner approves the cost.

Every request to OpenAI is written to a ledger before it is sent, so the limit
also holds across restarts. No listening notes are sent. The key is never read
here: a placeholder is used, and the network proxy adds the saved credential.

--code runs another checkout of the app, such as a small PR, with these same cases.
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path
from unittest.mock import patch

import requests

HERE = Path(__file__).resolve().parents[1]


def load_cases(code):
    """This checkout's cases, driving the app in the folder `code`."""
    sys.path.insert(0, str(code))
    spec = importlib.util.spec_from_file_location('qa_cases', HERE / 'scripts' / 'qa_discovery.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = Path(code)
    return module


# Synthetic listening history. 'personal' and 'wide-orchestral' are the same request.
HISTORY = {'personal@large': ('personal', '대편성 총주·잔향·현악 선명도 선호', True),
           'personal@chamber': ('personal', '실내악적 규모·친밀하고 부드러운 음악 선호', True),
           'new-concerto@large': ('new-concerto', '두터운 현과 금관의 총주, 홀의 깊은 울림을 좋아함', True),
           'new-concerto@small': ('new-concerto', '작은 편성, 가볍고 투명한 소리와 또렷한 독주를 좋아함', True),
           'wide-orchestral@off': ('wide-orchestral', '대편성 총주·잔향·현악 선명도 선호', False)}
FINAL = ('rach-one', 'jupiter-sound', 'mahler', 'karajan-nine', 'wide-orchestral@off', 'wide-jazz', 'trio', 'sound',
         'personal@large', 'personal@chamber', 'ambiguous-ai', 'missing')
NEW = ('new-large', 'new-modern', 'new-hall', 'new-bass', 'new-trio-classical', 'new-trio-jazz', 'new-concerto@large',
       'new-concerto@small', 'new-la-mer', 'new-sibelius', 'new-abbado', 'new-gould')
SWITCH = ('switch-dvorak', 'switch-quartet', 'switch-kleiber', 'switch-bruch', 'new-large', 'final-bass-trio', 'new-concerto@large')
PLAN = ('wide-orchestral', 'wide-jazz', 'trio', 'sound', 'karajan-nine', 'missing')
PRICES = {'gpt-4.1-mini': (.40, 1.60), 'gpt-6-luna': (.10, .50)}  # USD per million tokens, 2026-12-25.
IMAGE_TOKENS = 10000  # Reported so far: 1319 to 2431.
ENDPOINT = 'https://api.openai.com/v1/responses'


class CallLimit(requests.RequestException):
    pass


class Meter:
    def __init__(self, path, limit, dollars, effort=None):
        self.path, self.limit, self.dollars, self.effort = Path(path), limit, dollars, effort
        self.rows = [json.loads(line) for line in self.path.read_text().splitlines()] if self.path.exists() else []
        self.post = requests.post

    def save(self):
        self.path.write_text(''.join(json.dumps(row) + '\n' for row in self.rows))

    def spent(self):
        return sum(row['cost'] for row in self.rows)

    def __call__(self, url, **kwargs):
        if url != ENDPOINT:
            raise CallLimit('Only the planned endpoint may be called')
        body = dict(kwargs['json'])
        price = PRICES[body['model']]
        # One token for each character is above the real count for this prompt.
        # An image is not counted by its encoded length; IMAGE_TOKENS is an estimate.
        text, images = re.subn(r'data:image/[^"]*', '', json.dumps(body['input'], ensure_ascii=False))
        ceiling = ((len(text) + images * IMAGE_TOKENS) * price[0]
                   + body['max_output_tokens'] * price[1]) / 1e6
        if len(self.rows) >= self.limit or self.spent() + ceiling > self.dollars:
            raise CallLimit('The approved limit is reached')
        if self.effort and body['model'].startswith('gpt-6'):
            body['reasoning'] = {'effort': self.effort}
        row = dict(model=body['model'], effort=self.effort if 'reasoning' in body else None, cost=ceiling, usage=None,
                   history_sent=any(text in json.dumps(body['input'], ensure_ascii=False) for _, text, _ in HISTORY.values()))
        self.rows.append(row)
        self.save()
        started = time.monotonic()
        response = self.post(url, **dict(kwargs, json=body))
        row['status'] = response.status_code
        if not response.ok:
            row['error'] = response.text[:300]
        self.save()
        lines, read = response.iter_lines, response.json

        def record(reply, end):
            usage = reply.get('usage') or {}
            # The plan itself, to judge the model apart from catalogue refusals.
            text = ''.join(part.get('text', '') for item in reply.get('output') or [] for part in item.get('content') or [])
            row.update(answered_by=reply.get('model'), reason=reply.get('incomplete_details'), text=text, usage=usage, end=end, seconds=round(time.monotonic() - started, 2))
            if usage:
                row['cost'] = (usage['input_tokens'] * price[0] + usage['output_tokens'] * price[1]) / 1e6
            self.save()

        def metered_json(*args, **options):
            reply = read(*args, **options)
            record(reply, reply.get('status'))
            return reply

        def metered(*args, **options):
            for line in lines(*args, **options):
                if line.startswith(b'data:') and re.search(rb'"type"\s*:\s*"response\.(completed|incomplete|failed)"', line):
                    done = json.loads(line[5:])
                    record(done.get('response', {}), done['type'])
                yield line
        response.iter_lines, response.json = metered, metered_json
        return response


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases', nargs='*', default=PLAN)
    parser.add_argument('--model', choices=PRICES, required=True)
    parser.add_argument('--effort', help='reasoning effort, for gpt-6 models only')
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--limit', type=int, default=24)
    parser.add_argument('--dollars', type=float, default=.15)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--code', type=Path, default=HERE, help='checkout of the app to test')
    parser.add_argument('--final', action='store_true', help='the twelve scenarios of the final check')
    parser.add_argument('--new', action='store_true', help='twelve requests that no earlier run used')
    parser.add_argument('--switch', action='store_true', help='seven requests for the change to gpt-6-luna')
    parser.add_argument('--pause', type=int, default=0, help='seconds between requests: Apple allows about 20 searches a minute')
    parser.add_argument('--approved', action='store_true', help='the owner approved this cost')
    args = parser.parse_args()
    if not args.approved:
        parser.error('This makes paid calls. Get the owner\'s approval first.')
    qa = load_cases(args.code.resolve())
    meter = Meter(args.ledger, args.limit, args.dollars, args.effort)
    with patch.dict(os.environ, {'OPENAI_API_KEY': os.environ.get('OPENAI_API_KEY') or 'placeholder', 'OPENAI_MODEL': args.model}), \
            patch('requests.post', meter):
        for attempt, name in [(i + 1, name) for i in range(args.repeat) for name in (FINAL if args.final else NEW if args.new else SWITCH if args.switch else args.cases)]:
            before = len(meter.rows)
            if before and args.pause:
                time.sleep(args.pause)
            if before >= args.limit:
                print(f'Call limit reached before {name}, attempt {attempt}: not run', file=sys.stderr)
                continue
            case, history, enabled = HISTORY.get(name, (name, None, False))
            result = dict(qa.run(case, True, history, enabled), case=name)
            print(json.dumps(dict(result, model=args.model, attempt=attempt, code=str(args.code), request=qa.CASES[case][0], calls=meter.rows[before:]),
                             ensure_ascii=False), flush=True)
    print(json.dumps(dict(total_calls=len(meter.rows), dollars=round(meter.spent(), 5))), file=sys.stderr)
