# GODWINX Technologies

The public company website and private owner message inbox for GODWINX Technologies.

## Run locally in Termux

The public pages are served by Flask so the contact form can save messages to a local SQLite database. The old `python -m http.server 8000` command serves files only and cannot run the inbox backend.

1. Stop the old static server with **Ctrl+C** in the Termux session where it is running.
2. In the project folder, install the dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

3. Create the private owner password. The password is typed without being displayed and is stored only as a hash in the local `.env` file:

   ```sh
   python setup_admin.py
   ```

4. Start the full website and backend:

   ```sh
   python app.py
   ```

5. Open the public website at [http://127.0.0.1:8000](http://127.0.0.1:8000) and the private owner inbox at [http://127.0.0.1:8000/admin](http://127.0.0.1:8000/admin).

To change the owner password later, run `python setup_admin.py --reset`. The setup tool backs up the old local `.env` before writing the new password hash.

## Inbox features

- Contact submissions are validated and saved in `instance/godwinx_messages.sqlite3`.
- The owner inbox is protected by a password hash, signed session cookie, CSRF checks and login throttling.
- Messages can be filtered as unread, read, archived or all; marked read/unread; archived; deleted; and opened to read in full.
- Visitor submissions have a honeypot field, size limits and per-connection rate limiting.
- Security headers are set on responses. Raw visitor IP addresses are not stored; rate-limit keys are HMAC-hashed.
- The owner password, Flask secret and message database are excluded from Git.

## Tests

Run the automated checks with:

```sh
python -m unittest discover -s tests -v
```

## Deployment notes

The Termux address `127.0.0.1` is private to the phone. Visitors on the internet cannot reach it. To receive public visitor messages, deploy this Flask app to a host that supports persistent storage, configure `SECRET_KEY` and `ADMIN_PASSWORD_HASH` as private environment variables, use HTTPS, set `COOKIE_SECURE=1`, and keep the SQLite database on persistent storage (or migrate it to a managed database). Do not commit `.env`, the SQLite database, or owner credentials.

For a production WSGI server, use `gunicorn app:app` after configuring the environment. Set the hosting platform's start command to `gunicorn --bind 0.0.0.0:$PORT app:app`.
