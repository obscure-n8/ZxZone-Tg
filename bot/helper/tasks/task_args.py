"""Parser for leech and mirror arguments."""
import re
from dataclasses import dataclass

_FLAG_RE = re.compile(r"(?<!\S)-(n|z|e|i|H)(?!\S)")
_URL_PREFIXES = ("http://", "https://")


@dataclass
class LeechArgs:
    link: str = ""
    new_name: str = ""
    compress: bool = False
    zip_password: str = ""
    extract: bool = False
    unzip_password: str = ""
    bulk: int = 0
    select: bool = False
    links: list[str] | None = None
    mirror: bool = False
    clink: bool = False
    headers: dict[str, str] | None = None


def _unquote_value(value: str) -> str:
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_source_list(text: str) -> list[str]:
    """Extract HTTP(S)/magnet links from command text, one per line or reply sequence."""
    source_text = re.sub(
        r"(?<!\S)-H\s+(?:\"[^\"]*\"|'[^']*'|\S+)",
        "",
        text or "",
    )
    found = re.findall(r"(?:https?://|magnet:\?)[^\s]+", source_text)
    return [link.rstrip(")]>.,\"'") for link in found]


def parse_leech_args(text: str) -> LeechArgs:
    """Parse the whole command text or caption. Raises ValueError on bad input."""
    lines = (text or "").strip().splitlines() or [""]
    first = lines[0].split(maxsplit=1)
    if len(first) > 1:
        body = "\n".join([first[1], *lines[1:]])
    else:
        body = " ".join(lines[1:])  # "/l" on one line, link on the next

    pieces = _FLAG_RE.split(body)
    args = LeechArgs(link=pieces[0].strip())
    args.links = []
    args.bulk = 0
    args.select = "-s" in re.findall(r"(?<!\S)-s(?!\S)", body)
    bulk_match = re.search(r"(?<!\S)-b(?:\s+|=)?(\d+)(?!\S)", body)
    if bulk_match:
        args.bulk = max(1, int(bulk_match.group(1)))
    body = re.sub(r"(?<!\S)-s(?!\S)", "", body)
    body = re.sub(r"(?<!\S)-b(?:\s+|=)?\d+(?!\S)", "", body)
    pieces = _FLAG_RE.split(body)
    args.link = pieces[0].strip()

    for flag, raw in zip(pieces[1::2], pieces[2::2]):
        value = raw.strip()
        # Allow "/l -z https://link": the URL is the link, not the password.
        if not args.link and flag != "n" and (
            value.startswith(_URL_PREFIXES) or value.startswith("magnet:?")
        ):
            args.link, _, value = value.partition(" ")
        value = _unquote_value(value)
        if flag == "n":
            if not value:
                raise ValueError("-n needs a file name.")
            args.new_name = value
        elif flag == "i":
            if not value.isdigit() or int(value) < 1:
                raise ValueError("-i needs a positive item count.")
            args.bulk = int(value)
        elif flag == "H":
            if ":" not in value:
                raise ValueError("-H needs a header in 'Name: value' form.")
            key, header_value = value.split(":", 1)
            key, header_value = key.strip(), header_value.strip()
            if not key or not header_value:
                raise ValueError("-H needs a header in 'Name: value' form.")
            args.headers = args.headers or {}
            args.headers[key] = header_value
        elif flag == "z":
            args.compress, args.zip_password = True, value
        else:
            args.extract, args.unzip_password = True, value

    args.links = parse_source_list(body)
    if not args.links:
        args.links = parse_source_list(args.link)
    if args.links:
        args.link = args.links[0]
    elif args.link and not args.link.startswith(_URL_PREFIXES) and not args.link.startswith("magnet:?"):
        raise ValueError("Invalid HTTP/HTTPS URL provided.")
    return args
