import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).parent
CARD = ('Mahler: Symphony No. 2', 'Gilbert Kaplan & Vienna Philharmonic')


class CreditGap(unittest.TestCase):
    def run_script(self, albums, card=CARD):
        with tempfile.TemporaryDirectory() as folder:
            cards, capture = Path(folder, 'd.jsonl'), Path(folder, 'p.jsonl')
            cards.write_text(json.dumps({'case': 'x', 'cards': [
                {'title': card[0], 'artists': card[1], 'catalogueOrigin': 'live'}]}), encoding='utf-8')
            capture.write_text('\n'.join(json.dumps(row) for row in [
                {'zone_id': 'z', 'state': 'stopped'},
                {'query': 'q', 'list': {'title': 'Albums'}, 'items': [
                    {'title': t, 'subtitle': s, 'hint': 'list', 'item_key': '9:9'} for t, s in albums]}]), encoding='utf-8')
            done = subprocess.run([sys.executable, str(HERE / 'credit_gap.py'), str(cards), str(capture), '--case', 'x=q'],
                                  capture_output=True, text=True, check=True)
        self.output = done.stdout
        return json.loads(done.stdout)

    def matched(self, subtitle):
        rules = self.run_script([(CARD[0], subtitle)])['cards_matched']
        return next((name for name, hit in rules.items() if hit['any']), None)

    def test_each_cause_is_told_apart(self):
        self.assertEqual(self.matched('Vienna Philharmonic, Gilbert Kaplan'), 'as_compared_now')
        self.assertEqual(self.matched('[[12|Gilbert Kaplan]] / [[34|Vienna Philharmonic]]'), 'link_markup_removed')
        self.assertEqual(self.matched('Gilbert Kaplan, Wiener Philharmoniker'), 'plus_name_spelling')
        self.assertEqual(self.matched('Gilbert Kaplan'), 'one_side_lists_fewer_names')
        self.assertEqual(self.matched('Gilbert Kaplan, London Symphony Orchestra'), 'same_person_only')
        self.assertIsNone(self.matched('Another Conductor, Vienna Philharmonic'))

    def test_different_recording_and_ambiguity_are_counted(self):
        out = self.run_script([(CARD[0], 'Another Conductor'), ('Other title', 'Gilbert Kaplan')])
        self.assertEqual((out['same_title_but_no_shared_person'], out['shared_person_under_any_title']), (1, 1))
        out = self.run_script([(CARD[0], 'Gilbert Kaplan'), (CARD[0], 'Gilbert Kaplan, Vienna Philharmonic')])
        self.assertEqual(out['cards_matched']['same_person_only'], {'any': 1, 'exactly_one': 0})

    def test_output_has_no_names_titles_or_identifiers(self):
        self.run_script([(CARD[0], '[[12|Gilbert Kaplan]]')])
        for private in ('Kaplan', 'Mahler', '9:9', 'Vienna'):
            self.assertNotIn(private, self.output)


if __name__ == '__main__':
    unittest.main()
