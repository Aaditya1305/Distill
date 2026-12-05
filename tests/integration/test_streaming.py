"""The proxy must pass chunks through as they arrive, not buffer the reply.

Runs real servers on sockets: the fake upstream holds back its second chunk
until the client has received the first one through the proxy.
"""

import asyncio
import contextlib
import threading
import time

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import StreamingResponse
from starlette.routing import Route

from distill import proxy


@contextlib.contextmanager
def serve(app):
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    end = time.monotonic() + 5
    while not srv.started:
        assert time.monotonic() < end, "server didn't start"
        time.sleep(0.01)
    port = srv.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.should_exit = True
        t.join(5)


def test_chunks_arrive_before_reply_ends(tmp_path):
    go = threading.Event()

    async def messages(req):
        async def gen():
            yield b"data: first\n\n"
            end = time.monotonic() + 5
            while not go.is_set() and time.monotonic() < end:
                await asyncio.sleep(0.01)
            yield b"data: second\n\n" if go.is_set() else b"data: buffered\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    up = Starlette(routes=[Route("/v1/messages", messages, methods=["POST"])])
    with serve(up) as up_url:
        app = proxy.make_app({"anthropic": up_url, "openai": up_url}, db_path=tmp_path / "d.db")
        with serve(app) as url, httpx.stream("POST", url + "/v1/messages", json={}, timeout=10) as r:
            it = r.iter_raw()
            assert next(it) == b"data: first\n\n"
            go.set()
            assert b"".join(it) == b"data: second\n\n"
