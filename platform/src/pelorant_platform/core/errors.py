"""Errors a caller may see. Messages never carry SQL, emails, titles or another tenant's facts."""


class AppError(Exception):
    status = 400
    code = "bad_request"
    message = "The request can't be processed. Check it and try again."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        self.message = message or type(self).message
        self.code = code or type(self).code
        super().__init__(self.code)


class NotFound(AppError):
    """One body for "doesn't exist" and "belongs to someone else". Never pass it a message."""

    status = 404
    code = "not_found"
    message = "Not found. Check the address, or ask an organisation admin for access."

    def __init__(self) -> None:
        super().__init__()


class Unauthorised(AppError):
    status = 401
    code = "unauthorised"
    message = "Sign in again to continue."


class Forbidden(AppError):
    status = 403
    code = "forbidden"
    message = "Your role doesn't allow this. Ask an organisation admin if you need it."


class Conflict(AppError):
    status = 409
    code = "conflict"
    message = "This conflicts with something that already exists. Change it and try again."


class Invalid(AppError):
    status = 422
    code = "invalid"
    message = "Some fields aren't valid. Correct them and try again."


class TooManyAttempts(AppError):
    status = 429
    code = "too_many_attempts"
    message = "Too many attempts. Wait a few minutes, then try again."

    def __init__(self, retry_after: int) -> None:
        super().__init__()
        self.retry_after = retry_after
