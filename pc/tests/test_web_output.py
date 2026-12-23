import asyncio
import json
import shutil

import aiohttp
import pytest
from conftest import REPO_ROOT

from telemetry import IDLE, Telemetry
from web_output import WebOutput, WebOutputError, lan_ipv4_addresses, telemetry_json

T1 = Telemetry(speed_mph=123.4, rpm=6850, max_rpm=8500, idle_rpm=900, gear=4, race_on=True)


@pytest.fixture
def cfg_path(tmp_path):
    p = tmp_path / "gauge.json"
    shutil.copy(REPO_ROOT / "config" / "gauge.json", p)
    return p


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 10))


async def started(cfg_path, **kw) -> WebOutput:
    web = WebOutput(0, "127.0.0.1", config_path=cfg_path, announce=False, **kw)
    await web.start()
    return web


async def wait_for(cond, timeout=2.0):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.01)


def test_config_json_reflects_file_edits(cfg_path):
    async def main():
        web = await started(cfg_path)
        try:
            async with aiohttp.ClientSession() as s:
                url = f"http://127.0.0.1:{web.port}/config.json"
                async with s.get(url) as r:
                    assert r.status == 200
                    assert (await r.json())["speedo"]["sweep_deg"] == 270
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                cfg["speedo"]["sweep_deg"] = 240
                cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
                async with s.get(url) as r:
                    assert (await r.json())["speedo"]["sweep_deg"] == 240
                cfg_path.write_text("{ half-edited", encoding="utf-8")
                async with s.get(url) as r:
                    assert r.status == 500
        finally:
            await web.stop()
    run(main())


def test_static_files_and_vectors(cfg_path, tmp_path):
    vec = tmp_path / "vectors"
    vec.mkdir()
    (vec / "needle_x.json").write_text('{"kind": "needle", "cases": []}', encoding="utf-8")

    async def main():
        web = await started(cfg_path, vectors_dir=vec)
        try:
            async with aiohttp.ClientSession() as s:
                base = f"http://127.0.0.1:{web.port}"
                async with s.get(base + "/") as r:
                    assert r.status == 200 and "gauge.js" in await r.text()
                async with s.get(base + "/gauge_model.js") as r:
                    assert r.status == 200 and "GaugeModel" in await r.text()
                async with s.get(base + "/%2e%2e/web_output.py") as r:
                    assert r.status == 404
                async with s.get(base + "/vectors/index.json") as r:
                    assert await r.json() == ["needle_x.json"]
                async with s.get(base + "/vectors/needle_x.json") as r:
                    assert (await r.json())["kind"] == "needle"
                async with s.get(base + "/vectors/missing.json") as r:
                    assert r.status == 404
        finally:
            await web.stop()
    run(main())


def test_ws_clients_receive_broadcast_and_dead_client_is_dropped(cfg_path):
    async def main():
        web = await started(cfg_path)
        try:
            async with aiohttp.ClientSession() as s:
                url = f"http://127.0.0.1:{web.port}/ws"
                a = await s.ws_connect(url)
                dead = await s.ws_connect(url)
                await wait_for(lambda: len(web.clients) == 2)

                await web.send(T1)
                msg = await a.receive_json(timeout=2)
                assert msg == {"speed_mph": 123.4, "rpm": 6850, "max_rpm": 8500, "shift_rpm": 0, "shift_hint": 0, "shift_gear": 0,
                               "steady_hint": 0, "steady_gear": 0, "up_rpm": 0, "down_rpm": 0, "gear": 4, "race_on": True}

                # Kill one client abruptly (no close handshake); broadcast must keep working.
                dead._response.connection.transport.abort()
                await wait_for(lambda: len(web.clients) == 1)
                await web.send(IDLE)
                assert (await a.receive_json(timeout=2))["race_on"] is False
                await a.close()
        finally:
            await web.stop()
    run(main())


