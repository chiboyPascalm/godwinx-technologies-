from __future__ import annotations

from getpass import getpass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / '.env'
OWNER_EMAIL = 'godwinxtechnologies@gmail.com'


def main() -> int:
    if not ENV_FILE.exists():
        print('No .env found. Run python setup_admin.py first.')
        return 1

    print('Configure Gmail notifications for new visitor messages.')
    print('Create a Google App Password in your Google Account security settings.')
    print('Do not enter your normal Gmail password.')
    app_password = getpass('Gmail App Password (input hidden): ').replace(' ', '')
    if len(app_password) != 16 or not app_password.isalnum():
        print('The Gmail App Password should contain 16 letters/numbers.')
        return 1

    values = {
        'SMTP_HOST': 'smtp.gmail.com',
        'SMTP_PORT': '465',
        'SMTP_USERNAME': OWNER_EMAIL,
        'SMTP_PASSWORD': app_password,
        'SMTP_TO': OWNER_EMAIL,
        'SMTP_USE_SSL': '1',
    }
    existing = ENV_FILE.read_text(encoding='utf-8').splitlines()
    updated = []
    seen = set()
    for line in existing:
        key = line.split('=', 1)[0].strip() if '=' in line else ''
        if key in values:
            if key not in seen:
                updated.append(f'{key}="{values[key]}"')
                seen.add(key)
        else:
            updated.append(line)
    for key, value in values.items():
        if key not in seen:
            updated.append(f'{key}="{value}"')
    ENV_FILE.write_text('\\n'.join(updated).rstrip() + '\\n', encoding='utf-8')
    try:
        ENV_FILE.chmod(0o600)
    except OSError:
        pass
    print(f'Email alerts are configured to go to {OWNER_EMAIL}.')
    print('Restart the Flask server to load the new settings.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
