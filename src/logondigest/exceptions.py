"""Errors whose messages are safe to show in a terminal."""


class AuditError(Exception):
    """The operation failed and the process must exit with a nonzero status."""


class InvalidReport(AuditError):
    """A local report is incomplete, inconsistent or unsupported."""


class IngestionError(AuditError):
    """The requested submission did not finish successfully."""
