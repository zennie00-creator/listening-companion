"""Responses API replies that must not become a recommendation. No network."""
import json
import unittest
from unittest.mock import MagicMock, Mock, patch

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
        response = MagicMock(ok=ok, status_code=status)
        response.json = Mock(return_value=payload)
        kind = 'response.' + (payload['status'] if isinstance(payload, dict) and 'status' in payload else 'failed')
        response.iter_lines = lambda: iter([b'data: ' + json.dumps(dict(type=kind, response=payload)).encode()])
        response.__enter__.return_value = response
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

    def stream(self, *events):
        lines = [b'data: ' + json.dumps(event).encode() for event in events]
        response = MagicMock(ok=True, status_code=200)
        response.iter_lines = lambda: iter(lines)
        response.__enter__.return_value = response
        with music.discovery_budget() as trace, patch('requests.post', return_value=response) as post:
            try:
                return music.plan_searches('k', 'gpt-6-luna', '재즈', '', [], []), trace, post
            except music.AIReplyError as error:
                return error.kind, trace, post

    def test_streamed_plan_uses_the_same_checks(self):
        delta = dict(type='response.output_text.delta', delta=json.dumps(PLAN))
        plan, trace, post = self.stream(delta, dict(type='response.completed', response=reply()))
        self.assertEqual((PLAN['searches'], None), (plan['searches'], plan.get('partial')))
        self.assertIn('gpt-6-luna', [e.get('model') for e in trace])
        body = post.call_args.kwargs['json']
        self.assertEqual((2600, True, {'effort': 'none'}), (body['max_output_tokens'], body['stream'], body['reasoning']))

        cut = dict(type='response.incomplete', response=dict(status='incomplete', incomplete_details=dict(reason='max_output_tokens')))
        self.assertTrue(self.stream(delta, cut)[0]['partial'])  # Complete leads are kept and marked.
        filtered = dict(cut, response=dict(status='incomplete', incomplete_details=dict(reason='content_filter')))
        for kind, events in {
            'incomplete': [cut], 'filtered': [delta, filtered],
            'failed': [delta, dict(type='response.failed', response=dict(status='failed'))],
            'refusal': [delta, dict(type='response.refusal.delta', delta='no')],
            'format': [dict(type='response.output_text.delta', delta='[1]'), dict(type='response.completed')],
        }.items():
            with self.subTest(kind=kind):
                self.assertEqual(kind, self.stream(*events)[0])
        self.assertEqual('failed', self.stream(delta, dict(type='error', message='x'))[0])


if __name__ == '__main__':
    unittest.main()
