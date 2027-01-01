"""Whether a port can be listened on."""

import socket

from app.services import ports


def test_a_port_is_free_once_its_server_ends() -> None:
    """Linux keeps its closed connections for a minute."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        assert not ports.is_free(port)
        with socket.create_connection(("127.0.0.1", port)) as client:
            # The side that closes first keeps the connection.
            server.accept()[0].close()
            assert client.recv(1) == b""
    assert ports.is_free(port)
