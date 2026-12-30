from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from common.exceptions import ApiError

from .models import Profile
from .serializers import (
    LoginSerializer,
    ResendOTPSerializer,
    SignupSerializer,
    VerifyEmailSerializer,
)
from .utils import send_otp, verify_otp


class PublicAPIView(APIView):
    """Base view for endpoints which work without login."""

    # Without this an expired token in the header would block even the login call
    authentication_classes = []
    permission_classes = [AllowAny]


class SignupView(PublicAPIView):
    @extend_schema(
        request=SignupSerializer,
        responses={201: OpenApiResponse(description="User created and OTP sent")},
    )
    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            # If the email fails to send, the user is not created either
            with transaction.atomic():
                # Username is unique in the default User model but email is not.
                # Saving the email as username stops duplicate accounts.
                user = User.objects.create_user(
                    username=data["email"],
                    email=data["email"],
                    password=data["password"],
                )
                Profile.objects.create(user=user, role=data["role"])
                send_otp(user)
        except IntegrityError:
            raise ApiError(
                "An account with this email already exists.", "email_exists", 409
            )

        return Response(
            {
                "message": "Signup successful. Please check your email for the OTP.",
                "email": user.email,
                "role": data["role"],
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyEmailView(PublicAPIView):
    @extend_schema(
        request=VerifyEmailSerializer,
        responses={200: OpenApiResponse(description="Email verified")},
    )
    def post(self, request):
        serializer = VerifyEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # A verified user has no OTP, so that case gives the same error
        user = User.objects.filter(
            username=data["email"], email_otp__isnull=False
        ).first()
        if user is None:
            raise ApiError("Invalid email or OTP.", "invalid_otp")

        verify_otp(user, data["otp"])
        return Response({"message": "Email verified. You can log in now."})


class ResendOTPView(PublicAPIView):
    @extend_schema(
        request=ResendOTPSerializer,
        responses={200: OpenApiResponse(description="New OTP sent")},
    )
    def post(self, request):
        serializer = ResendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        user = User.objects.filter(username=email, profile__is_verified=False).first()
        if user is None:
            raise ApiError(
                "No unverified account found for this email.", "account_not_found", 404
            )

        # A new OTP resets the attempts, so it should not be possible to
        # ask for one again and again
        next_allowed = user.email_otp.sent_at + timedelta(
            seconds=settings.OTP_RESEND_WAIT_SECONDS
        )
        if timezone.now() < next_allowed:
            raise ApiError(
                "Please wait a minute before requesting a new OTP.",
                "otp_resend_too_soon",
                429,
            )

        send_otp(user)
        return Response({"message": "A new OTP has been sent."})


class LoginView(PublicAPIView):
    @extend_schema(
        request=LoginSerializer,
        responses={200: OpenApiResponse(description="Access and refresh tokens")},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # authenticate returns None if the email or password is wrong
        user = authenticate(username=data["email"], password=data["password"])
        if user is None:
            raise ApiError("Invalid email or password.", "invalid_credentials", 401)

        if not hasattr(user, "profile") or not user.profile.is_verified:
            raise ApiError(
                "Please verify your email before logging in.", "email_not_verified", 403
            )

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "role": user.profile.role,
            }
        )
