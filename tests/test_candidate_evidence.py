import unittest
from listening.candidates import Candidate, compare_local
from listening.music import edition_keys, recorded_year


class EvidenceTests(unittest.TestCase):
    def test_same_request_only_gains_display_evidence(self):
        cards = [Candidate.catalogue(dict(id='itunes-us-1', title='Debut', artists='Trío', provider='Apple Music')),
                 Candidate.catalogue(dict(id='musicbrainz-id', title='Debut', artists='Other', provider='MusicBrainz'))]
        local = Candidate.browse_album(dict(item_key='session-key', title='Debut', subtitle='Trio'), 'now')
        off, on = compare_local(cards, []), compare_local(cards, [local])
        self.assertEqual([r['roon_display_match'] for r in off], [False, False])
        self.assertEqual([r['roon_display_match'] for r in on], [True, False])
        self.assertEqual([r['provider_id'] for r in on], [r['provider_id'] for r in off])
        self.assertFalse(any(r['roon_display_match'] for r in compare_local(cards, [local, local])))
        self.assertEqual(local.recording_id, '')

    def test_recorded_dates_not_remaster_dates_distinguish_sessions(self):
        base = dict(title='Symphony (Recorded 1962)', artists='Conductor and Orchestra',
                    matchedTrack='Symphony No. 9: Finale')
        remaster = dict(base, title=base['title']+' (2019 Remaster)')
        later = dict(base, title='Symphony (Recorded 1977)')
        self.assertTrue(edition_keys(base) & edition_keys(remaster))
        self.assertFalse(edition_keys(base) & edition_keys(later))
        self.assertFalse(recorded_year(dict(base, title='Symphony (2019 Remaster)')))

    def test_reference_slots_and_supplemental_budget(self):
        from unittest.mock import patch
        from listening.discovery import select_recordings
        from listening import music
        def lead(artist):
            return dict(term=artist, artist=artist, albumTitle=artist, basisIds=[], reason='')
        refs = [dict(lead(name), editorialReference={'id': name}) for name in ('Ref A', 'Ref B', 'Ref C')]
        live = dict(id='itunes-us-123', title='Live album', artists='Performer', provider='Apple Music')
        request = dict(direction='새로운 대편성 관현악', genre='클래식', goals=[], include_heard=True)
        for searches, expected in [(refs, 0), (refs + [lead('Performer')], 1)]:
            with music.discovery_budget() as trace, patch.object(music, 'remaining_discovery_time', return_value=10.5), \
                    patch.object(music, 'discover_album', return_value=[live]) as lookup:
                result = select_recordings(dict(scope='discovery', searches=searches), request,
                        [], [], {}, False, [], 0, [], '', '', lambda note: {})
            self.assertEqual(lookup.call_count, expected)
            self.assertEqual(sum(a.get('catalogueOrigin') == 'live' for a in result['albums']), expected)
            self.assertTrue(any(e['stage'] == 'supplemental plan skipped' for e in trace))
