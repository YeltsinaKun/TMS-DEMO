import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BASE_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FLAGS = (
    "SESSION_COOKIE_SECURE",
    "CSRF_COOKIE_SECURE",
    "SECURE_SSL_REDIRECT",
)


def run_settings_import(debug, secret_key):
    env = os.environ.copy()
    for name in ("DJANGO_DEBUG", "DJANGO_SECRET_KEY", "DJANGO_ALLOWED_HOSTS"):
        env.pop(name, None)

    env["DJANGO_DEBUG"] = debug
    env["DJANGO_SKIP_DOTENV"] = "1"
    env["PYTHONPATH"] = str(BASE_DIR)
    if secret_key is not None:
        env["DJANGO_SECRET_KEY"] = secret_key

    code = (
        "import json; from config import settings; "
        "print(json.dumps({name: getattr(settings, name) for name in "
        "('DEBUG', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE', "
        "'SECURE_SSL_REDIRECT')}))"
    )
    # The fixed script and current interpreter are trusted; shell execution stays disabled.
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )


class SettingsSecurityTests(SimpleTestCase):
    def test_production_settings_require_a_non_empty_secret_key(self):
        for secret_key in (None, ""):
            with self.subTest(secret_key=secret_key):
                result = run_settings_import("0", secret_key)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ImproperlyConfigured", result.stderr)
                self.assertIn("DJANGO_SECRET_KEY", result.stderr)

    def test_production_settings_enable_secure_cookies_and_redirect(self):
        result = run_settings_import("0", "test-production-secret-key-with-many-characters")

        self.assertEqual(result.returncode, 0, result.stderr)
        flags = json.loads(result.stdout)
        self.assertFalse(flags["DEBUG"])
        for name in SETTINGS_FLAGS:
            with self.subTest(setting=name):
                self.assertTrue(flags[name])

    def test_debug_settings_leave_http_usable_for_local_development(self):
        result = run_settings_import("1", None)

        self.assertEqual(result.returncode, 0, result.stderr)
        flags = json.loads(result.stdout)
        self.assertTrue(flags["DEBUG"])
        for name in SETTINGS_FLAGS:
            with self.subTest(setting=name):
                self.assertFalse(flags[name])
