from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth import decode_supabase_access_token


class SupabaseTokenVerificationTests(TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://tracky-test.supabase.co",
            supabase_jwt_secret="test-legacy-secret-with-at-least-32-characters",
        )
        self.issuer = "https://tracky-test.supabase.co/auth/v1"
        self.claims = {
            "iss": self.issuer,
            "aud": "authenticated",
            "sub": "test-user",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }

    def test_verifies_legacy_hs256_access_token(self):
        token = jwt.encode(self.claims, self.settings.supabase_jwt_secret, algorithm="HS256")

        decoded = decode_supabase_access_token(token, self.settings)

        self.assertEqual(decoded["sub"], "test-user")

    def test_verifies_es256_token_with_supabase_jwks_key(self):
        private_key = ec.generate_private_key(ec.SECP256R1())
        token = jwt.encode(
            self.claims,
            private_key,
            algorithm="ES256",
            headers={"kid": "test-key"},
        )
        signing_key = SimpleNamespace(key=private_key.public_key())
        client = SimpleNamespace(get_signing_key_from_jwt=lambda _: signing_key)

        with patch("app.auth.jwks_client", return_value=client) as get_client:
            decoded = decode_supabase_access_token(token, self.settings)

        get_client.assert_called_once_with(self.issuer)
        self.assertEqual(decoded["sub"], "test-user")

    def test_rejects_unexpected_signing_algorithm(self):
        token = jwt.encode(
            self.claims,
            "test-secret-with-at-least-64-characters-for-the-sha512-test-key-x",
            algorithm="HS512",
        )

        with self.assertRaises(jwt.InvalidAlgorithmError):
            decode_supabase_access_token(token, self.settings)
