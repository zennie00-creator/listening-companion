"""Provider observations. A Browse display match is weaker than a release identity."""
from dataclasses import dataclass, asdict
from .music import normalize


@dataclass(frozen=True)
class Candidate:
    provider: str
    provider_id: str
    title: str
    credits: str
    track: str = ''
    recording_id: str = ''
    release_date: str = ''
    country: str = ''
    url: str = ''
    observed_at: str = ''
    evidence: str = 'display'

    @classmethod
    def catalogue(cls, album, observed_at=''):
        return cls(album.get('provider', ''), album['id'], album['title'], album['artists'],
                   album.get('matchedTrack', ''), album.get('recordingId', ''),
                   album.get('releaseDate', ''), album.get('country', ''), album.get('url', ''),
                   observed_at, 'reference' if album.get('referenceOnly') or album.get('catalogueOrigin') == 'reference'
                   else 'track' if album.get('matchedTrack') else 'release')

    @classmethod
    def browse_album(cls, item, observed_at):
        return cls('Roon Browse', item.get('item_key', ''), item.get('title', ''),
                   item.get('subtitle', ''), observed_at=observed_at)

    def fields(self):
        return asdict(self)


def compare_local(candidates, observations):
    """Keep external rank and identity. Attach a unique local display match only."""
    def key(row):
        return normalize(row.title), normalize(row.credits)

    external = [key(c) for c in candidates]
    local = [key(c) for c in observations]
    rows = []
    for candidate, pair in zip(candidates, external):
        match = all(pair) and external.count(pair) == 1 and local.count(pair) == 1
        rows.append(dict(candidate.fields(), roon_display_match=bool(match)))
    return rows
