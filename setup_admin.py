from __future__ import annotations

import secrets
import sys
from getpass import getpass
from pathlib import Path

from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / '.env'


def main() -> int:
    reset = '--reset' in sys.argv
    if ENV_FILE.exists() and not reset:
        print('.env already exists. Use python setup_admin.py --reset to replace the owner password.')
        return 1

    if reset and ENV_FILE.exists():
        backup = ENV_FILE.with_name('.env.backup')
        suffix = 1
        while backup.exists():
            backup = ENV_FILE.with_name(f'.env.backup.{suffix}')
            suffix += 1
        ENV_FILE.replace(backup)
        print(f'Previous configuration backed up to {backup.name}.')

    print('Create the private GODWINX Technologies owner inbox password.')
    print('Use at least 12 characters. The password will not be displayed.')
    password = getpass('New owner password: ')
    confirmation = getpass('Confirm owner password: ')
    if len(password) < 12:
        print('Password must be at least 12 characters.')
        return 1
    if password != confirmation:
        print('Passwords do not match.')
        return 1

    secret_key = secrets.token_urlsafe(48)
    password_hash = generate_password_hash(password)
    content = (
        f'SECRET_KEY="{secret_key}"\n'
        f'ADMIN_PASSWORD_HASH="{password_hash}"\n'
        'COOKIE_SECURE=0\n'
    )
    ENV_FILE.write_text(content, encoding='utf-8')
    try:
        ENV_FILE.chmod(0o600)
    except OSError:
        pass
    print('Owner credentials saved locally in .env (excluded from Git).')
    print('Start the site with: python app.py')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
