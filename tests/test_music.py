import json
import unittest
from unittest.mock import patch

from listening.music import plan_searches


class RecommendationRequestTests(unittest.TestCase):
    @patch('requests.post')
    def test_json_mode_instruction_is_in_messages_for_plain_music_query(self, post):
        direction = '모차르트 주피터 교향곡 중 오디오파일이 선호하는 음반'
        search = {'term': 'Mozart Jupiter', 'artist': 'Charles Mackerras',
                  'reason': '녹음 비교', 'basisIds': []}
        plan = {'summary': '주피터 교향곡', 'searches': [search]}
        post.return_value.json.return_value = {
            'output': [{'content': [{'type': 'output_text', 'text': json.dumps(plan)}]}]
        }

        self.assertEqual(plan_searches('test', 'gpt-4.1-mini', direction, '', [], []), plan)
        body = post.call_args.kwargs['json']
        self.assertEqual(body['text']['format']['type'], 'json_object')
        self.assertEqual([item['role'] for item in body['input']], ['developer', 'user'])
        self.assertIn('JSON', body['input'][0]['content'])
        user_text = body['input'][1]['content'][0]['text']
        self.assertEqual(json.loads(user_text)['direction'], direction)
