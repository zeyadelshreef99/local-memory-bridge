"""Credential shapes that must never reach the encrypted store or the search index in clear."""

import time
import unittest

from local_memory_bridge.imports import sanitize

SECRET = "synthetic-Value9"


class RedactionTests(unittest.TestCase):
    def assert_redacted(self, *texts):
        for text in texts:
            with self.subTest(text=text):
                cleaned, sensitive = sanitize(text)
                self.assertNotIn(SECRET, cleaned)
                self.assertTrue(sensitive)

    def test_prefixed_variable_names(self):
        self.assert_redacted(
            f"DB_PASSWORD={SECRET}",
            f"export OPENAI_API_KEY={SECRET}",
            f"AWS_SECRET_ACCESS_KEY={SECRET}",
            f"DJANGO_SECRET_KEY = '{SECRET}'",
            f"client_secret: {SECRET}",
            f"x-api-key: {SECRET}",
            f"GITHUB_TOKEN={SECRET}",
        )

    def test_camel_case_names(self):
        self.assert_redacted(f"dbPassword={SECRET}", f"clientSecret: {SECRET}", f"accessToken={SECRET}")

    def test_prefixed_json_keys_stay_valid_json(self):
        cleaned, sensitive = sanitize('{"DB_PASSWORD":"' + SECRET + '","port":5432}')
        self.assertEqual(cleaned, '{"DB_PASSWORD":"[REDACTED]","port":5432}')
        self.assertTrue(sensitive)

    def test_url_credentials_keep_the_rest_of_the_url(self):
        for text, expected in (
            (f"postgres://app:{SECRET}@db.local/main", "postgres://app:[REDACTED]@db.local/main"),
            (f"redis://:{SECRET}@cache:6379", "redis://:[REDACTED]@cache:6379"),
            (f"https://app:a@{SECRET}@host/x", "https://app:[REDACTED]@host/x"),
        ):
            with self.subTest(text=text):
                self.assertEqual(sanitize(text), (expected, True))

    def test_arabic_labels(self):
        self.assert_redacted(
            f"كلمة السر: {SECRET}",
            f"وكلمه المرور = {SECRET}",
            f"الباسورد: {SECRET}",
            f"الرقم السري: {SECRET}",
        )

    def test_ordinary_text_is_unchanged(self):
        for text in (
            "max_tokens: 4096",
            "monkey: banana, keyboard = qwerty",
            "http://localhost:8080/users/me@example.com",
            '["http://localhost:80","me@example.com"]',
            "We rotate the password every month.",
            "غيرنا كلمة السر امبارح",
        ):
            with self.subTest(text=text):
                self.assertEqual(sanitize(text), (text, False))

    def test_redaction_is_stable_when_repeated(self):
        for text in (f"DB_PASSWORD={SECRET}", f"postgres://app:{SECRET}@db/x", f"كلمة السر: {SECRET}"):
            once = sanitize(text)[0]
            with self.subTest(text=text):
                self.assertEqual(sanitize(once)[0], once)

    def test_long_adversarial_input_stays_fast(self):
        for text in ("a_" * 50000, "://a:" * 20000, "password" * 12500, "://" + "a" * 100000):
            start = time.perf_counter()
            sanitize(text)
            self.assertLess(time.perf_counter() - start, 2)


    def test_additional_key_formats(self):
        # Synthetic tokens built from pieces to avoid secret scanning
        slack = "xox" + "b-" + "A1b2" * 6
        stripe = "sk_live_" + "A1b2C3d4" * 4
        google = "AIza" + "SyA1B2C3D4E5F6G7H8I9J0K1L2M3N4"
        gitlab = "glpat-" + "A1b2C3d4E5f6G7h8" * 2
        npm = "npm_" + "A1b2C3d4E5f6G7h8I9j0" * 2
        self.assert_redacted(
            f"the key is {slack} ok",
            f"SERVICE_KEY={slack}",
            f"the key is {stripe} ok",
            f"STRIPE_KEY={stripe}",
            f"the key is {google} ok",
            f"GOOGLE_API_KEY={google}",
            f"the key is {gitlab} ok",
            f"GITLAB_TOKEN={gitlab}",
            f"the key is {npm} ok",
            f"NPM_TOKEN={npm}",
        )

    def test_prefix_mentions_unchanged(self):
        for text in (
            "Slack bot tokens start with xoxb-",
            "run npm_config_cache",
            "use sk_live_ for production",
            "AIza is the Google prefix",
            "GitLab tokens begin with glpat-",
        ):
            with self.subTest(text=text):
                self.assertEqual(sanitize(text), (text, False))

if __name__ == "__main__":
    unittest.main()
