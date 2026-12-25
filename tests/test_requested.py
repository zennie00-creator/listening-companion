"""What the user's own words settle, before and after the model answers. No network."""
import unittest

from listening.requested import shares_disc, only_names_work, ambiguous_work, claims_session, named_work, recorded_span, recorded_year, requested_years, supported_reason, undated_lead, without_count, work_choices


class AmbiguousWorkTests(unittest.TestCase):
    def test_a_shared_number_is_asked_about(self):
        for text in ('라흐마니노프 2번 추천해줘.', '라흐마니노프의 제2번', '라흐마니노프 2번 듣고 싶어', 'Rachmaninoff No. 2',
                     '차이코프스키 1번', '브람스 1번 명반', '쇼스타코비치 1번', '모차르트 21번'):
            self.assertIn('어느 작품', ambiguous_work(text), text)

    def test_each_choice_is_the_request_with_that_work_written_in(self):
        name, choices = work_choices('밤에 라흐마니노프의 제2번을 듣고 싶어')
        self.assertEqual('라흐마니노프 2번', name)
        self.assertEqual({'피아노 협주곡 2번': '밤에 라흐마니노프 피아노 협주곡 2번을 듣고 싶어',
                          '교향곡 2번': '밤에 라흐마니노프 교향곡 2번을 듣고 싶어'}, choices)
        for text in ('베토벤 5번', 'Rachmaninoff No. 2', '바르톡 2번', '프란츠 리스트 1번'):
            for direction in work_choices(text)[1].values():
                self.assertIsNone(work_choices(direction), direction)

    def test_a_period_in_the_title_is_not_one_recording_year(self):
        album = dict(title='Beethoven: 9 Symphonies (Recordings from 1961-62)')
        self.assertEqual(((1961, 1962), ''), (recorded_span(album), recorded_year(album)))
        for title in ('Symphony No. 9 (Remastered recordings 1961-62)', 'Works 1961-1962', 'Recorded 1962', 'Recordings 1962-1955'):
            self.assertIsNone(recorded_span(dict(title=title)), title)

    def test_a_named_or_unique_work_is_not(self):
        for text in ('라흐마니노프 교향곡 2번', '라흐마니노프 피아노 협주곡 2번', 'Rachmaninoff Piano Concerto No. 2', 'Rachmaninoff Symphony No. 2',
                     '말러 2번', '브루크너 7번', '베토벤 9번', '모차르트 40번', '카라얀 베토벤 교향곡 9번'):
            self.assertEqual('', ambiguous_work(text), text)
        self.assertEqual('', ambiguous_work('라흐마니노프 2번', '피아노 협주곡'))

    def test_open_requests_are_never_asked_about(self):
        for text in ('오늘은 몰랐던 관현악 명반을 발견하고 싶어.', '뭘 들을지 모르겠어. 재즈로 골라줘.', '라흐마니노프 추천해줘',
                     '늦은 밤에 피아노 트리오를 듣고 싶어.', '라흐마니노프 2번 들었어요. 비슷한 음악 추천해줘', '브람스 2장 추천해줘',
                     '라흐마니노프 2곡 골라줘', '라흐마니노프 2번째로 좋아해요', '베토벤 3개 추천', '대편성 관현악 음반을 추천해줘.', ''):
            self.assertEqual('', ambiguous_work(text), text)


class SummaryTests(unittest.TestCase):
    def test_only_a_sentence_that_counts_albums_goes(self):
        self.assertEqual('', without_count('라흐마니노프 피아노 협주곡 2번의 추천 앨범 3가지입니다.'))
        self.assertEqual('편안한 재즈입니다.', without_count('재즈 앨범 네 장을 골랐어요. 편안한 재즈입니다.'))
        for text in ('교향곡 5번의 여러 연주를 비교합니다.', '2악장의 긴장을 들어 보세요.', '강한 편성의 음반입니다.', '세계적인 연주입니다.'):
            self.assertEqual(text, without_count(text))


class NamedWorkTests(unittest.TestCase):
    def test_the_answer_to_the_apps_own_question_settles_the_work(self):
        for text, work in (('라흐마니노프 피아노 협주곡 2번 추천해줘.', ('Rachmaninoff', 'Piano Concerto No. 2')),
                           ('라흐마니노프 교향곡 제2번', ('Rachmaninoff', 'Symphony No. 2')),
                           ('Rachmaninoff Piano Concerto No. 2', ('Rachmaninoff', 'Piano Concerto No. 2')),
                           ('모차르트 피아노협주곡 21번', ('Mozart', 'Piano Concerto No. 21'))):
            self.assertEqual(work, named_work(text), text)

    def test_other_requests_keep_the_models_question(self):
        for text in ('모차르트 교향곡 99번의 특정 녹음.', '라흐마니노프 2번', '라흐마니노프 교향곡', '라흐마니노프 교향곡 12번',
                     '라흐마니노프 교향곡 2번과 피아노 협주곡 2번', '뭘 들을지 모르겠어. 재즈로 골라줘.'):
            self.assertIsNone(named_work(text), text)


