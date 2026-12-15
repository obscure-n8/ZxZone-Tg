"""Parser for /leech arguments: [link] [-n name] [-z [password]] [-e [password]]."""
import re
from dataclasses import dataclass

_FLAG_RE = re.compile(r"(?<!\S)-(n|z|e)(?!\S)")
_URL_PREFIXES = ("http://", "https://")


@dataclass
class LeechArgs:
    link: str = ""
    new_name: str = ""
    compress: bool = False
    zip_password: str = ""
    extract: bool = False
    unzip_password: str = ""


def _unquote_value(value: str) -> str:
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_leech_args(text: str) -> LeechArgs:
    """Parse the whole command text or caption. Raises ValueError on bad input."""
    lines = (text or "").strip().splitlines() or [""]
    first = lines[0].split(maxsplit=1)
    if len(first) > 1:
        body = first[1]  # ignore extra caption lines below the command
    else:
        body = " ".join(lines[1:])  # "/l" on one line, link on the next

    pieces = _FLAG_RE.split(body)
    args = LeechArgs(link=pieces[0].strip())

    for flag, raw in zip(pieces[1::2], pieces[2::2]):
        value = raw.strip()
        # Allow "/l -z https://link": the URL is the link, not the password.
        if not args.link and flag != "n" and value.startswith(_URL_PREFIXES):
            args.link, _, value = value.partition(" ")
        value = _unquote_value(value)
        if flag == "n":
            if not value:
                raise ValueError("-n needs a file name.")
            args.new_name = value
        elif flag == "z":
            args.compress, args.zip_password = True, value
        else:
            args.extract, args.unzip_password = True, value

    if args.link and not args.link.startswith(_URL_PREFIXES):
        raise ValueError("Invalid HTTP/HTTPS URL provided.")
    return args
