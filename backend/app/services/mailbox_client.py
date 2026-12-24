"""Read-only IMAP access. Blocking code: call it through asyncio.to_thread."""
from __future__ import annotations
import base64
import imaplib
import ipaddress
import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

from app.core.config import settings


class MailboxError(Exception):
    """A problem the administrator can act on. The text is shown in the UI, so it never contains secrets."""


@dataclass(frozen=True)
class MailboxLogin:
    provider: str
    address: str
    public: Dict[str, str]
    secrets: Dict[str, str]


def resolve_mail_host(host: str, port: int) -> List[str]:
    """Resolves once and returns the addresses to connect to, so a second lookup cannot swap them."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise MailboxError(f"The server name '{host}' was not found") from exc
    addresses = [str(info[4][0]) for info in infos]
    if not settings.mailbox_private_hosts_allowed:
        for address in addresses:
            ip = ipaddress.ip_address(address.split("%")[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if not ip.is_global or ip.is_multicast:
                raise MailboxError(f"The server '{host}' is on a private network, which is not allowed here")
    return list(dict.fromkeys(addresses))


class _PinnedIMAP(imaplib.IMAP4_SSL):
    """Connects to addresses that were checked before, while the certificate is verified for the name."""

    def __init__(self, host: str, port: int, addresses: List[str], timeout: float) -> None:
        self._addresses = addresses
        super().__init__(host, port, ssl_context=ssl.create_default_context(), timeout=timeout)

    def _open_tcp(self, timeout: Optional[float]) -> socket.socket:
        # A name can have IPv6 and IPv4 addresses of which only one kind is reachable from here
        for address in self._addresses[:-1]:
            try:
                return socket.create_connection((address, self.port), timeout)
            except OSError:
                continue
        return socket.create_connection((self._addresses[-1], self.port), timeout)

    def _create_socket(self, timeout: Optional[float]) -> ssl.SSLSocket:
        sock = self._open_tcp(timeout)
        try:
            return self.ssl_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _fetch_token(url: str, form: Dict[str, str]) -> str:
    if not url.startswith("https://"):
        raise MailboxError("The OAuth token address must use https")
    request = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode("ascii"), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=settings.MAILBOX_CONNECT_TIMEOUT_SECONDS) as response:  # nosec B310
            token = json.loads(response.read(1_000_000)).get("access_token")
    except urllib.error.HTTPError as exc:
        try:
            code = str(json.loads(exc.read(100_000)).get("error", ""))
        except (ValueError, AttributeError):
            code = ""
        code = code if re.fullmatch(r"[a-z_]{1,40}", code) else f"HTTP {exc.code}"
        raise MailboxError(f"The provider refused the OAuth credentials ({code})") from exc
    except (OSError, ValueError, AttributeError) as exc:
        raise MailboxError("The provider's sign-in service cannot be reached") from exc
    if not isinstance(token, str) or not token:
        raise MailboxError("The provider returned no access token")
    return token


def _oauth_token(login: MailboxLogin) -> str:
    form = {"client_id": login.public["client_id"], "client_secret": login.secrets["client_secret"]}
    if login.provider == "gmail_oauth":
        form |= {"grant_type": "refresh_token", "refresh_token": login.secrets["refresh_token"]}
        return _fetch_token(settings.GOOGLE_OAUTH_TOKEN_URL, form)
    form |= {"grant_type": "client_credentials", "scope": "https://outlook.office365.com/.default"}
    return _fetch_token(settings.MICROSOFT_OAUTH_TOKEN_URL.replace("{tenant}", login.public["tenant_id"]), form)


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _utf7_folder(name: str) -> str:
    """Folder names use IMAP's own UTF-7 variant (RFC 3501, 5.1.3)."""

    def encode(match: re.Match[str]) -> str:
        text = match.group(0)
        if text == "&":
            return "&-"
        return "&" + base64.b64encode(text.encode("utf-16-be")).decode("ascii").rstrip("=").replace("/", ",") + "-"

    return re.sub(r"&|[^\x20-\x7e]+", encode, name)


