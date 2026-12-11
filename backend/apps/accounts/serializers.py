from __future__ import annotations

from rest_framework import serializers

from apps.accounts.validators import (
    validate_ascii_email,
    validate_nickname,
    validate_password_strength,
)


class AsciiEmailField(serializers.EmailField):
    """EmailField that rejects non-ASCII local/domain characters before Django IDNA checks (L3)."""

    def to_internal_value(self, data: object) -> str:
        try:
            ascii_value = validate_ascii_email(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return str(super().to_internal_value(ascii_value))


def _drf_nickname(value: str) -> str:
    try:
        return validate_nickname(value)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from exc


def _drf_password(value: str) -> str:
    try:
        return validate_password_strength(value)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from exc


# --- Request serializers --------------------------------------------------------------------


class SignupRequestSerializer(serializers.Serializer):
    email = AsciiEmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        validators=[_drf_password],
    )
    nickname = serializers.CharField(trim_whitespace=False, validators=[_drf_nickname])


class LoginRequestSerializer(serializers.Serializer):
    email = AsciiEmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=1)


class EmailRequestSerializer(serializers.Serializer):
    email = AsciiEmailField(max_length=254)


class VerifyEmailRequestSerializer(serializers.Serializer):
    token = serializers.CharField(min_length=1, max_length=512)


class PasswordResetConfirmRequestSerializer(serializers.Serializer):
    token = serializers.CharField(min_length=1, max_length=512)
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        validators=[_drf_password],
    )


class GoogleExchangeRequestSerializer(serializers.Serializer):
    code = serializers.CharField(min_length=1, max_length=2048)
    state = serializers.CharField(min_length=1, max_length=256)


class GuestRequestSerializer(serializers.Serializer):
    nickname = serializers.CharField(trim_whitespace=False, validators=[_drf_nickname])


class UpdateMeRequestSerializer(serializers.Serializer):
    nickname = serializers.CharField(trim_whitespace=False, validators=[_drf_nickname])


class TestTokenRequestSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=1, max_value=1000)
    email_verified = serializers.BooleanField(default=False)
    ttl_minutes = serializers.IntegerField(min_value=1, max_value=180, default=60)


# --- Response serializers -------------------------------------------------------------------


class MeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField(allow_null=True)
    nickname = serializers.CharField()
    role = serializers.CharField()
    email_verified = serializers.BooleanField()
    auth_provider = serializers.ChoiceField(choices=["local", "google"])
    created_at = serializers.DateTimeField()


class AuthSessionSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    token_type = serializers.CharField()
    expires_in = serializers.IntegerField()
    user = MeSerializer()


class VerifyEmailResponseSerializer(serializers.Serializer):
    user = MeSerializer()


class AcceptedResponseSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()


class PasswordResetResponseSerializer(serializers.Serializer):
    reset = serializers.BooleanField()


class GoogleStartResponseSerializer(serializers.Serializer):
    authorize_url = serializers.URLField()


class GuestSessionSerializer(serializers.Serializer):
    guest_token = serializers.CharField()
    guest_id = serializers.UUIDField()
    nickname = serializers.CharField()
    expires_at = serializers.DateTimeField()


class TestTokenItemSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    access_token = serializers.CharField()


class TestTokenResponseSerializer(serializers.Serializer):
    expires_in = serializers.IntegerField()
    tokens = TestTokenItemSerializer(many=True)
