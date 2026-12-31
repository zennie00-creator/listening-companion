"""The free replay tool must notice the faults it exists for, and the paid sets must name real cases."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import qa_live_ai
import qa_replay


def shown(case, *cards, top='카탈로그에서 확인한 음반 1장입니다.', listen='', errors=()):
    rows = [dict(dict(id=str(i), title='', artists='', matchedTrack='', direction=None, listen=listen), **card) for i, card in enumerate(cards)]
    return qa_replay.judge(dict(case=case), dict(cards=rows, info=[top], errors=list(errors), comparison=None))


class QASetTests(unittest.TestCase):
    def test_every_named_case_exists(self):
        cases = qa_live_ai.load_cases(qa_live_ai.HERE).CASES
        for name in (*qa_live_ai.FINAL, *qa_live_ai.NEW, *qa_live_ai.SWITCH, *qa_live_ai.PLAN):
            self.assertIn(qa_live_ai.HISTORY.get(name, (name,))[0], cases)

    def test_the_replay_notices_known_faults(self):
        sibelius = dict(title='Sibelius: Symphony No. 5 in E-Flat Major, Op. 82', artists='Oslo Philharmonic')
        self.assertEqual([], shown('new-sibelius', sibelius, listen='〈Violin Concerto〉 도입부에서 귀에 들어오는 소리 하나를 골라 보세요.'))
        for case, card, extra in (('new-sibelius', dict(sibelius, title='Sibelius: Symphony No. 2, Op. 43'), {}),
                                  ('new-abbado', dict(title='Brahms: Symphony No. 4, Op. 98', artists='Carlos Kleiber'), {}),
                                  ('new-large', dict(title='Mahler: Symphony No. 6', artists='X'), {}),
                                  ('ambiguous-ai', sibelius, {}),
                                  ('new-sibelius', sibelius, dict(listen='1악장 도입부에서 트럼펫 소리를 찾아 들어보세요.')),
                                  ('new-sibelius', sibelius, dict(top='심벌 소리가 돋보이는 추천입니다.')),
                                  ('new-sibelius', sibelius, dict(errors=['x']))):
            self.assertEqual(1, len(shown(case, card, **extra)), (case, card, extra))
        self.assertEqual([], shown('new-sibelius', dict(sibelius, title='Another work', direction='unsure')))  # Set apart, so not counted.


if __name__ == '__main__':
    unittest.main()