class ImapMailbox:
    """One connection. The folder is opened read-only, so messages are never changed or marked as read."""

    def __init__(self, login: MailboxLogin) -> None:
        self._login = login
        self._imap: Optional[_PinnedIMAP] = None
        self.uid_validity = 0
        self.uid_next = 1

    def open(self) -> None:
        login = self._login
        if login.provider == "imap":
            host, port, token = login.public["host"], int(login.public["port"]), None
        else:
            host = settings.GOOGLE_IMAP_HOST if login.provider == "gmail_oauth" else settings.MICROSOFT_IMAP_HOST
            port, token = 993, _oauth_token(login)
        addresses = resolve_mail_host(host, port)
        try:
            imap = _PinnedIMAP(host, port, addresses, settings.MAILBOX_CONNECT_TIMEOUT_SECONDS)
        except ssl.SSLCertVerificationError as exc:
            raise MailboxError(f"The certificate of '{host}' is not valid") from exc
        except (OSError, imaplib.IMAP4.error) as exc:
            raise MailboxError(f"No secure connection to '{host}' on port {port}") from exc
        self._imap = imap
        try:
            if token:
                sasl = f"user={login.address}\x01auth=Bearer {token}\x01\x01".encode("utf-8")
                # The second callback answers the server's error details with an empty line
                answers = iter([sasl])
                imap.authenticate("XOAUTH2", lambda _: next(answers, b""))
            else:
                self._password_login(imap, login.public["username"], login.secrets["password"])
        except imaplib.IMAP4.abort as exc:
            raise MailboxError("The mail server closed the connection during sign-in") from exc
        except imaplib.IMAP4.error as exc:
            raise MailboxError("The mail server refused the sign-in. Check the user name and credentials") from exc
        self._select(imap, login.public["folder"])

    @staticmethod
    def _password_login(imap: imaplib.IMAP4, username: str, password: str) -> None:
        if (username + password).isascii():
            imap.login(username, password)
        else:  # LOGIN only carries ASCII
            imap.authenticate("PLAIN", lambda _: f"\0{username}\0{password}".encode("utf-8"))

    def _select(self, imap: imaplib.IMAP4, folder: str) -> None:
        name = _quote(_utf7_folder(folder))
        try:
            status, data = imap.status(name, "(UIDVALIDITY UIDNEXT)")
            text = b" ".join(d for d in data if isinstance(d, bytes)).decode("ascii", "replace")
            found = {k: int(v) for k, v in re.findall(r"(UIDVALIDITY|UIDNEXT) (\d+)", text)}
            if status != "OK" or len(found) != 2 or imap.select(name, readonly=True)[0] != "OK":
                raise MailboxError(f"The folder '{folder}' cannot be opened")
        except imaplib.IMAP4.abort as exc:
            raise MailboxError("The mail server closed the connection") from exc
        except imaplib.IMAP4.error as exc:
            raise MailboxError(f"The folder '{folder}' cannot be opened") from exc
        self.uid_validity, self.uid_next = found["UIDVALIDITY"], found["UIDNEXT"]

    def _search(self, *criteria: str) -> List[int]:
        status, data = self._connection.uid("SEARCH", *criteria)
        if status != "OK":
            raise MailboxError("The mail server could not list the messages")
        return sorted(int(uid) for line in data if line for uid in line.split())

    @property
    def _connection(self) -> imaplib.IMAP4:
        if self._imap is None:
            raise MailboxError("Not connected")
        return self._imap

    def uids_after(self, last_uid: int) -> List[int]:
        # "n:*" always includes the newest message, even when its UID is below n
        return [uid for uid in self._search("UID", f"{last_uid + 1}:*") if uid > last_uid]

    def uids_since(self, moment: datetime) -> List[int]:
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # strftime would use the locale
        return self._search("SINCE", f"{moment.day:02d}-{months[moment.month - 1]}-{moment.year}")

    def fetch(self, uid: int) -> Optional[bytes]:
        """The raw message, cut off at the size limit. None when it was deleted in the meantime."""
        status, data = self._connection.uid("FETCH", str(uid), f"(BODY.PEEK[]<0.{settings.MAILBOX_MAX_MESSAGE_BYTES}>)")
        if status != "OK":
            raise MailboxError("The mail server could not deliver a message")
        return next((part[1] for part in data if isinstance(part, tuple)), None)

    def close(self) -> None:
        if self._imap is not None:
            try:
                self._imap.logout()
            except (OSError, imaplib.IMAP4.error):
                self._imap.shutdown()
