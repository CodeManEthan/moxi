"""The claim probe goes through `moxi.ipc` on every system: a connect and a close, nothing
sent; and a claim's address follows the home whose environment it is made from."""

from __future__ import annotations

import asyncio
import os
import threading

from moxi import ipc

from moxi_comms import claimfile, claimhold, paths


class Endpoint:
    """A `moxi.ipc` server at `address` that records every call it gets."""

    def __init__(self, address: str):
        self.calls: list[str] = []
        self._loop = asyncio.new_event_loop()
        self._server = self._loop.run_until_complete(ipc.serve(address, self._handle))
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True,
                                        name="claim-probe-endpoint")
        self._thread.start()

    async def _handle(self, conn, method, params):
        self.calls.append(method)

    def close(self) -> None:
        async def close():
            self._server.close()

        asyncio.run_coroutine_threadsafe(close(), self._loop).result(10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(10)
        self._loop.close()


def test_a_served_claim_answers_the_probe_and_is_sent_nothing():
    address = str(paths.claim_socket("probe-1"))
    endpoint = Endpoint(address)
    try:
        assert claimfile.serves(address)
        assert claimfile.socket_answers({"socket": address})
        assert endpoint.calls == []
    finally:
        endpoint.close()
    assert not claimfile.serves(address)


def test_a_claim_no_one_ever_served_reads_as_no():
    assert not claimfile.serves(str(paths.claim_socket("never-served")))
    assert not claimfile.socket_answers({})


def test_a_removed_claim_leaves_no_lock_and_a_live_one_keeps_it():
    address = str(paths.claim_socket("probe-2"))
    endpoint = Endpoint(address)
    try:
        claimhold.remove_socket(address)
        assert claimfile.serves(address)
        assert os.path.exists(claimhold.ipc_lock_path(address))
    finally:
        endpoint.close()
    claimhold.remove_socket(address)
    assert not os.path.exists(claimhold.ipc_lock_path(address))


def test_a_claim_address_follows_the_home_of_the_env_it_is_made_from(tmp_path):
    other = {**os.environ, "MOXI_COMMS_RUNTIME_DIR": str(tmp_path / "rt")}
    assert paths.claim_socket("k", other) != paths.claim_socket("k")
    assert paths.claim_socket("k", dict(os.environ)) == paths.claim_socket("k")
