import os
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from werkzeug.security import generate_password_hash

os.environ['FLASK_SKIP_APP_INIT'] = '1'
from app import create_app


class GodwinXInboxTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp_dir.name) / 'test.sqlite3')
        self.app = create_app({
            'TESTING': True,
            'SECRET_KEY': 'test-secret-key',
            'ADMIN_PASSWORD_HASH': generate_password_hash('a-strong-test-password'),
            'DATABASE_PATH': self.database,
            'SESSION_COOKIE_SECURE': False,
            'SMTP_USERNAME': 'godwinxtechnologies@gmail.com',
            'SMTP_PASSWORD': 'test-app-password',
            'SMTP_TO': 'godwinxtechnologies@gmail.com',
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf_for_api(self):
        response = self.client.get('/api/csrf')
        self.assertEqual(response.status_code, 200)
        return response.get_json()['csrfToken']

    def sign_in_owner(self):
        response = self.client.get('/admin/login')
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(match)
        return self.client.post('/admin/login', data={
            'csrf_token': match.group(1),
            'password': 'a-strong-test-password',
        }, follow_redirects=True)

    def test_contact_message_is_saved_and_visible_only_after_owner_login(self):
        token = self.csrf_for_api()
        response = self.client.post('/api/contact', json={
            'name': 'Test Visitor',
            'email': 'visitor@example.com',
            'subject': 'Project enquiry',
            'message': 'I would like to discuss a project with your team.',
            'website': '',
        }, headers={'X-CSRF-Token': token})
        self.assertEqual(response.status_code, 201)

        anonymous = self.client.get('/admin')
        self.assertEqual(anonymous.status_code, 302)
        inbox = self.sign_in_owner()
        self.assertEqual(inbox.status_code, 200)
        self.assertIn(b'Project enquiry', inbox.data)
        self.assertIn(b'visitor@example.com', inbox.data)

    @patch('app.smtplib.SMTP_SSL')
    def test_new_contact_sends_email_notification(self, smtp_ssl):
        token = self.csrf_for_api()
        response = self.client.post('/api/contact', json={
            'name': 'Email Test',
            'email': 'visitor@example.com',
            'subject': 'Email notification test',
            'message': 'Please send an email alert for this enquiry.',
            'website': '',
        }, headers={'X-CSRF-Token': token})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()['emailNotification'], 'sent')
        smtp_ssl.assert_called_once_with('smtp.gmail.com', 465, timeout=15)
        smtp_ssl.return_value.__enter__.return_value.login.assert_called_once_with(
            'godwinxtechnologies@gmail.com', 'test-app-password'
        )
        smtp_ssl.return_value.__enter__.return_value.send_message.assert_called_once()

    def test_contact_form_rejects_missing_csrf(self):
        response = self.client.post('/api/contact', json={
            'name': 'Test Visitor',
            'email': 'visitor@example.com',
            'subject': 'Question',
            'message': 'A sufficiently long test message.',
        })
        self.assertEqual(response.status_code, 400)

    def test_owner_can_mark_message_read(self):
        token = self.csrf_for_api()
        self.client.post('/api/contact', json={
            'name': 'Test Visitor',
            'email': 'visitor@example.com',
            'subject': 'Read test',
            'message': 'Please mark this message as read.',
            'website': '',
        }, headers={'X-CSRF-Token': token})
        self.sign_in_owner()
        with sqlite3.connect(self.database) as connection:
            message_id = connection.execute('SELECT id FROM messages').fetchone()[0]
        csrf = self.client.get('/api/csrf').get_json()['csrfToken']
        response = self.client.post(f'/admin/messages/{message_id}/action', data={
            'csrf_token': csrf,
            'action': 'read',
            'return_status': 'read',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Read test', response.data)
        self.assertIn(b'Mark unread', response.data)


if __name__ == '__main__':
    unittest.main()
