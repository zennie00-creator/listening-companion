"""Provider observations shared by Apple, MusicBrainz, dated references and Roon Browse.

Empty fields mean the provider did not supply the value. A Browse display match is
weaker than a release identity, so it can never carry a recording, work or session."""
import re
from dataclasses import dataclass, asdict
from itertools import zip_longest
from .identity import normalize, performer_key, performer_parts, soloists

_LINK = re.compile(r'\[\[[^|\[\]]*\|([^\[\]]*)\]\]')  # Roon Browse prints [[id|Name]]
EVIDENCE = ('display', 'release', 'track', 'reference')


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
    # 'session' ids (Roon item_key) expire with the Browse session and identify nothing.
    id_scope: str = 'catalogue'
    track_credits: str = ''
    work: str = ''
    session: str = ''
    session_basis: str = ''
    catalogue_numbers: tuple = ()
    # When a dated reference was reviewed. observed_at stays empty for references.
    checked_at: str = ''
    playback: str = 'unverified'
    # Catalogue release year of the track. It can hint at another session, never prove one.
    track_release_year: str = ''

    def __post_init__(self):
        if self.evidence not in EVIDENCE:
            raise ValueError('Unknown evidence level: ' + str(self.evidence))
        if self.evidence == 'display' and (self.recording_id or self.work or self.session):
            raise ValueError('Display text cannot identify a work, recording or session')
        if self.session and not self.session_basis:
            raise ValueError('A recording session needs a stated basis')
        if self.evidence == 'reference' and self.observed_at:
            raise ValueError('A dated reference was not observed in this request')

    @classmethod
    def catalogue(cls, album, observed_at=''):
        reference = album.get('referenceOnly') or album.get('catalogueOrigin') == 'reference'
        verified = album.get('matchedTrack') and album.get('trackNamesTitle', True)
        return cls(album.get('provider', ''), album['id'], album['title'], album['artists'],
                   album.get('matchedTrack') or '', album.get('recordingId') or '',
                   album.get('releaseDate') or '', album.get('country') or '', album.get('url') or '',
                   '' if reference else observed_at,
                   'reference' if reference else 'track' if verified else 'release',
                   track_credits=album.get('matchedArtists') or '',
                   work=album.get('verifiedWork') or album.get('referenceWork') or '',
                   session=album.get('recordedYear') or '', session_basis=album.get('recordedBasis') or '',
                   catalogue_numbers=tuple(album.get('catalogueNumbers') or ()),
                   checked_at=album.get('catalogueCheckedAt') or '',
                   track_release_year=album.get('trackReleaseYear') or '')

    @classmethod
    def browse_album(cls, item, observed_at):
        title, credits = (_LINK.sub(r'\1', item.get(field) or '') for field in ('title', 'subtitle'))
        return cls('Roon Browse', item.get('item_key') or '', title, credits, observed_at=observed_at, id_scope='session')

    def fields(self):
        return asdict(self)


def display_key(row):
    """Displayed title and credits. Credit order and separators differ by provider."""
    return normalize(row.title), performer_key(row.credits)


def _fewer_names(first, second):
    """One credit lists only names from the other, including a person. A shared
    orchestra alone is not enough."""
    a, b = performer_parts(first.credits), performer_parts(second.credits)
    return bool(a and b) and (a <= b or b <= a) and bool(soloists(first.credits) & soloists(second.credits))


def local_group(cards, observations):
    """Roon finds for their own section. They never enter the verified cards.

    observations maps each query to its album rows. Queries take turns, so the first
    one cannot fill the top of the list. Albums already on a card are left out, and
    only displayed text is returned."""
    shown = [Candidate.catalogue(card) for card in cards]
    group, seen = [], set()
    observations = observations or {}
    turns = zip_longest(*([(query, row) for row in rows] for query, rows in observations.items()))
    for query, item in (pair for turn in turns for pair in turn if pair):
        key = display_key(item)
        if (item.evidence != 'display' or not all(key) or key in seen
                or any(key == display_key(card) or (key[0] == display_key(card)[0] and _fewer_names(card, item)) for card in shown)):
            continue
        seen.add(key)
        group.append(dict(title=item.title, credits=item.credits, provider=item.provider, query=query,
                          observed_at=item.observed_at, ownership='unverified', session='unverified'))
    return group


def compare_local(candidates, observations):
    """Keep external rank and identity. Attach a unique local display match only.

    roon_display_match needs the same title and all names. roon_partial_match is weaker:
    the same title, one side listing fewer names, and a single candidate each way.
    Neither identifies an edition, a recording session or ownership."""
    external, local = [display_key(c) for c in candidates], [display_key(c) for c in observations]
    similar = [[j for j, seen in enumerate(observations)
                if pair[0] and pair[0] == local[j][0] and _fewer_names(candidate, seen)]
               for candidate, pair in zip(candidates, external)]
    rows = []
    for candidate, pair, near in zip(candidates, external, similar):
        match = all(pair) and external.count(pair) == 1 and local.count(pair) == 1
        partial = (not match and len(near) == 1 and local[near[0]] != pair
                   and sum(near[0] in other for other in similar) == 1)
        rows.append(dict(candidate.fields(), roon_display_match=bool(match), roon_partial_match=bool(partial)))
    return rows
