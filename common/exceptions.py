from django.http import JsonResponse
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class ApiError(APIException):
    """Error raised by our own code with a custom message, code and status."""

    def __init__(self, message, code, status_code=400):
        super().__init__(detail=message, code=code)
        self.status_code = status_code


def get_first_error(errors):
    """
    Validation errors can be nested, for example {"email": ["Invalid email."]}.
    Return only the first one as text, for example "email: Invalid email."
    """
    if isinstance(errors, dict):
        field = list(errors.keys())[0]
        message = get_first_error(errors[field])

        # non_field_errors is a DRF name which means nothing to the client
        if field == "non_field_errors":
            return message
        return f"{field}: {message}"

    if isinstance(errors, list):
        return get_first_error(errors[0])

    return str(errors)


def custom_exception_handler(exc, context):
    """Return every API error as {"detail": "...", "code": "..."}."""
    response = exception_handler(exc, context)

    # DRF does not know this error, let Django handle it as a 500
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        detail = get_first_error(response.data)
        code = "validation_error"
    else:
        detail = response.data["detail"]
        # JWT errors have a separate code, other errors keep it on the message
        code = response.data.get("code", detail.code)

    response.data = {"detail": detail, "code": code}
    return response


def not_found(request, exception):
    return JsonResponse({"detail": "Not found.", "code": "not_found"}, status=404)


def server_error(request):
    return JsonResponse(
        {"detail": "Something went wrong.", "code": "server_error"}, status=500
    )