def test_send_never_blocks_on_a_client(cfg_path):
    async def main():
        web = await started(cfg_path)
        try:
            async with aiohttp.ClientSession() as s:
                ws = await s.ws_connect(f"http://127.0.0.1:{web.port}/ws")
                await wait_for(lambda: len(web.clients) == 1)
                loop = asyncio.get_running_loop()
                t0 = loop.time()
                for _ in range(2000):  # client isn't reading; send() only fills a one-slot mailbox
                    await web.send(T1)
                assert loop.time() - t0 < 1.0
                await ws.close()
        finally:
            await web.stop()
    run(main())


def test_port_in_use_gives_friendly_error(cfg_path):
    async def main():
        web = await started(cfg_path)
        try:
            other = WebOutput(web.port, "127.0.0.1", config_path=cfg_path, announce=False)
            with pytest.raises(WebOutputError, match="already in use"):
                await other.start()
        finally:
            await web.stop()
    run(main())


def test_helpers():
    assert json.loads(telemetry_json(IDLE)) == {"speed_mph": 0.0, "rpm": 0.0, "max_rpm": 0.0, "shift_rpm": 0.0,
                                                "shift_hint": 0, "shift_gear": 0, "steady_hint": 0, "steady_gear": 0, "up_rpm": 0, "down_rpm": 0,
                                                "gear": 0, "race_on": False}
    for ip in lan_ipv4_addresses():
        assert not ip.startswith("127.") and ip.count(".") == 3


def test_browser_copies_every_field_the_server_sends():
    # Regression (2026-11-01): gauge.js rebuilt each message from a field whitelist that lacked
    # shift_rpm and shift_hint, so the phone never showed the learned shift point or blue.
    import re

    js = (REPO_ROOT / "pc" / "web" / "gauge.js").read_text(encoding="utf-8")
    block = re.search(r"latest = \{(.*?)\};", js, re.S)
    assert block, "gauge.js: 'latest = {...}' not found"
    for key in json.loads(telemetry_json(T1)):
        assert re.search(rf"\b{key}\s*:", block.group(1)), f"gauge.js drops '{key}' from WebSocket messages"


def test_bridge_web_flag_parses():
    from gauge_bridge import parse_args

    ports = {"udp_listen_host": "127.0.0.1", "udp_listen_port": 5610, "web_port": 8765}
    a = parse_args(["--mock", "--web"], ports)
    assert a.web and a.web_port == 8765
    assert parse_args(["--web", "--web-port", "9000"], ports).web_port == 9000


def test_bridge_streams_mock_drive_to_browser(monkeypatch, cfg_path):
    import fake_codec
    from gauge_bridge import Bridge, Stats, run_with_web
    from sources import MockSource

    fake_codec.install(monkeypatch)
    web = WebOutput(0, "127.0.0.1", config_path=cfg_path, announce=False)
    got = []

    async def client():
        await wait_for(lambda: web._runner is not None)
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(f"http://127.0.0.1:{web.port}/ws") as ws:
                while len(got) < 5:
                    got.append(await ws.receive_json(timeout=2))

    async def main():
        bridge = Bridge(MockSource(120), [web], Stats(), rate_hz=60)
        await asyncio.gather(run_with_web(bridge, web, 1.0), client())

    run(main())
    assert got[0]["max_rpm"] == 8500 and got[0]["race_on"] is True
    assert web._runner is None  # stopped after the bridge finished


def test_samples_listing_and_files(cfg_path, tmp_path):
    samples = tmp_path / "samples"
    samples.mkdir()
    (samples / "demo.html").write_text("<p>demo</p>", encoding="utf-8")
    (samples / "notes.txt").write_text("hi", encoding="utf-8")
    (samples / "secret.py").write_text("x", encoding="utf-8")

    async def main():
        web = await started(cfg_path, samples_dir=samples)
        try:
            async with aiohttp.ClientSession() as s:
                base = f"http://127.0.0.1:{web.port}/samples/"
                async with s.get(base) as r:
                    page = await r.text()
                    assert r.status == 200 and "demo.html" in page and "notes.txt" in page
                    assert "secret.py" not in page
                async with s.get(base + "demo.html") as r:
                    assert r.status == 200 and "demo" in await r.text()
                for bad in ("secret.py", "missing.html", "%2e%2e%2fconfig.json"):
                    async with s.get(base + bad) as r:
                        assert r.status == 404, bad
        finally:
            await web.stop()
    run(main())
