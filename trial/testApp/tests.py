from unittest.mock import patch
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from .forms import LFGPostForm
from .models import LFGPost


User = get_user_model()
TEST_PASSWORD = 'Lantern-bridge!4729'


class HomeTests(SimpleTestCase):
    def test_home_is_public_and_links_to_accounts_and_lfg_board(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'testApp/home.html')
        self.assertContains(response, reverse('register'))
        self.assertContains(response, reverse('login'))
        self.assertContains(response, 'href="' + reverse('lfg_list')+ '"')

    def test_home_rejects_post(self):
        self.assertEqual(self.client.post(reverse('home')).status_code, 405)

    def test_stylesheet_is_discoverable(self):
        self.assertIsNotNone(finders.find('testApp/css/style.css'))


class RegistrationTests(TestCase):
    def register(self, **overrides):
        data = {
            'username': 'new_player',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
        }
        data.update(overrides)
        return self.client.post(reverse('register'), data)

    def test_registration_page_has_labeled_fields_and_csrf_token(self):
        response = self.client.get(reverse('register'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'testApp/register.html')
        self.assertContains(response, 'for="id_username"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_valid_registration_hashes_password_and_redirects_to_login(self):
        response = self.register()

        # Inspect the first login response before the one-time message is consumed.
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        user = User.objects.get(username='new_player')
        self.assertTrue(user.check_password(TEST_PASSWORD))
        self.assertNotEqual(user.password, TEST_PASSWORD)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertContains(self.client.get(reverse('login')), 'Your account is ready.')

    def test_duplicate_username_is_rejected(self):
        User.objects.create_user(username='new_player', password=TEST_PASSWORD)

        response = self.register()

        self.assertFormError(response.context['form'], 'username', 'A user with that username already exists.')
        self.assertEqual(User.objects.count(), 1)

    def test_password_mismatch_is_rejected(self):
        response = self.register(password2='Different-passphrase!72')

        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(User.objects.exists())

    def test_password_validators_reject_weak_passwords(self):
        for password in ['a9!', 'password', '739285016428', 'new_player']:
            with self.subTest(password=password):
                response = self.register(password1=password, password2=password)

                self.assertIn('password2', response.context['form'].errors)
                self.assertFalse(User.objects.exists())

    def test_empty_post_displays_required_errors(self):
        response = self.client.post(reverse('register'), {})

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context['form'], 'username', 'This field is required.')
        self.assertFormError(response.context['form'], 'password1', 'This field is required.')
        self.assertFormError(response.context['form'], 'password2', 'This field is required.')
        self.assertFalse(User.objects.exists())

    def test_invalid_username_is_rejected_and_escaped_in_html(self):
        response = self.register(username='<script>alert(1)</script>')

        self.assertIn('username', response.context['form'].errors)
        self.assertNotContains(response, '<script>')
        self.assertContains(response, '&lt;script&gt;')
        self.assertFalse(User.objects.exists())

    def test_authenticated_user_cannot_create_another_account(self):
        user = User.objects.create_user(username='existing_player', password=TEST_PASSWORD)
        self.client.force_login(user)

        self.assertRedirects(self.client.get(reverse('register')), reverse('home'))
        self.assertRedirects(self.register(), reverse('home'))
        self.assertEqual(User.objects.count(), 1)

    def test_registration_rejects_unsupported_methods(self):
        self.assertEqual(self.client.put(reverse('register')).status_code, 405)
        self.assertFalse(User.objects.exists())


class AuthenticationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='hideout_player', password=TEST_PASSWORD)

    def log_in(self, **overrides):
        data = {'username': self.user.username, 'password': TEST_PASSWORD}
        data.update(overrides)
        return self.client.post(reverse('login'), data)

    def test_login_page_renders(self):
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'testApp/login.html')

    def test_valid_login_creates_session_and_shows_member_navigation(self):
        response = self.log_in()

        self.assertRedirects(response, reverse('home'))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
        home = self.client.get(reverse('home'))
        self.assertContains(home, self.user.username)
        self.assertContains(home, 'Log out')
        self.assertNotContains(home, 'href="' + reverse('register') + '"')

    def test_invalid_credentials_display_error_without_session(self):
        response = self.log_in(password='incorrect-password')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertContains(response, 'Please enter a correct username and password.')
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])

        response = self.log_in()

        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_preserves_and_accepts_a_local_next_destination(self):
        destination = reverse('home') + '?from=login'
        response = self.client.get(reverse('login'), {'next': destination})
        self.assertContains(response, 'name="next" value="' + destination + '"')

        self.assertRedirects(self.log_in(next=destination), destination)

    def test_login_rejects_external_next_destinations(self):
        for destination in ['https://example.com/', '//example.com/']:
            with self.subTest(destination=destination):
                self.client.logout()
                self.assertRedirects(self.log_in(next=destination), reverse('home'))

    def test_authenticated_user_is_redirected_away_from_login(self):
        self.client.force_login(self.user)

        self.assertRedirects(self.client.get(reverse('login')), reverse('home'))

    def test_post_logout_clears_session(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse('logout'))

        self.assertRedirects(response, reverse('home'))
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertContains(self.client.get(reverse('home')), 'Create account')

    def test_get_logout_is_rejected_without_ending_session(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertIn(SESSION_KEY, self.client.session)


class CsrfTests(TestCase):
    def test_account_endpoints_reject_posts_without_csrf_tokens(self):
        for route in ['register', 'login', 'logout']:
            with self.subTest(route=route):
                client = Client(enforce_csrf_checks=True)
                self.assertEqual(client.post(reverse(route)).status_code, 403)
        self.assertFalse(User.objects.exists())

    def test_register_login_logout_flow_with_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse('register'))
        response = client.post(reverse('register'), {
            'username': 'csrf_player',
            'password1': TEST_PASSWORD,
            'password2': TEST_PASSWORD,
            'csrfmiddlewaretoken': client.cookies['csrftoken'].value,
        })
        self.assertRedirects(response, reverse('login'))

        response = client.post(reverse('login'), {
            'username': 'csrf_player',
            'password': TEST_PASSWORD,
            'csrfmiddlewaretoken': client.cookies['csrftoken'].value,
        })
        self.assertRedirects(response, reverse('home'))
        self.assertIn(SESSION_KEY, client.session)

        # Logging in rotates the CSRF token; use the one from the member page.
        home = client.get(reverse('home'))
        self.assertContains(home, 'action="' + reverse('logout') + '"')
        self.assertEqual(client.post(reverse('logout')).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)
        response = client.post(reverse('logout'), {
            'csrfmiddlewaretoken': client.cookies['csrftoken'].value,
        })
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn(SESSION_KEY, client.session)

class LFGPostTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username='post+author', password=TEST_PASSWORD)
        cls.reader = User.objects.create_user(username='other_player')
        cls.post = LFGPost.objects.create(
            author=cls.author,
            title='Lets play standard',
            description='Trying to unlock new characters for competitive',
            rank='Mystic',
            region='NA',
            playstyle='Casual'
        )
    def test_guests_can_browse_newest_first_and_read_a_post(self):
        newer_post = LFGPost.objects.create(
            author=self.reader, title='One more for ranked', description='Queue at 8.',
        )

        board = self.client.get(reverse('lfg_list'))
        self.assertEqual(list(board.context['posts']), [newer_post, self.post])
        self.assertContains(board, reverse('lfg_detail', args=[self.post.pk]))
        self.assertContains(board, self.post.rank)

        detail = self.client.get(reverse('lfg_detail', args=[self.post.pk]))
        for text in (self.post.title, self.post.description, self.author.username,
                     self.post.rank, self.post.region, self.post.playstyle):
            self.assertContains(detail, text)
        self.assertNotContains(detail, reverse('lfg_edit', args=[self.post.pk]))
        self.assertNotContains(detail, reverse('lfg_delete', args=[self.post.pk]))

    def test_posts_render_as_plain_text(self):
        post = LFGPost.objects.create(
            author=self.author, title='<b>Join us</b>', description='<em>Tonight</em>',
        )

        for url in (reverse('lfg_list'), reverse('lfg_detail', args=[post.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, '&lt;b&gt;Join us&lt;/b&gt;')
                self.assertContains(response, '&lt;em&gt;Tonight&lt;/em&gt;')
                self.assertNotContains(response, '<em>Tonight</em>')

    def test_read_only_pages_reject_post_requests(self):
        for url in (reverse('lfg_list'), reverse('lfg_detail', args=[self.post.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url).status_code, 405)

    def test_guests_must_log_in_to_create_edit_or_delete(self):
        urls = [reverse('lfg_create')]
        urls.extend(reverse(route, args=[self.post.pk]) for route in ('lfg_edit', 'lfg_delete'))

        for url in urls:
            with self.subTest(url=url):
                login_url = reverse('login') + '?next=' + url
                self.assertRedirects(self.client.get(url), login_url)
                self.assertRedirects(self.client.post(url), login_url)

    def test_create_post_link_returns_guest_to_form_after_login(self):
        create_url = reverse('lfg_create')
        self.assertContains(self.client.get(reverse('lfg_list')), f'href="{create_url}"')

        login = self.client.get(create_url, follow=True)
        self.assertContains(login, f'name="next" value="{create_url}"')
        self.assertRedirects(self.client.post(reverse('login'), {
            'username': self.author.username,
            'password': TEST_PASSWORD,
            'next': create_url,
        }), create_url)

    def test_member_can_publish_with_optional_preferences_blank(self):
        self.client.force_login(self.author)
        create_url = reverse('lfg_create')
        self.assertTrue(self.client.get(create_url).context['form'].fields['discord_username'].required)
        response = self.client.post(create_url, {
            'title': '  Late-night squad  ',
            'description': 'Need two more players.',
            'discord_username': ' @Late.Night_21 ',
            'author': self.reader.pk,
        })

        self.assertEqual(response.status_code, 302, response.context and response.context['form'].errors)
        post = LFGPost.objects.get(title='Late-night squad')
        self.assertEqual(post.author, self.author)
        self.assertEqual(post.description, 'Need two more players.')
        self.assertEqual(post.discord_username, 'late.night_21')
        self.assertEqual((post.rank, post.region, post.playstyle), ('', '', ''))
        detail_url = reverse('lfg_detail', args=[post.pk])
        self.assertRedirects(response, detail_url)
        public_post = Client().get(detail_url)
        self.assertContains(public_post, '<dt>Discord</dt>', html=True)
        self.assertContains(public_post, '<dd>late.night_21</dd>', html=True)

    def test_create_form_rejects_blank_or_oversized_required_fields(self):
        self.client.force_login(self.author)
        for data in ({}, {'title': '   ', 'description': '\n'},
                     {'title': 'x' * 121, 'description': 'x' * 2001}):
            with self.subTest(data=data):
                response = self.client.post(reverse('lfg_create'), {'discord_username': 'player_one', **data})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(set(response.context['form'].errors), {'title', 'description'})
        self.assertEqual(LFGPost.objects.count(), 1)

    def test_create_post_requires_a_valid_discord_username(self):
        self.client.force_login(self.author)
        url = reverse('lfg_create')
        data = {'title': 'Looking for a duo', 'description': 'Queue tonight.'}
        response = self.client.post(url, data)
        self.assertFormError(response.context['form'], 'discord_username', 'This field is required.')

        for invalid_username in ('   ', '@', 'Player One', 'player..one', 'x' * 33):
            with self.subTest(username=invalid_username):
                response = self.client.post(url, {**data, 'discord_username': invalid_username})
                self.assertIn('discord_username', response.context['form'].errors)
        self.assertEqual(LFGPost.objects.count(), 1)

    def test_author_can_open_edit_form_and_save_changes(self):
        self.client.force_login(self.author)
        detail_url = reverse('lfg_detail', args=[self.post.pk])
        edit_url = reverse('lfg_edit', args=[self.post.pk])
        delete_url = reverse('lfg_delete', args=[self.post.pk])
        detail = self.client.get(detail_url)
        self.assertContains(detail, edit_url)
        self.assertContains(detail, delete_url)
        self.assertEqual(self.client.get(edit_url).context['form']['title'].value(), self.post.title)

        response = self.client.post(edit_url, {
            'title': 'Ranked duo',
            'description': 'Looking for a partner to climb the ladder.',
            'rank': 'Ritualist',
            'region': '',
            'playstyle': 'Competitive',
            'author': self.reader.pk,
        })

        self.assertRedirects(response, detail_url)
        post = LFGPost.objects.get(pk=self.post.pk)
        self.assertEqual(post.title, 'Ranked duo')
        self.assertEqual(post.description, 'Looking for a partner to climb the ladder.')
        self.assertEqual((post.rank, post.region, post.playstyle), ('Ritualist', '', 'Competitive'))
        self.assertEqual(post.author, self.author)
        self.assertEqual(post.created_at, self.post.created_at)
        self.assertIsNone(post.discord_username)

    def test_author_can_add_a_discord_username_to_an_older_post(self):
        self.client.force_login(self.author)
        edit_url = reverse('lfg_edit', args=[self.post.pk])
        data = {'title': self.post.title, 'description': self.post.description}

        response = self.client.post(edit_url, {**data, 'discord_username': '@post.author'})
        self.assertRedirects(response, reverse('lfg_detail', args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertEqual(self.post.discord_username, 'post.author')

        response = self.client.post(edit_url, data)
        self.assertFormError(response.context['form'], 'discord_username', 'This field is required.')
        self.post.refresh_from_db()
        self.assertEqual(self.post.discord_username, 'post.author')

    def test_invalid_edit_preserves_the_saved_post(self):
        self.client.force_login(self.author)
        response = self.client.post(reverse('lfg_edit', args=[self.post.pk]), {'title': 'New title'})

        self.assertFormError(response.context['form'], 'description', 'This field is required.')
        self.assertEqual(LFGPost.objects.get(pk=self.post.pk).title, self.post.title)

    def test_other_members_cannot_edit_or_delete_the_post(self):
        self.client.force_login(self.reader)
        detail = self.client.get(reverse('lfg_detail', args=[self.post.pk]))
        for route in ('lfg_edit', 'lfg_delete'):
            url = reverse(route, args=[self.post.pk])
            with self.subTest(route=route):
                self.assertNotContains(detail, url)
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url, {
                    'title': 'Another title', 'description': 'Another description',
                }).status_code, 404)
        self.assertEqual(LFGPost.objects.get(pk=self.post.pk).title, self.post.title)

    def test_author_can_confirm_deletion(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.author)
        url = reverse('lfg_delete', args=[self.post.pk])
        detail_url = reverse('lfg_detail', args=[self.post.pk])

        confirmation = client.get(url)
        self.assertContains(confirmation, 'Delete LFG post?')
        self.assertContains(confirmation, self.post.title)
        self.assertContains(confirmation, f'href="{detail_url}"')
        self.assertTrue(LFGPost.objects.filter(pk=self.post.pk).exists())

        token = client.cookies['csrftoken'].value
        self.assertRedirects(client.post(url, {'csrfmiddlewaretoken': token}), reverse('lfg_list'))
        self.assertEqual(client.get(detail_url).status_code, 404)
        self.assertEqual(client.post(url, {'csrfmiddlewaretoken': token}).status_code, 404)
        self.assertContains(client.get(reverse('lfg_list')), 'No posts yet.')

    def test_write_requests_require_csrf_tokens(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.author)
        urls = [reverse('lfg_create')]
        urls.extend(reverse(route, args=[self.post.pk]) for route in ('lfg_edit', 'lfg_delete'))

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(client.post(url).status_code, 403)
        self.assertEqual(LFGPost.objects.count(), 1)

    def test_edit_cannot_restore_a_post_deleted_during_validation(self):
        self.client.force_login(self.author)
        validate = LFGPostForm.is_valid

        def validate_then_delete(form):
            valid = validate(form)
            LFGPost.objects.filter(pk=self.post.pk).delete()
            return valid

        with patch.object(LFGPostForm, 'is_valid', validate_then_delete):
            response = self.client.post(reverse('lfg_edit', args=[self.post.pk]), {
                'title': 'Updated title', 'description': 'Updated description',
            })

        self.assertEqual(response.status_code, 404)
        self.assertFalse(LFGPost.objects.filter(pk=self.post.pk).exists())
