"""Validate authorization material without exposing values, prefixes or fingerprints."""


class CredentialFormatError(ValueError):
    pass


def normalize_api_key(value: str, required: bool = False) -> str:
    token = value.strip()
    if required and not token:
        raise CredentialFormatError("API credential is missing or blank")
    if any(not 33 <= ord(char) <= 126 for char in token):
        raise CredentialFormatError(
            "Invalid API credential format: use only the token, without internal whitespace or control characters"
        )
    return token
