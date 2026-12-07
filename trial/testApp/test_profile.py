import json
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from .models import LFGPost, SteamLink
from .steam_openid import OPENID_NS, STEAM_ID64_BASE, STEAM_OPENID_URL


ACCOUNT_ID = 123456789
STEAM_ID = STEAM_ID64_BASE + ACCOUNT_ID


def json_response(payload):
    return BytesIO(json.dumps(payload).encode('utf-8'))


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.player = get_user_model().objects.create_user(username='hero_player')
        cls.profile_url = reverse('player_profile', args=[cls.player.pk])

    def setUp(self):
        cache.clear()

    @patch('testApp.deadlock_api.urlopen')
    def test_profile_is_public_and_steam_controls_are_visible_to_owner_only(self, fetch):
        response = self.client.get(self.profile_url)
        self.assertContains(response, self.player.username)
        self.assertContains(response, 'hasn’t linked a Steam account yet')
        self.assertNotContains(response, 'Link Steam account')

        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse('home')), f'href="{self.profile_url}"')
        self.assertContains(self.client.get(self.profile_url), 'Link Steam account')
        fetch.assert_not_called()

    def test_lfg_byline_links_to_author_profile(self):
        post = LFGPost.objects.create(author=self.player, title='Looking for two', description='Queue at 8.')
        detail = self.client.get(reverse('lfg_detail', args=[post.pk]))
        self.assertContains(detail, f'<a href="{self.profile_url}">{self.player.username}</a>', html=True)

    @patch('testApp.deadlock_api.urlopen')
    def test_linked_profile_displays_totals_rank_and_three_most_played_heroes(self, fetch):
        SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        rank_image = 'https://api.deadlock-api.com/v1/assets/ranks/6/4/image?format=webp'
        hero_data = [
            {'account_id': ACCOUNT_ID, 'hero_id': hero_id, 'matches_played': games, 'wins': wins}
            for hero_id, games, wins in [(4, 5, 5), (2, 12, 3), (1, 20, 14), (3, 13, 8)]
        ]
        asset_data = [
            {
                'id': hero_id,
                'name': name,
                'images': {'icon_hero_card_webp': f'https://assets-bucket.deadlock-api.com/{hero_id}.webp'},
            }
            for hero_id, name in [(1, 'Infernus'), (2, 'Seven'), (3, 'Vindicta'), (4, 'Lady Geist')]
        ]
        responses = {
            '/v1/players/hero-stats': hero_data,
            f'/v1/players/{ACCOUNT_ID}/rank': {'badge': 64, 'rank': 6, 'subrank': 4},
            '/v1/assets/ranks': [{
                'tier': 6,
                'name': 'Ritualist',
                'images': {
                    'subrank4_webp': rank_image,
                    'large_webp': 'https://assets-bucket.deadlock-api.com/ritualist.webp',
                },
            }],
            '/v1/assets/heroes': asset_data,
        }

        def get_response(request, timeout):
            endpoint = urlsplit(request.full_url)
            self.assertEqual(endpoint.netloc, 'api.deadlock-api.com')
            if endpoint.path == '/v1/players/hero-stats':
                self.assertEqual(parse_qs(endpoint.query), {
                    'account_ids': [str(ACCOUNT_ID)], 'game_mode': ['normal'],
                    'match_mode': ['ranked,unranked'],
                })
            return json_response(responses[endpoint.path])

        fetch.side_effect = get_response
        response = self.client.get(self.profile_url)
        self.assertContains(response, 'Ritualist IV')
        self.assertContains(response, f'class="profile-rank-badge" src="{rank_image}"')
        self.assertContains(response, '<dd>50</dd>', html=True)
        self.assertContains(response, '<dd>60.0%</dd>', html=True)
        self.assertNotContains(response, 'Change Steam account')
        self.assertNotContains(response, str(STEAM_ID))
        stats = response.context['stats']
        self.assertEqual([hero.name for hero in stats.top_heroes], ['Infernus', 'Vindicta', 'Seven'])
        for hero_id in (1, 3, 2):
            self.assertContains(response, f'src="https://assets-bucket.deadlock-api.com/{hero_id}.webp"')
        self.assertNotContains(response, 'Lady Geist')

        self.client.get(self.profile_url)
        self.assertEqual(fetch.call_count, 4)

    @patch('testApp.deadlock_api.urlopen')
    def test_unranked_profile_with_no_matches_has_an_empty_state(self, fetch):
        SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        rank_image = 'https://assets-bucket.deadlock-api.com/obscurus.webp'
        fetch.side_effect = [
            json_response([]),
            json_response({'rank': 0, 'subrank': 0}),
            json_response([{'tier': 0, 'name': 'Obscurus', 'images': {'large_webp': rank_image}}]),
        ]

        response = self.client.get(self.profile_url)
        self.assertContains(response, 'Unranked')
        self.assertContains(response, f'class="profile-rank-badge" src="{rank_image}"')
        self.assertContains(response, '<dd>0</dd>', html=True)
        self.assertContains(response, 'has no recorded standard matches')
        self.assertNotContains(response, 'Most-played heroes')

    @patch('testApp.deadlock_api.urlopen')
    def test_rank_badge_falls_back_to_tier_image_when_division_image_is_missing(self, fetch):
        SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        rank_image = 'https://assets-bucket.deadlock-api.com/ritualist.webp'
        fetch.side_effect = [
            json_response([]),
            json_response({'rank': 6, 'subrank': 4}),
            json_response([{'tier': 6, 'name': 'Ritualist', 'images': {'large_webp': rank_image}}]),
        ]

        response = self.client.get(self.profile_url)
        self.assertContains(response, 'Ritualist IV')
        self.assertContains(response, f'class="profile-rank-badge" src="{rank_image}"')

    @patch('testApp.deadlock_api.urlopen')
    def test_missing_hero_stats_keeps_rank_and_does_not_report_zero_games(self, fetch):
        SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        fetch.side_effect = [
            URLError('unavailable'), json_response({'rank': 0, 'subrank': 0}), URLError('unavailable'),
        ]

        response = self.client.get(self.profile_url)
        self.assertContains(response, 'Unranked')
        self.assertContains(response, '<dd>Unavailable</dd>', count=2, html=True)
        self.assertNotContains(response, '<dd>0</dd>', html=True)
        self.assertNotContains(response, 'profile-rank-badge')

    @patch('testApp.deadlock_api.urlopen')
    def test_missing_rank_and_portrait_leave_match_totals_visible(self, fetch):
        SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        fetch.side_effect = [
            json_response([{'account_id': ACCOUNT_ID, 'hero_id': 1, 'matches_played': 2, 'wins': 0}]),
            URLError('unavailable'),
            json_response([{'id': 1, 'name': 'Infernus', 'images': {}}]),
        ]

        response = self.client.get(self.profile_url)
        self.assertContains(response, '<dd>0.0%</dd>', html=True)
        self.assertContains(response, '<dd class="profile-rank"><span>Unavailable</span></dd>', html=True)
        self.assertContains(response, 'Infernus')
        self.assertContains(response, 'Image unavailable')


class SteamLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.player = users.create_user(username='steam_player')
        cls.other_player = users.create_user(username='other_player')

    def setUp(self):
        cache.clear()
        self.start_url = reverse('start_steam_link')
        self.complete_url = reverse('complete_steam_link')
        self.profile_url = reverse('player_profile', args=[self.player.pk])

    def begin_link(self):
        response = self.client.post(self.start_url)
        self.assertEqual(response.status_code, 302)
        endpoint = urlsplit(response.url)
        self.assertEqual(f'{endpoint.scheme}://{endpoint.netloc}{endpoint.path}', STEAM_OPENID_URL)
        query = parse_qs(endpoint.query)
        self.assertEqual(query['openid.mode'], ['checkid_setup'])
        self.assertEqual(query['openid.realm'], ['http://testserver/'])
        return query['openid.return_to'][0]

    def callback_fields(self, return_to, steam_id=STEAM_ID, **overrides):
        claimed_id = f'https://steamcommunity.com/openid/id/{steam_id}'
        nonce = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') + 'assertion'
        fields = {
            'state': parse_qs(urlsplit(return_to).query)['state'][0],
            'openid.ns': OPENID_NS,
            'openid.mode': 'id_res',
            'openid.op_endpoint': STEAM_OPENID_URL,
            'openid.claimed_id': claimed_id,
            'openid.identity': claimed_id,
            'openid.return_to': return_to,
            'openid.response_nonce': nonce,
            'openid.signed': 'op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle',
            'openid.assoc_handle': 'steam-handle',
            'openid.sig': 'steam-signature',
        }
        fields.update(overrides)
        return fields

    def assert_link_message(self, response, message):
        self.assertRedirects(response, self.profile_url, fetch_redirect_response=False)
        self.assertIn(message, [str(value) for value in get_messages(response.wsgi_request)])

    def test_only_signed_in_users_can_start_and_finish_linking(self):
        self.assertRedirects(self.client.post(self.start_url), reverse('login') + '?next=' + self.start_url)
        self.assertRedirects(self.client.get(self.complete_url), reverse('login') + '?next=' + self.complete_url)
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(self.start_url).status_code, 405)

    def test_start_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.player)
        self.assertEqual(client.post(self.start_url).status_code, 403)
        profile = client.get(self.profile_url)
        self.assertContains(profile, 'name="csrfmiddlewaretoken"')
        token = client.cookies['csrftoken'].value
        self.assertEqual(client.post(self.start_url, {'csrfmiddlewaretoken': token}).status_code, 302)

    @patch('testApp.steam_openid.urlopen')
    def test_steam_verifies_identity_and_the_callback_is_used_once(self, verify):
        verify.return_value = BytesIO(f'ns:{OPENID_NS}\nis_valid:true\n'.encode())
        self.client.force_login(self.player)
        return_to = self.begin_link()
        fields = self.callback_fields(return_to)

        response = self.client.get(self.complete_url, fields)
        self.assert_link_message(response, 'Your Steam account is linked.')
        self.assertEqual(SteamLink.objects.get(user=self.player).steam_id, STEAM_ID)
        request = verify.call_args.args[0]
        self.assertEqual(request.full_url, STEAM_OPENID_URL)
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(parse_qs(request.data.decode()), {
            key: ['check_authentication' if key == 'openid.mode' else value]
            for key, value in fields.items() if key.startswith('openid.')
        })

        self.client.get(self.complete_url, fields)
        verify.assert_called_once()
        self.assertEqual(SteamLink.objects.count(), 1)

    @patch('testApp.steam_openid.urlopen')
    def test_callback_rejects_unbound_or_unsigned_assertions_before_network_request(self, verify):
        self.client.force_login(self.player)
        stale_nonce = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        for field, value in (
            ('state', 'wrong-state'),
            ('openid.return_to', 'https://other.example/callback'),
            ('openid.op_endpoint', 'https://other.example/openid'),
            ('openid.signed', 'claimed_id'),
            ('openid.response_nonce', stale_nonce),
        ):
            with self.subTest(field=field):
                return_to = self.begin_link()
                self.client.get(self.complete_url, self.callback_fields(return_to, **{field: value}))

        return_to = self.begin_link()
        self.client.get(self.complete_url, self.callback_fields(return_to), secure=True)
        verify.assert_not_called()
        self.assertFalse(SteamLink.objects.exists())

    @patch('testApp.steam_openid.urlopen')
    def test_steam_rejection_cannot_link_an_account(self, verify):
        verify.return_value = BytesIO(f'ns:{OPENID_NS}\nis_valid:false\n'.encode())
        self.client.force_login(self.player)
        response = self.client.get(self.complete_url, self.callback_fields(self.begin_link()))

        self.assert_link_message(response, 'Steam could not verify this sign-in. Try linking again.')
        self.assertFalse(SteamLink.objects.exists())

    @patch('testApp.steam_openid.urlopen')
    def test_verified_steam_id_cannot_be_taken_from_another_user(self, verify):
        SteamLink.objects.create(user=self.other_player, steam_id=STEAM_ID)
        verify.return_value = BytesIO(f'ns:{OPENID_NS}\nis_valid:true\n'.encode())
        self.client.force_login(self.player)
        response = self.client.get(self.complete_url, self.callback_fields(self.begin_link()))

        self.assert_link_message(response, 'This Steam account is already linked to another TheHideout account.')
        self.assertEqual(SteamLink.objects.get(steam_id=STEAM_ID).user, self.other_player)
        self.assertFalse(SteamLink.objects.filter(user=self.player).exists())

    @patch('testApp.steam_openid.urlopen')
    def test_owner_can_replace_a_link_with_a_new_verified_account(self, verify):
        link = SteamLink.objects.create(user=self.player, steam_id=STEAM_ID)
        verify.return_value = BytesIO(f'ns:{OPENID_NS}\nis_valid:true\n'.encode())
        self.client.force_login(self.player)
        fields = self.callback_fields(self.begin_link(), steam_id=STEAM_ID + 1)
        self.client.get(self.complete_url, fields)

        link.refresh_from_db()
        self.assertEqual(link.steam_id, STEAM_ID + 1)