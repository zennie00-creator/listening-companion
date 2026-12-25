"""Print an Apple Music developer token. Run on your own computer, never in the cloud app.

    pip install "PyJWT[crypto]"
    python -m scripts.apple_music_token ~/keys/AuthKey_XXXXXXXXXX.p8 --key-id XXXXXXXXXX --team-id YYYYYYYYYY

The private key stays in its file. Put only the printed token in Streamlit Secrets as
APPLE_MUSIC_DEVELOPER_TOKEN. It expires, so note the date printed to stderr."""
import argparse
import sys
import time
from pathlib import Path

MAX_DAYS = 182  # Apple allows at most 15,777,000 seconds.


def make_token(private_key, key_id, team_id, days=MAX_DAYS, issued=None):
    import jwt
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f'days must be between 1 and {MAX_DAYS}')
    issued = int(time.time()) if issued is None else issued
    claims = {'iss': team_id, 'iat': issued, 'exp': issued + days * 86400}
    return jwt.encode(claims, private_key, algorithm='ES256', headers={'kid': key_id})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('key_file', type=Path)
    parser.add_argument('--key-id', required=True)
    parser.add_argument('--team-id', required=True)
    parser.add_argument('--days', type=int, default=MAX_DAYS)
    args = parser.parse_args()
    print(make_token(args.key_file.expanduser().read_text(), args.key_id, args.team_id, args.days))
    print('Expires ' + time.strftime('%Y-%m-%d', time.localtime(time.time() + args.days * 86400)), file=sys.stderr)
