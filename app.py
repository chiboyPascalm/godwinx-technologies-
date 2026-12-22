from __future__ import annotations

import hashlib
import logging
import smtplib
import hmac
import os
import re
import secrets
import sqlite3
from email.message import EmailMessage
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from flask import Flask, flash, g, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)
load_dotenv(BASE_DIR / '.env')


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder='assets', static_url_path='/assets')
    app.config.update(
        SECRET_KEY=os.environ.get('SECRET_KEY'),
        ADMIN_PASSWORD_HASH=os.environ.get('ADMIN_PASSWORD_HASH'),
        SMTP_HOST=os.environ.get('SMTP_HOST', 'smtp.gmail.com'),
        SMTP_PORT=int(os.environ.get('SMTP_PORT', '465')),
        SMTP_USERNAME=os.environ.get('SMTP_USERNAME', ''),
        SMTP_PASSWORD=os.environ.get('SMTP_PASSWORD', ''),
        SMTP_TO=os.environ.get('SMTP_TO', 'godwinxtechnologies@gmail.com'),
        SMTP_USE_SSL=os.environ.get('SMTP_USE_SSL', '1') == '1',
        DATABASE_PATH=os.environ.get('DATABASE_PATH', str(BASE_DIR / 'instance' / 'godwinx_messages.sqlite3')),
        MAX_CONTENT_LENGTH=24 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE', '0') == '1',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get('SECRET_KEY'):
        raise RuntimeError('Missing SECRET_KEY. Run python setup_admin.py before starting the server.')

    database_path = Path(app.config['DATABASE_PATH'])
    database_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect_db() -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize_database() -> None:
        with connect_db() as connection:
            connection.executescript(
                '''
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'unread'
                        CHECK (status IN ('unread', 'read', 'archived')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_status_created
                    ON messages(status, created_at DESC);
                CREATE TABLE IF NOT EXISTS rate_limits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bucket TEXT NOT NULL,
                    key_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_rate_limits_lookup
                    ON rate_limits(bucket, key_hash, created_at);
                '''
            )

    initialize_database()

    def send_new_message_notification(name: str, sender_email: str, subject: str, message: str, received_at: str) -> bool:
        username = str(app.config.get('SMTP_USERNAME') or '').strip()
        password = str(app.config.get('SMTP_PASSWORD') or '').strip()
        recipient = str(app.config.get('SMTP_TO') or 'godwinxtechnologies@gmail.com').strip()
        if not username or not password:
            logger.warning('New visitor message saved, but email notifications are not configured.')
            return False

        notification = EmailMessage()
        notification['From'] = username
        notification['To'] = recipient
        notification['Subject'] = 'New website enquiry - GODWINX Technologies'
        notification['Reply-To'] = sender_email
        notification.set_content(
            'A new visitor message has been received by GODWINX Technologies.\\n\\n'
            f'From: {name}\\n'
            f'Visitor email: {sender_email}\\n'
            f'Subject: {subject}\\n'
            f'Received (UTC): {received_at}\\n\\n'
            'Message:\\n'
            f'{message}\\n\\n'
            'Open the private owner inbox at /admin to manage this enquiry.'
        )
        try:
            host = str(app.config['SMTP_HOST'])
            port = int(app.config['SMTP_PORT'])
            timeout = 15
            if app.config.get('SMTP_USE_SSL', True):
                with smtplib.SMTP_SSL(host, port, timeout=timeout) as server:
                    server.login(username, password)
                    server.send_message(notification)
            else:
                with smtplib.SMTP(host, port, timeout=timeout) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(username, password)
                    server.send_message(notification)
            return True
        except (OSError, smtplib.SMTPException, ValueError):
            logger.exception('Visitor message was saved, but email notification delivery failed.')
            return False

    def csrf_token() -> str:
        token = session.get('_csrf_token')
        if not token:
            token = secrets.token_urlsafe(32)
            session['_csrf_token'] = token
        return token

    def valid_csrf() -> bool:
        expected = session.get('_csrf_token', '')
        supplied = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token', '')
        return bool(expected and supplied and hmac.compare_digest(expected, supplied))

    def private_ip_key() -> str:
        address = request.remote_addr or 'unknown'
        secret = str(app.config['SECRET_KEY']).encode('utf-8')
        return hmac.new(secret, address.encode('utf-8'), hashlib.sha256).hexdigest()

    def rate_limited(bucket: str, limit: int, window_minutes: int, record: bool = True) -> bool:
        now = utc_now()
        cutoff = (now - timedelta(minutes=window_minutes)).isoformat()
        key_hash = private_ip_key()
        with connect_db() as connection:
            connection.execute('DELETE FROM rate_limits WHERE created_at < ?', ((now - timedelta(days=2)).isoformat(),))
            count = connection.execute(
                'SELECT COUNT(*) FROM rate_limits WHERE bucket = ? AND key_hash = ? AND created_at >= ?',
                (bucket, key_hash, cutoff),
            ).fetchone()[0]
            if count >= limit:
                return True
            if record:
                connection.execute(
                    'INSERT INTO rate_limits(bucket, key_hash, created_at) VALUES (?, ?, ?)',
                    (bucket, key_hash, now.isoformat()),
                )
        return False

    def owner_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get('owner_authenticated'):
                return redirect(url_for('admin_login', next=request.path))
            session.permanent = True
            session['last_seen'] = utc_now().timestamp()
            return view(*args, **kwargs)
        return wrapped

    @app.before_request
    def expire_owner_session():
        if session.get('owner_authenticated'):
            last_seen = session.get('last_seen', 0)
            if utc_now().timestamp() - float(last_seen) > 7200:
                session.clear()

    @app.after_request
    def security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if request.path.startswith('/admin') or request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/')
    def home():
        return send_from_directory(BASE_DIR, 'index.html')

    @app.get('/projects/<path:filename>')
    def project_page(filename: str):
        return send_from_directory(BASE_DIR / 'projects', filename)

    @app.get('/healthz')
    def health():
        return jsonify({'status': 'ok'})

    @app.get('/api/csrf')
    def get_csrf():
        return jsonify({'csrfToken': csrf_token()})

    @app.post('/api/contact')
    def submit_contact():
        if not valid_csrf():
            return jsonify({'error': 'Your secure form session expired. Refresh the page and try again.'}), 400

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'error': 'Please complete the form and try again.'}), 400
        if str(data.get('website', '')).strip():
            return jsonify({'ok': True}), 201

        name = str(data.get('name', '')).strip()
        email = str(data.get('email', '')).strip().lower()
        subject = str(data.get('subject', '')).strip()
        message = str(data.get('message', '')).strip()

        if not 2 <= len(name) <= 100:
            return jsonify({'error': 'Enter your name (2–100 characters).'}), 400
        if len(email) > 160 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
            return jsonify({'error': 'Enter a valid email address.'}), 400
        if not 2 <= len(subject) <= 150:
            return jsonify({'error': 'Enter a subject (2–150 characters).'}), 400
        if not 10 <= len(message) <= 5000:
            return jsonify({'error': 'Your message must be between 10 and 5,000 characters.'}), 400
        if rate_limited('contact', limit=5, window_minutes=60):
            return jsonify({'error': 'Too many messages from this connection. Please try again later.'}), 429

        now = utc_now().isoformat()
        with connect_db() as connection:
            connection.execute(
                'INSERT INTO messages(name, email, subject, message, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (name, email, subject, message, 'unread', now, now),
            )
        email_sent = send_new_message_notification(name, email, subject, message, now)
        return jsonify({
            'ok': True,
            'message': 'Message received.',
            'emailNotification': 'sent' if email_sent else 'pending_configuration_or_retry',
        }), 201

    @app.route('/admin/login', methods=['GET', 'POST'])
    def admin_login():
        if session.get('owner_authenticated'):
            return redirect(url_for('admin_inbox'))
        if request.method == 'POST':
            if not valid_csrf():
                return render_template('admin_login.html', csrf_token=csrf_token(), error='Your session expired. Refresh and try again.'), 400
            if rate_limited('login', limit=5, window_minutes=15, record=False):
                return render_template('admin_login.html', csrf_token=csrf_token(), error='Too many failed attempts. Wait 15 minutes before trying again.'), 429
            password = request.form.get('password', '')
            password_hash = app.config.get('ADMIN_PASSWORD_HASH')
            if password_hash and check_password_hash(password_hash, password):
                with connect_db() as connection:
                    connection.execute(
                        'DELETE FROM rate_limits WHERE bucket = ? AND key_hash = ?',
                        ('login', private_ip_key()),
                    )
                session.clear()
                session['owner_authenticated'] = True
                session['last_seen'] = utc_now().timestamp()
                session.permanent = True
                csrf_token()
                return redirect(url_for('admin_inbox'))
            rate_limited('login', limit=5, window_minutes=15, record=True)
            return render_template('admin_login.html', csrf_token=csrf_token(), error='The password was not accepted.'), 401
        return render_template('admin_login.html', csrf_token=csrf_token(), error=None)

    @app.get('/admin')
    @owner_required
    def admin_inbox():
        status = request.args.get('status', 'unread')
        if status not in {'unread', 'read', 'archived', 'all'}:
            status = 'unread'
        try:
            page = max(1, int(request.args.get('page', '1')))
        except ValueError:
            page = 1
        page_size = 30
        where = '' if status == 'all' else 'WHERE status = ?'
        parameters = () if status == 'all' else (status,)
        with connect_db() as connection:
            counts = {
                row['status']: row['total']
                for row in connection.execute('SELECT status, COUNT(*) AS total FROM messages GROUP BY status').fetchall()
            }
            total = connection.execute(
                f'SELECT COUNT(*) FROM messages {where}', parameters
            ).fetchone()[0]
            messages = connection.execute(
                f'SELECT id, name, email, subject, message, status, created_at FROM messages {where} ORDER BY created_at DESC LIMIT ? OFFSET ?',
                (*parameters, page_size, (page - 1) * page_size),
            ).fetchall()
        return render_template(
            'admin_inbox.html',
            messages=messages,
            status=status,
            page=page,
            page_count=max(1, (total + page_size - 1) // page_size),
            total=total,
            counts=counts,
            csrf_token=csrf_token(),
        )

    @app.post('/admin/messages/<int:message_id>/action')
    @owner_required
    def message_action(message_id: int):
        if not valid_csrf():
            flash('Your session expired. Refresh and try again.', 'error')
            return redirect(url_for('admin_inbox'))
        action = request.form.get('action', '')
        now = utc_now().isoformat()
        with connect_db() as connection:
            if action == 'delete':
                result = connection.execute('DELETE FROM messages WHERE id = ?', (message_id,))
            elif action in {'read', 'unread', 'archive'}:
                new_status = {'read': 'read', 'unread': 'unread', 'archive': 'archived'}[action]
                result = connection.execute(
                    'UPDATE messages SET status = ?, updated_at = ? WHERE id = ?',
                    (new_status, now, message_id),
                )
            else:
                flash('Unknown inbox action.', 'error')
                return redirect(url_for('admin_inbox'))
        flash('Message updated.' if result.rowcount else 'That message no longer exists.', 'success')
        return redirect(url_for('admin_inbox', status=request.form.get('return_status', 'unread')))

    @app.post('/admin/logout')
    @owner_required
    def admin_logout():
        if not valid_csrf():
            flash('Your session expired. Refresh and try again.', 'error')
            return redirect(url_for('admin_inbox'))
        session.clear()
        return redirect(url_for('admin_login'))

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify({'error': 'The submitted request is too large.'}), 413

    return app


app = None if os.environ.get('FLASK_SKIP_APP_INIT') == '1' else create_app()

if __name__ == '__main__':
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', '8000'))
    app.run(host=host, port=port, debug=False)
