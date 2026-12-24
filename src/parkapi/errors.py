from __future__ import annotations

from typing import Any


class ParkapiError(Exception):
    """Fehler mit eigenem Exit-Code und menschenlesbarem nächstem Schritt."""

    def __init__(
        self,
        message: str,
        *,
        next_step: str,
        code: str,
        exit_code: int,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if not next_step.startswith("Nächster Schritt:"):
            next_step = f"Nächster Schritt: {next_step}"
        self.next_step = next_step
        self.code = code
        self.exit_code = exit_code
        self.extra = extra or {}

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "next_step": self.next_step,
        }
        error.update(self.extra)
        return {"error": error}


class UsageError(ParkapiError):
    def __init__(self, message: str, *, next_step: str) -> None:
        super().__init__(
            message,
            next_step=next_step,
            code="usage",
            exit_code=2,
        )


class NotFoundError(ParkapiError):
    def __init__(self, message: str, *, next_step: str) -> None:
        super().__init__(
            message,
            next_step=next_step,
            code="nicht_gefunden",
            exit_code=1,
        )


class SourceError(ParkapiError):
    def __init__(self, message: str, *, next_step: str) -> None:
        super().__init__(
            message,
            next_step=next_step,
            code="quelle",
            exit_code=1,
        )


class AmbiguousError(ParkapiError):
    def __init__(
        self,
        message: str,
        *,
        candidates: list[dict[str, Any]],
        next_step: str,
    ) -> None:
        super().__init__(
            message,
            next_step=next_step,
            code="mehrdeutig",
            exit_code=2,
            extra={"kandidaten": candidates},
        )


class NetworkError(ParkapiError):
    def __init__(self, message: str, *, next_step: str) -> None:
        super().__init__(
            message,
            next_step=next_step,
            code="netzwerk",
            exit_code=3,
        )
