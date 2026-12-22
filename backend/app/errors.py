"""Machine-readable error codes paired with human-readable messages."""
from __future__ import annotations

from typing import Any


class ErrorCode:
    # auth
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_ALREADY_REGISTERED = "EMAIL_ALREADY_REGISTERED"
    REGISTRATION_DISABLED = "REGISTRATION_DISABLED"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    TOKEN_INVALID = "TOKEN_INVALID"
    REFRESH_TOKEN_REVOKED = "REFRESH_TOKEN_REVOKED"
    ACCOUNT_DISABLED = "ACCOUNT_DISABLED"
    NOT_AUTHENTICATED = "NOT_AUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"

    # uploads
    UPLOAD_NOT_FOUND = "UPLOAD_NOT_FOUND"
    UPLOAD_ALREADY_COMPLETED = "UPLOAD_ALREADY_COMPLETED"
    UPLOAD_TOO_LARGE = "UPLOAD_TOO_LARGE"
    UPLOAD_INVALID_PART_NUMBER = "UPLOAD_INVALID_PART_NUMBER"
    UPLOAD_PART_TOO_LARGE = "UPLOAD_PART_TOO_LARGE"
    UPLOAD_PART_SIZE_MISMATCH = "UPLOAD_PART_SIZE_MISMATCH"
    UPLOAD_CHECKSUM_MISMATCH = "UPLOAD_CHECKSUM_MISMATCH"
    UPLOAD_PART_CHECKSUM_MISMATCH = "UPLOAD_PART_CHECKSUM_MISMATCH"
    UPLOAD_INCOMPLETE = "UPLOAD_INCOMPLETE"
    UPLOAD_FINAL_CHECKSUM_MISMATCH = "UPLOAD_FINAL_CHECKSUM_MISMATCH"
    UPLOAD_QUOTA_EXCEEDED = "UPLOAD_QUOTA_EXCEEDED"

    # jobs
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    JOB_NOT_COMPLETED = "JOB_NOT_COMPLETED"
    JOB_NOT_FAILED = "JOB_NOT_FAILED"
    JOB_ALREADY_RUNNING = "JOB_ALREADY_RUNNING"
    JOB_RUNTIME_EXCEEDED = "JOB_RUNTIME_EXCEEDED"
    JOB_CANCELLED = "JOB_CANCELLED"

    # processing
    INVALID_APK = "INVALID_APK"
    CORRUPTED_ZIP = "CORRUPTED_ZIP"
    ZIP_ESCAPE_ATTEMPT = "ZIP_ESCAPE_ATTEMPT"
    APK_TOO_LARGE = "APK_TOO_LARGE"
    INSUFFICIENT_STORAGE = "INSUFFICIENT_STORAGE"
    MANIFEST_MISSING = "MANIFEST_MISSING"
    MANIFEST_UNPARSEABLE = "MANIFEST_UNPARSEABLE"
    RESOURCES_UNPARSEABLE = "RESOURCES_UNPARSEABLE"
    DEX_UNPARSEABLE = "DEX_UNPARSEABLE"
    TOOL_MISSING = "TOOL_MISSING"
    DECOMPILER_FAILED = "DECOMPILER_FAILED"
    PACKAGING_FAILED = "PACKAGING_FAILED"
    WORKER_CRASH = "WORKER_CRASH"
    DATABASE_FAILURE = "DATABASE_FAILURE"
    DISK_FULL = "DISK_FULL"
    INTERNAL_ERROR = "INTERNAL_ERROR"


