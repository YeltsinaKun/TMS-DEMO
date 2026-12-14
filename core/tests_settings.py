import importlib
import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

import config.settings as settings_module


class SecretKeySettingsTests(SimpleTestCase):
    def test_missing_secret_key_when_debug_off_raises_improperly_configured(self):
        env = {
            "DJANGO_SKIP_DOTENV": "1",
            "DJANGO_DEBUG": "0",
            "DJANGO_SECRET_KEY": "",
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ImproperlyConfigured):
                importlib.reload(settings_module)

        importlib.reload(settings_module)

    def test_valid_secret_key_when_debug_off_loads_normally(self):
        env = {
            "DJANGO_SKIP_DOTENV": "1",
            "DJANGO_DEBUG": "0",
            "DJANGO_SECRET_KEY": "test-non-empty-secret-key-for-deploy-check",
        }
        with patch.dict(os.environ, env, clear=False):
            reloaded = importlib.reload(settings_module)
            self.assertFalse(reloaded.DEBUG)
            self.assertEqual(reloaded.SECRET_KEY, "test-non-empty-secret-key-for-deploy-check")

        importlib.reload(settings_module)
