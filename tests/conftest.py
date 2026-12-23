import threading
from collections.abc import Iterator

import pytest

from exam_seating_generator.web.server import EditorHandler, EditorServer


@pytest.fixture
def editor_server() -> Iterator[EditorServer]:
    with EditorServer(("127.0.0.1", 0), EditorHandler) as server:
        # The short interval is how long every test waits for its server to stop.
        serve = {"poll_interval": 0.02}
        thread = threading.Thread(target=server.serve_forever, kwargs=serve, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)
