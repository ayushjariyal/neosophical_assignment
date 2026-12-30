import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import EmailOTP


EMAIL = "asha@example.com"
PASSWORD = "Mango-Tree-42"


# The default hasher is slow on purpose, a simple one keeps the tests fast
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AuthTests(APITestCase):
    def signup(self, **changes):
        data = {"email": EMAIL, "password": PASSWORD, "role": "seeker"}
        data.update(changes)
        return self.client.post("/auth/signup", data)

    def get_otp(self):
        """Read the OTP from the last email."""
        return re.search(r"\d{6}", mail.outbox[-1].body).group()

    def get_wrong_otp(self):
        if self.get_otp() == "111111":
            return "222222"
        return "111111"

    def verify(self, otp):
        return self.client.post("/auth/verify-email", {"email": EMAIL, "otp": otp})

    def login(self, password=PASSWORD):
        return self.client.post("/auth/login", {"email": EMAIL, "password": password})

    # Signup

    def test_signup_creates_unverified_user_and_sends_otp(self):
        response = self.signup()

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email=EMAIL)
        self.assertFalse(user.profile.is_verified)
        self.assertEqual(mail.outbox[0].to, [EMAIL])
        # The plain OTP must not be saved in the database
        self.assertNotEqual(user.email_otp.code_hash, self.get_otp())

    def test_signup_ignores_username(self):
        self.signup(username="hacker")
        self.assertFalse(User.objects.filter(username="hacker").exists())

    def test_signup_with_same_email_fails(self):
        self.signup()
        response = self.signup(email=EMAIL.upper())

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "email_exists")

    def test_signup_with_wrong_role_fails(self):
        response = self.signup(role="admin")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data,
            {
                "detail": "role: Role must be seeker or facilitator.",
                "code": "validation_error",
            },
        )

    def test_signup_with_weak_password_fails(self):
        response = self.signup(password="12345")
        self.assertEqual(response.status_code, 400)

    # Email verification

    def test_verify_email_allows_login(self):
        self.signup()
        self.assertEqual(self.login().data["code"], "email_not_verified")

        response = self.verify(self.get_otp())
        self.assertEqual(response.status_code, 200)

        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_otp_cannot_be_used_twice(self):
        self.signup()
        otp = self.get_otp()
        self.verify(otp)
        self.assertEqual(self.verify(otp).data["code"], "invalid_otp")

    def test_expired_otp_fails(self):
        self.signup()
        EmailOTP.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.verify(self.get_otp()).data["code"], "otp_expired")

    def test_otp_is_blocked_after_five_wrong_attempts(self):
        self.signup()
        for _ in range(5):
            response = self.verify(self.get_wrong_otp())
            self.assertEqual(response.data["code"], "invalid_otp")

        # Even the correct OTP must not work now
        response = self.verify(self.get_otp())
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.data["code"], "otp_attempts_exceeded")

    def test_resend_otp(self):
        self.signup()
        response = self.client.post("/auth/resend-otp", {"email": EMAIL})
        self.assertEqual(response.data["code"], "otp_resend_too_soon")

        # Pretend that the first OTP was sent two minutes ago
        EmailOTP.objects.update(sent_at=timezone.now() - timedelta(minutes=2))
        response = self.client.post("/auth/resend-otp", {"email": EMAIL})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.verify(self.get_otp()).status_code, 200)

    # Login and tokens

    def test_login_with_wrong_password_fails(self):
        self.signup()
        response = self.login(password="wrong")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "invalid_credentials")

    def test_old_refresh_token_stops_working(self):
        self.signup()
        self.verify(self.get_otp())
        old_refresh = self.login().data["refresh"]

        response = self.client.post("/auth/refresh", {"refresh": old_refresh})
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["refresh"], old_refresh)

        response = self.client.post("/auth/refresh", {"refresh": old_refresh})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "token_not_valid")
