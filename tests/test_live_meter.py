import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    from scripts import qa_live_ai as live
except ModuleNotFoundError as error:
    if error.name != 'streamlit':
        raise
    live = None

BODY = dict(model='gpt-6-luna', input=[dict(role='user', content='x')], max_output_tokens=2600)


@unittest.skipIf(live is None, 'streamlit is not installed')
class MeterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'ledger.jsonl'

    def meter(self, limit=2, dollars=1, reply=None):
        meter = live.Meter(self.path, limit, dollars, 'none')
        meter.post = Mock(return_value=reply or Mock(ok=True, status_code=200))
        return meter

    def test_the_call_limit_survives_a_restart(self):
        self.meter()(live.ENDPOINT, json=BODY)
        self.meter()(live.ENDPOINT, json=BODY)
        third = self.meter()
        with self.assertRaises(live.CallLimit):
            third(live.ENDPOINT, json=BODY)
        third.post.assert_not_called()

    def test_no_call_is_sent_that_could_pass_the_cost_limit(self):
        meter = self.meter(dollars=.001)
        with self.assertRaises(live.CallLimit):
            meter(live.ENDPOINT, json=BODY)
        meter.post.assert_not_called()

    def test_reported_usage_replaces_the_ceiling(self):
        done = b'data: ' + json.dumps(dict(type='response.completed', response=dict(
            usage=dict(input_tokens=1000, output_tokens=1000)))).encode()
        reply = Mock(ok=True, status_code=200)
        reply.iter_lines = lambda: iter([done])
        meter = self.meter(reply=reply)
        response = meter(live.ENDPOINT, json=BODY)
        self.assertGreater(meter.spent(), .0006)
        self.assertEqual([done], list(response.iter_lines()))
        self.assertAlmostEqual(.0006, meter.spent())
        self.assertEqual({'effort': 'none'}, meter.post.call_args.kwargs['json']['reasoning'])
        self.assertNotIn('reasoning', BODY)

    def test_an_image_reply_is_metered(self):
        reply = Mock(ok=True, status_code=200)
        reply.json = lambda: dict(status='completed', usage=dict(input_tokens=2000, output_tokens=100))
        meter = self.meter(reply=reply)
        image = dict(type='input_image', image_url='data:image/jpeg;base64,' + 'A' * 5_000_000)
        response = meter(live.ENDPOINT, json=dict(BODY, input=[dict(role='user', content=[image])]))
        self.assertLess(meter.spent(), .002)
        response.json()
        self.assertAlmostEqual(.00025, meter.spent())


if __name__ == '__main__':
    unittest.main()