MESSAGES: dict[str, str] = {
    ErrorCode.INVALID_CREDENTIALS: "Email or password is incorrect.",
    ErrorCode.EMAIL_ALREADY_REGISTERED: "An account with that email already exists.",
    ErrorCode.REGISTRATION_DISABLED: "Self-registration is disabled on this server.",
    ErrorCode.TOKEN_EXPIRED: "The access token has expired.",
    ErrorCode.TOKEN_INVALID: "The access token is invalid.",
    ErrorCode.REFRESH_TOKEN_REVOKED: "The refresh token is no longer valid.",
    ErrorCode.ACCOUNT_DISABLED: "This account is disabled.",
    ErrorCode.NOT_AUTHENTICATED: "Authentication is required for this endpoint.",
    ErrorCode.FORBIDDEN: "You do not have access to this resource.",
    ErrorCode.UPLOAD_NOT_FOUND: "No upload exists with that identifier.",
    ErrorCode.UPLOAD_ALREADY_COMPLETED: "This upload has already been finalised.",
    ErrorCode.UPLOAD_TOO_LARGE: "The declared file size exceeds the configured upload limit.",
    ErrorCode.UPLOAD_INVALID_PART_NUMBER: "The part number is outside the range declared for this upload.",
    ErrorCode.UPLOAD_PART_TOO_LARGE: "The uploaded chunk exceeds the declared chunk size.",
    ErrorCode.UPLOAD_PART_SIZE_MISMATCH: "The uploaded chunk size does not match the expected size for that part.",
    ErrorCode.UPLOAD_CHECKSUM_MISMATCH: "Uploaded data does not match the expected SHA-256.",
    ErrorCode.UPLOAD_PART_CHECKSUM_MISMATCH: "Chunk data does not match the supplied chunk SHA-256.",
    ErrorCode.UPLOAD_INCOMPLETE: "Not every part of this upload has been received yet.",
    ErrorCode.UPLOAD_FINAL_CHECKSUM_MISMATCH: "The assembled file does not match the expected SHA-256.",
    ErrorCode.UPLOAD_QUOTA_EXCEEDED: "This upload would exceed the storage quota for the account.",
    ErrorCode.JOB_NOT_FOUND: "No job exists with that identifier.",
    ErrorCode.JOB_NOT_COMPLETED: "The job has not reached a terminal state.",
    ErrorCode.JOB_NOT_FAILED: "Only failed or cancelled jobs can be retried.",
    ErrorCode.JOB_ALREADY_RUNNING: "This job is already queued or running.",
    ErrorCode.JOB_RUNTIME_EXCEEDED: "The job exceeded the configured maximum runtime.",
    ErrorCode.JOB_CANCELLED: "The job was cancelled.",
    ErrorCode.INVALID_APK: "The uploaded file is not a valid APK container.",
    ErrorCode.CORRUPTED_ZIP: "The APK archive is corrupted and cannot be read.",
    ErrorCode.ZIP_ESCAPE_ATTEMPT: "The archive contains an entry that would escape the job directory.",
    ErrorCode.APK_TOO_LARGE: "The APK exceeds the configured processing size limit.",
    ErrorCode.INSUFFICIENT_STORAGE: "There is not enough free storage to process this APK.",
    ErrorCode.MANIFEST_MISSING: "The APK does not contain an AndroidManifest.xml.",
    ErrorCode.MANIFEST_UNPARSEABLE: "The binary AndroidManifest.xml could not be decoded.",
    ErrorCode.RESOURCES_UNPARSEABLE: "The resources.arsc table could not be decoded.",
    ErrorCode.DEX_UNPARSEABLE: "A DEX file could not be parsed.",
    ErrorCode.TOOL_MISSING: "A required external tool is not installed on the processing host.",
    ErrorCode.DECOMPILER_FAILED: "The configured decompiler exited with an error.",
    ErrorCode.PACKAGING_FAILED: "The reconstructed project could not be packaged.",
    ErrorCode.WORKER_CRASH: "The processing worker terminated unexpectedly.",
    ErrorCode.DATABASE_FAILURE: "A database operation failed.",
    ErrorCode.DISK_FULL: "The storage volume is full.",
    ErrorCode.INTERNAL_ERROR: "An unexpected server error occurred.",
}


class LabError(Exception):
    """An error that carries both a stable code and a human sentence."""

    def __init__(self, code: str, message: str | None = None, *, status: int = 400, details: Any = None):
        self.code = code
        self.message = message or MESSAGES.get(code, "Request failed.")
        self.status = status
        self.details = details
        super().__init__(f"{code}: {self.message}")

    def as_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": {"code": self.code, "message": self.message}}
        if self.details is not None:
            body["error"]["details"] = self.details
        return body