class RecordingYearTests(unittest.TestCase):
    def test_a_release_or_remaster_year_is_not_a_recording_year(self):
        for title in ('Beethoven: Symphony No. 9', 'Beethoven: Symphony No. 9 (1984 Remaster)', 'Symphony No. 9 (2007 Edition)', '1984'):
            self.assertEqual('', recorded_year(dict(title=title, releaseDate='1962')), title)
        self.assertEqual('1955', recorded_year(dict(title='Daphnis et Chloé (1955 Recording)')))

    def test_a_dated_explanation_needs_the_recording_year(self):
        release = dict(title='Beethoven: Symphony No. 9', releaseDate='1984')
        for reason in ('카라얀의 1984년 녹음입니다.', '1984년에 발매되었습니다.', '1970~80년대 후기 녹음입니다.', '70년대 녹음의 합창을 들어보세요.',
                       '초기 녹음과 비교해 보세요.'):
            self.assertEqual('', supported_reason(reason, release), reason)
        dated = dict(title='Daphnis et Chloé (1955 Recording)')
        self.assertEqual('1955년 녹음입니다.', supported_reason('1955년 녹음입니다.', dated))
        self.assertEqual('', supported_reason('1961년 녹음입니다.', dated))
        for reason in ('피날레의 합창을 들어보세요.', '', None):
            self.assertEqual(reason, supported_reason(reason, release))

    def test_a_request_that_names_only_the_work(self):
        for text in ('라흐마니노프 피아노 협주곡 2번', '라흐마니노프 2번 피아노 협주곡 추천해줘', '라흐마니노프의 피아노 협주곡 제2번 음반을 추천해 주세요.',
                     '베토벤 교향곡 5번 듣고 싶어요', 'Rachmaninoff Piano Concerto No. 2', '차이코프스키 바이올린 협주곡 1번'):
            self.assertEqual(bool(named_work(text)), only_names_work(text), text)
        self.assertTrue(only_names_work('라흐마니노프 피아노 협주곡 2번'))
        for text in ('리히터의 라흐마니노프 피아노 협주곡 2번', '라흐마니노프 피아노 협주곡 2번 1959년 녹음', '라흐마니노프 피아노 협주곡 2번 Zimerman',
                     '라흐마니노프 피아노 협주곡 2번과 3번', '느린 라흐마니노프 피아노 협주곡 2번', '라흐마니노프'):
            self.assertFalse(only_names_work(text), text)

    def test_other_music_on_the_disc_is_noticed_from_the_title(self):
        work = ('Rachmaninoff', 'Piano Concerto No. 2')
        for title in ('Rachmaninov: Piano Concerto No. 2 & Tchaikovsky: Piano Concerto No. 1', 'Rachmaninov: Piano Concertos Nos. 2 & 4',
                      'Rachmaninov: Piano Concertos No. 1-4', 'Rachmaninov: Piano Concerto No. 2 & Symphonic Dances'):
            self.assertTrue(shares_disc(title, work), title)
        for title in ('Rachmaninoff: Piano Concerto No. 2 In C Minor, Op. 18', 'Rachmaninov: Piano Concerto No. 2 (Live)'):
            self.assertFalse(shares_disc(title, work), title)

    def test_years_the_user_asks_for(self):
        self.assertEqual({'1962'}, requested_years('카라얀 1962년 베토벤 9번 녹음'))
        self.assertEqual({str(y) for y in range(1960, 1970)}, requested_years('카라얀의 1960년대 녹음'))
        for text in ('1962년 이후 녹음', '2020년 발매된 음반', '2020년에 발매된 말러 녹음', '카라얀 베토벤 9번', ''):
            self.assertEqual(set(), requested_years(text), text)

    def test_requests_about_sessions_are_recognised(self):
        for text in ('카라얀이 서로 다른 시기에 녹음한 베토벤 교향곡 9번', '원 녹음 시기를 알려주세요', '1962년 카라얀 녹음', '60년대 녹음'):
            self.assertTrue(claims_session(text), text)
        for text in ('늦은 밤에 피아노 트리오', '이 시기에 어울리는 음악', '녹음이 좋은 음반', '연주자 사이의 상호작용'):
            self.assertFalse(claims_session(text), text)

    def test_a_year_in_the_albums_own_title_is_not_a_claim(self):
        self.assertFalse(undated_lead(dict(term='1984', reason=''), '1984 (Remastered)'))
        self.assertTrue(undated_lead(dict(term='Symphony No. 9 1962', reason=''), 'Symphony No. 9'))


if __name__ == '__main__':
    unittest.main()
