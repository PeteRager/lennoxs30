"""Utility functions."""

REDACTED = "**redacted**"

redacted_fields = ["email", "password"]


def dict_redact_fields(i_dict):
    """Redact fields."""
    if i_dict is None:
        return None
    mydict = {}
    for k, v in i_dict.items():
        if k in redacted_fields:
            mydict[k] = REDACTED
        else:
            mydict[k] = v
    return mydict


def redact_email(email: str) -> str:
    """Redact email."""
    red = ""
    for i in range(len(email)):
        if i > 4 and i % 3 == 0 and email[i] != "@" and email[i] != ".":
            red = red + "_"
        else:
            red = red + email[i]
    return red
