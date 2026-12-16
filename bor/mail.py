"""Build outbound messages and save them in Maildir folders."""

from __future__ import annotations

import email.utils
import mimetypes
import os
import re
import tempfile
from collections.abc import Sequence
from email import encoders
from email.header import Header
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from uuid import uuid4

from bor import __version__
from bor.config import IdentityConfig
from bor.mu import EmailMessage, MuInterface


def bracketed_msgids(value: str) -> list[str]:
    """Return the Message-IDs in `value`, each in RFC 5322 `<id>` form.

    Accepts a single bare or bracketed ID, or a References-style list
    (`<a@x> <b@y>`, also without separating whitespace). mu and the message
    parser hand us IDs without brackets, but In-Reply-To/References need them:
    other mail clients, and mu itself, fail to thread replies otherwise.
    """
    ids = re.findall(r"<([^<>\s]+)>", value) or value.split()
    return [f"<{mid.strip('<>')}>" for mid in ids if mid.strip("<>")]


def compose_references(reply_to: EmailMessage) -> str:
    """
    Build the References header value when replying to a message.

    Args:
        reply_to: Message being replied to

    Returns:
        Space-separated References header value (may be empty)
    """
    if not reply_to or not reply_to.msgid:
        return ""

    chain: list[str] = []
    for value in [*(reply_to.references or []), reply_to.msgid]:
        for msgid in bracketed_msgids(value):
            if msgid not in chain:
                chain.append(msgid)

    return " ".join(chain)


def _format_address(name: str, email_addr: str) -> str:
    """
    Format an email address with proper encoding for non-ASCII names.

    Args:
        name: Display name (may contain non-ASCII characters)
        email_addr: Email address

    Returns:
        Properly formatted and encoded address string
    """
    if not name:
        return email_addr

    # Check if name contains non-ASCII characters
    try:
        name.encode("ascii")
        # ASCII only - use simple formataddr
        return email.utils.formataddr((name, email_addr))
    except UnicodeEncodeError:
        # Non-ASCII - encode the name using RFC 2047
        encoded_name = Header(name, "utf-8").encode()
        return f"{encoded_name} <{email_addr}>"


def _format_address_list(addresses: str) -> str:
    """
    Format a list of email addresses with proper encoding.

    Args:
        addresses: Comma-separated list of addresses (may be "Name <email>" or just "email")

    Returns:
        Properly formatted and encoded address list
    """
    if not addresses:
        return ""

    result = []
    # Use email.utils.getaddresses which handles quoted strings and commas properly
    parsed = email.utils.getaddresses([addresses])

    for name, email_addr in parsed:
        if email_addr:
            result.append(_format_address(name, email_addr))

    return ", ".join(result)


def attachment_part(path: Path) -> MIMEBase:
    """Build the MIME part for an attached file.

    The type is guessed from the file name so recipients can preview it,
    and the name is passed as a header parameter so it is quoted, and
    RFC 2231-encoded when not ASCII ("My Report.pdf", "Čestitka.pdf").

    Raises:
        OSError: If the file cannot be read.
    """
    try:
        data = path.read_bytes()
    except OSError as error:
        raise OSError(f"Cannot read attachment {path}: {error.strerror or error}") from error

    content_type, encoding = mimetypes.guess_type(path.name)
    if content_type is None or encoding is not None:
        content_type = "application/octet-stream"
    maintype, subtype = content_type.split("/", 1)

    part = MIMEBase(maintype, subtype, name=path.name)
    part.set_payload(data)
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", "attachment", filename=path.name)
    return part


def build_message(
    identity: IdentityConfig,
    *,
    to: str,
    subject: str,
    body: str,
    attachments: Sequence[Path] = (),
    cc: str = "",
    bcc: str = "",
    threading: tuple[str, str] = ("", ""),
) -> MIMEMultipart:
    """Build the same MIME message for compose and assistant drafts."""
    msg = MIMEMultipart("mixed" if attachments else "alternative")
    msg["From"] = _format_address(identity.name, identity.email)
    msg["To"] = _format_address_list(to)
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid()
    msg["User-Agent"] = f"Bor/{__version__}"

    in_reply_to, references = threading
    for header, value in (
        ("CC", _format_address_list(cc)),
        ("BCC", _format_address_list(bcc)),
        ("In-Reply-To", in_reply_to),
        ("References", references),
    ):
        if value:
            msg[header] = value

    msg.attach(MIMEText(body, "plain", "utf-8"))
    for path in attachments:
        msg.attach(attachment_part(path))
    return msg


def save_to_maildir(mu: MuInterface, folder: str, msg: MIMEMultipart, *, draft: bool) -> None:
    """Publish a complete message under a unique name and queue it for indexing."""
    folder_path = Path(mu.get_root_maildir()) / folder.lstrip("/")
    for subdir in ("cur", "new", "tmp"):
        (folder_path / subdir).mkdir(parents=True, exist_ok=True)

    filename = f"{uuid4().hex}.{os.uname().nodename}:2,{'DS' if draft else 'S'}"
    target = folder_path / "cur" / filename
    data = msg.as_bytes()
    handle = tempfile.NamedTemporaryFile(dir=folder_path / "tmp", delete=False)
    staging = Path(handle.name)
    try:
        with handle:
            handle.write(data)
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)
    mu.queue_reindex(added=str(target))
