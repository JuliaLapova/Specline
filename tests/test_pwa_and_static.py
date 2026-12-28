"""Tests for PWA manifest, service worker, icons, and SPA static serving."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from specline.api import create_app


def _png_rgba_pixels(data: bytes) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    offset = 8
    width = height = 0
    bit_depth = color_type = interlace = -1
    idat = bytearray()
    while offset < len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        tag = data[offset + 4 : offset + 8]
        chunk = data[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
        elif tag == b"IDAT":
            idat.extend(chunk)
        elif tag == b"IEND":
            break
    assert bit_depth == 8 and color_type == 6 and interlace == 0
    raw = zlib.decompress(bytes(idat))
    stride = width * 4
    rows: list[bytearray] = []
    src = 0
    prev = bytearray(stride)
    for _ in range(height):
        filter_type = raw[src]
        src += 1
        row = bytearray(raw[src : src + stride])
        src += stride
        if filter_type == 1:
            for i in range(stride):
                left = row[i - 4] if i >= 4 else 0
                row[i] = (row[i] + left) & 255
        elif filter_type == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif filter_type == 3:
            for i in range(stride):
                left = row[i - 4] if i >= 4 else 0
                row[i] = (row[i] + ((left + prev[i]) // 2)) & 255
        elif filter_type == 4:
            for i in range(stride):
                a = row[i - 4] if i >= 4 else 0
                b = prev[i]
                c = prev[i - 4] if i >= 4 else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 255
        elif filter_type != 0:
            raise AssertionError(f"unsupported PNG filter {filter_type}")
        rows.append(row)
        prev = row
    pixels = [
        (row[i], row[i + 1], row[i + 2], row[i + 3])
        for row in rows
        for i in range(0, stride, 4)
    ]
    return width, height, pixels


def _maskable_badge_outside_safe_zone(data: bytes) -> int:
    width, height, pixels = _png_rgba_pixels(data)
    assert width == height
    cx = cy = (width - 1) / 2
    safe_r = 0.4 * width
    outside = 0
    for index, (r, g, b, a) in enumerate(pixels):
        if a < 20 or r < 230 or g < 230 or b < 230:
            continue
        x = index % width
        y = index // width
        if ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 > safe_r:
            outside += 1
    return outside


def test_pwa_manifest_sw_and_spa_served_from_built_dist(tmp_path: Path) -> None:
    dist_dir = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    assert (dist_dir / "index.html").is_file(), (
        "frontend/dist/index.html missing — run `cd frontend && npm run build` first"
    )

    app = create_app(db_path=tmp_path / "specline.db", frontend_dist=dist_dir)
    with TestClient(app, base_url="http://localhost:8420") as client:
        manifest_res = client.get("/manifest.webmanifest")
        assert manifest_res.status_code == 200
        assert "application/manifest+json" in manifest_res.headers["content-type"]
        assert manifest_res.headers.get("cache-control") == "no-cache"
        manifest = manifest_res.json()
        assert manifest["name"] == "Specline"
        assert manifest["display"] == "standalone"
        assert manifest["start_url"] == "/"
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        assert {"192x192", "512x512"}.issubset(sizes)
        purposes = {icon.get("purpose", "any") for icon in manifest["icons"]}
        assert any("maskable" in purpose for purpose in purposes)

        for icon_path in (
            "/icons/icon-192.png",
            "/icons/icon-512.png",
            "/icons/icon-192-maskable.png",
            "/icons/icon-512-maskable.png",
        ):
            icon_res = client.get(icon_path)
            assert icon_res.status_code == 200
            assert icon_res.content.startswith(b"\x89PNG\r\n\x1a\n")
            assert icon_res.headers.get("cache-control") == "no-cache"

        svg_res = client.get("/icons/icon.svg")
        assert svg_res.status_code == 200
        assert "image/svg+xml" in svg_res.headers["content-type"]
        assert svg_res.headers.get("cache-control") == "no-cache"
        assert b"<circle" in svg_res.content
        assert b"stroke-linecap" in svg_res.content

        for icon in manifest["icons"]:
            if "maskable" not in icon.get("purpose", ""):
                continue
            icon_res = client.get(icon["src"])
            assert icon_res.status_code == 200
            assert _maskable_badge_outside_safe_zone(icon_res.content) == 0

        sw_res = client.get("/sw.js")
        assert sw_res.status_code == 200
        assert "javascript" in sw_res.headers["content-type"]
        assert "serviceWorker" not in sw_res.text and "self.addEventListener" in sw_res.text
        assert 'cache: "reload"' in sw_res.text
        assert 'cache: "no-cache"' in sw_res.text

        # SPA root and client-side deep link fallback both return index.html
        for path in ("/", "/specs/123", "/issues/SPEC-1"):
            html_res = client.get(path)
            assert html_res.status_code == 200
            assert html_res.headers.get("cache-control") == "no-cache"
            assert 'rel="manifest"' in html_res.text
            assert 'rel="icon"' in html_res.text
            assert "/icons/icon.svg" in html_res.text
            assert 'data-theme="light"' in html_res.text
            theme_script_at = html_res.text.find("specline-theme")
            module_at = html_res.text.find('type="module"')
            assert 0 <= theme_script_at < module_at

        # Unknown /api route returns 404 JSON on both GET and non-GET methods (#12)
        assert client.get("/api/does-not-exist").status_code == 404
        assert client.post("/api/does-not-exist").status_code == 404
        assert client.delete("/api/does-not-exist").status_code == 404
        assert client.post("/api").status_code == 404
        assert client.post("/mcp/extra").status_code == 404

        # Existing /api route with wrong method still returns 405 Method Not Allowed (#24)
        assert client.post("/api/health").status_code == 405
        assert client.put("/api/projects").status_code == 405

        # OpenAPI schema has no duplicate operationId warnings (#25)
        import warnings

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            schema_res = client.get("/openapi.json")
            assert schema_res.status_code == 200
        dup_warnings = [w for w in caught if "Duplicate Operation ID" in str(w.message)]
        assert dup_warnings == []

        # Missing assets or /mcp/* must return 404, not index.html; null-byte path must not 500 (#12)
        assert client.get("/assets/missing-chunk.js").status_code == 404
        assert client.get("/mcp/extra").status_code == 404
        assert client.get("/foo%00bar").status_code in (400, 404)
        assert client.head("/").status_code == 200
        assert client.head("/manifest.webmanifest").status_code == 200
        assert app.url_path_for("serve_manifest") == "/manifest.webmanifest"

        # /mcp works side-by-side with built frontend/dist/
        mcp_res = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert mcp_res.status_code == 200
        assert "tools" in mcp_res.json()["result"]

        # POST /api and POST /mcp/extra must return 404, not 405 from SPA fallback
        assert client.post("/api").status_code == 404
        assert client.post("/mcp/extra").status_code == 404

        # Non-GET/HEAD requests to SPA paths return 405 Method Not Allowed with Allow header
        post_root = client.post("/")
        assert post_root.status_code == 405
        assert "GET" in post_root.headers.get("allow", "")
        assert client.delete("/specs/123").status_code == 405


def test_spa_double_slash_and_sw_cache_headers_raw_asgi(tmp_path: Path) -> None:
    import asyncio

    dist_dir = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    app = create_app(db_path=tmp_path / "raw_asgi.db", frontend_dist=dist_dir)

    async def call_raw(method: str, path: str) -> tuple[int, dict[str, str]]:
        status_code = 0
        headers: dict[str, str] = {}
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": [(b"host", b"localhost:8420")],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8420),
        }

        body_sent = False

        async def receive() -> dict[str, object]:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, object]) -> None:
            nonlocal status_code, headers
            if message["type"] == "http.response.start":
                status_code = int(message["status"])  # type: ignore[arg-type]
                headers = {
                    k.decode("latin1").lower(): v.decode("latin1")
                    for k, v in message["headers"]  # type: ignore[union-attr]
                }

        await app(scope, receive, send)
        return status_code, headers

    for bad_path in (
        "//api/nope",
        "/./api/nope",
        "/foo/../api/nope",
        "//mcp/extra",
        "/./mcp/extra",
        "//assets/missing.js",
        "/./assets/missing.js",
        "//icons/missing.png",
        "/./icons/missing.png",
    ):
        status, _ = asyncio.run(call_raw("GET", bad_path))
        assert status == 404, f"{bad_path} returned {status}"

    post_dot_api, _ = asyncio.run(call_raw("POST", "/./api/nope"))
    assert post_dot_api == 404

    sw_status, sw_headers = asyncio.run(call_raw("GET", "/./sw.js"))
    assert sw_status == 200
    assert sw_headers.get("cache-control") == "no-cache"

