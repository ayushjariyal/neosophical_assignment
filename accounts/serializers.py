from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Profile


class LowercaseEmailField(serializers.EmailField):
    """Makes sure Test@mail.com and test@mail.com are the same account."""

    def to_internal_value(self, data):
        return super().to_internal_value(data).lower()


class SignupSerializer(serializers.Serializer):
    # The email is also saved as username, which allows only 150 characters
    email = LowercaseEmailField(max_length=150)
    # Spaces are kept because they can be part of a password
    password = serializers.CharField(
        write_only=True, max_length=128, trim_whitespace=False
    )
    role = serializers.CharField()

    def validate_role(self, value):
        # Accept both "Seeker" and "seeker"
        role = value.lower()
        if role not in [Profile.SEEKER, Profile.FACILITATOR]:
            raise serializers.ValidationError("Role must be seeker or facilitator.")
        return role

    def validate(self, data):
        # Run Django's password rules (length, common passwords, etc.)
        user = User(username=data["email"], email=data["email"])
        try:
            validate_password(data["password"], user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": error.messages})
        return data


class VerifyEmailSerializer(serializers.Serializer):
    email = LowercaseEmailField()
    otp = serializers.RegexField(
        r"^[0-9]{6}$", error_messages={"invalid": "OTP must be 6 digits."}
    )


class ResendOTPSerializer(serializers.Serializer):
    email = LowercaseEmailField()


class LoginSerializer(serializers.Serializer):
    email = LowercaseEmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
