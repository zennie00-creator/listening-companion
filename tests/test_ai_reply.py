"""Responses API replies that must not become a recommendation. No network."""
import json
import unittest
from unittest.mock import Mock, patch

import requests

from listening import music
from listening.links import MusicError

PLAN = dict(summary='', scope='discovery', searches=[dict(term='Kind of Blue', artist='Miles Davis', reason='', basisIds=[])])


def reply(value=PLAN, **fields):
    text = value if isinstance(value, str) else json.dumps(value)
    return dict(dict(status='completed', error=None, incomplete_details=None, model='gpt-6-luna',
                     output=[dict(type='reasoning', summary=[]),
                             dict(type='message', content=[dict(type='output_text', text=text)])]), **fields)


REFUSAL = [dict(type='message', content=[dict(type='refusal', refusal='no')])]
# Every entry carries a complete plan where the format allows it: valid text is not enough.
BAD = {
    'incomplete': [reply(status='incomplete', incomplete_details=dict(reason='max_output_tokens')),
                   reply('{"searches": [{"term": "Kind', status='incomplete', incomplete_details=dict(reason='max_output_tokens')),
                   reply(status='incomplete', output=[], incomplete_details=None)],
    'filtered': [reply(status='incomplete', incomplete_details=dict(reason='content_filter'))],
    'failed': [reply(status='failed', error=dict(code='server_error', message='x')), reply(status='cancelled'),
               reply(status='in_progress'), reply(error=dict(code='x'))],
    'refusal': [reply(output=REFUSAL)],
    'format': [reply('not json'), reply(''), reply([PLAN]), reply('null'), reply(output=[]), reply(output=None),
               reply(output=[dict(content=None), 'text']), [], None],
}


class ReplyTests(unittest.TestCase):
    def answer(self, payload, ok=True, status=200):
        response = Mock(ok=ok, status_code=status)
        response.json = Mock(return_value=payload)
        return patch('requests.post', return_value=response)

    def test_finished_reply_is_read_for_both_models(self):
        for model in ('gpt-4.1-mini', 'gpt-6-luna'):
            with self.answer(reply()), music.discovery_budget() as trace:
                self.assertEqual(PLAN['searches'], music.plan_searches('k', model, '재즈', '', [], [])['searches'])
            self.assertIn('gpt-6-luna', [e.get('model') for e in trace])

    def test_unusable_replies_are_errors_for_plans_and_photos(self):
        for kind, payloads in BAD.items():
            for payload in payloads:
                for call in (lambda: music.plan_searches('k', 'gpt-6-luna', '재즈', '', [], []),
                             lambda: music.photo_clues('k', 'gpt-4.1-mini', (b'x', 'image/jpeg'))):
                    with self.subTest(kind=kind, payload=payload), self.answer(payload), self.assertRaises(music.AIReplyError) as caught:
                        call()
                    self.assertEqual(kind, caught.exception.kind)
                    self.assertIn('다시 시도', str(caught.exception))

    def test_valid_json_of_the_wrong_shape_is_an_error(self):
        for value in ({}, {'searches': 'x'}, {'searches': [1, None, {'term': 'a'}]}, {'query': 5}, {'query': ''}):
            for call in (lambda: music.plan_searches('k', 'm', '재즈', '', [], []), lambda: music.photo_clues('k', 'm', (b'x', 'image/jpeg'))):
                with self.subTest(value=value), self.answer(reply(value)), self.assertRaises(MusicError):
                    call()

    def test_transport_failures_stay_errors(self):
        with self.answer({}, ok=False, status=503), self.assertRaisesRegex(MusicError, '503'):
            music.ai_json('k', 'm', '', {})
        with patch('requests.post', side_effect=requests.Timeout), self.assertRaises(MusicError):
            music.ai_json('k', 'm', '', {})


if __name__ == '__main__':
    unittest.main()
