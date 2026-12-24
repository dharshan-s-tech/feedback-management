"""A minimal IMAP server over TLS, enough to test the mailbox poller against the real protocol."""
import base64
import datetime
import ipaddress
import re
import socketserver
import ssl
import threading
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def make_certificate(folder: Path) -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = folder / "cert.pem", folder / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    return str(cert_file), str(key_file)


class FakeImapServer:
    def __init__(self, folder: Path) -> None:
        self.password = "correct horse"
        self.oauth_token = "token-1"
        self.messages: dict[int, bytes] = {}
        self.uid_validity = 1
        self.logins = 0
        self.commands: list[str] = []
        self.cert_file, key_file = make_certificate(folder)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert_file, key_file)
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def setup(self):
                self.request = context.wrap_socket(self.request, server_side=True)
                super().setup()

            def handle(self):
                outer._serve(self.rfile, self.wfile)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass  # refused certificates end the handshake

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, raw: bytes) -> int:
        uid = max(self.messages, default=0) + 1
        self.messages[uid] = raw
        return uid

    def _serve(self, rfile, wfile) -> None:
        def send(line: str) -> None:
            wfile.write(line.encode() + b"\r\n")

        send("* OK ready")
        while line := rfile.readline():
            tag, _, command = line.decode().strip().partition(" ")
            self.commands.append(command)
            verb = command.split(" ")[0].upper()
            if verb == "CAPABILITY":
                send("* CAPABILITY IMAP4REV1 AUTH=XOAUTH2")
            elif verb == "LOGIN":
                self.logins += 1
                if f'"{self.password}"' not in command:
                    send(f"{tag} NO [AUTHENTICATIONFAILED] secret server banner")
                    continue
            elif verb == "AUTHENTICATE":
                send("+ ")
                sasl = base64.b64decode(rfile.readline()).decode()
                if f"auth=Bearer {self.oauth_token}\x01\x01" not in sasl:
                    send("+ " + base64.b64encode(b'{"status":"400"}').decode())
                    rfile.readline()
                    send(f"{tag} NO AUTHENTICATE failed")
                    continue
            elif verb == "STATUS":
                nxt = max(self.messages, default=0) + 1
                send(f'* STATUS "INBOX" (UIDVALIDITY {self.uid_validity} UIDNEXT {nxt})')
            elif verb in ("SELECT", "EXAMINE"):
                send(f"* {len(self.messages)} EXISTS")
            elif command.upper().startswith("UID SEARCH UID"):
                first = int(re.search(r"(\d+):\*", command).group(1))
                found = [u for u in self.messages if u >= first] or list(self.messages)[-1:]  # as real servers do
                send("* SEARCH " + " ".join(map(str, found)))
            elif command.upper().startswith("UID SEARCH SINCE"):
                send("* SEARCH " + " ".join(map(str, self.messages)))
            elif command.upper().startswith("UID FETCH"):
                uid = int(command.split(" ")[2])
                limit = int(re.search(r"<0\.(\d+)>", command).group(1))
                raw = self.messages[uid][:limit]
                wfile.write(f"* 1 FETCH (UID {uid} BODY[]<0> {{{len(raw)}}}\r\n".encode() + raw + b")\r\n")
            elif verb == "LOGOUT":
                send("* BYE")
                send(f"{tag} OK done")
                return
            send(f"{tag} OK done")
