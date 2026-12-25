"""A PostgreSQL proxy that, like a connection pool, hides the server's process.

A pool sends each client a process number of its own (message ``K``) and lends
it a server connection. This one passes everything else on unchanged.
"""

import socket
import struct
import threading
from contextlib import contextmanager

#: Request codes a client may send before its start message: TLS, GSS.
_ENCRYPTION = (80877103, 80877104)


def _exactly(sock, size):
    data = b""
    while len(data) < size:
        more = sock.recv(size - len(data))
        if not more:
            raise ConnectionError("closed")
        data += more
    return data


def _copy(source, target):
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass
    finally:
        target.close()


def _answers(server, client):
    try:
        while True:
            head = _exactly(server, 5)
            body = _exactly(server, struct.unpack("!i", head[1:])[0] - 4)
            if head[:1] == b"K":
                pid = struct.unpack("!i", body[:4])[0]
                body = struct.pack("!i", pid + 1_000_000) + body[4:]
            client.sendall(head + body)
    except OSError:
        pass
    finally:
        client.close()


def _serve(client, open_server):
    while True:
        size = _exactly(client, 4)
        body = _exactly(client, struct.unpack("!i", size)[0] - 4)
        if struct.unpack("!i", body[:4])[0] not in _ENCRYPTION:
            break
        client.sendall(b"N")
    server = open_server()
    server.sendall(size + body)
    threading.Thread(target=_answers, args=(server, client), daemon=True).start()
    _copy(client, server)


@contextmanager
def pool_like_proxy(open_server):
    """Yield the port of the proxy; ``open_server`` connects to PostgreSQL."""
    listener = socket.create_server(("127.0.0.1", 0))

    def accept():
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            threading.Thread(
                target=_serve, args=(client, open_server), daemon=True
            ).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        yield listener.getsockname()[1]
    finally:
        listener.close()
