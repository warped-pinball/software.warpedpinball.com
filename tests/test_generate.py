import pytest
import base64
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
)

import scripts.generate as generate  # noqa: E402


def test_product_assets_known_products():
    assert generate.PRODUCT_ASSETS == {
        "sys11": "update.json",
        "wpc": "update_wpc.json",
        "em": "update_em.json",
        "data_east": "update_data_east.json",
        "whitestar": "update_whitestar.json",
        "classic": "update_classic.json",
    }


def test_calculate_json_hash_deterministic():
    data1 = {"a": 1, "b": 2}
    data2 = {"b": 2, "a": 1}
    hash1 = generate.calculate_json_hash(data1)
    hash2 = generate.calculate_json_hash(data2)
    assert hash1 == hash2


def make_update_file(metadata, files=(b"file-one", b"file-two"), newline=b"\n"):
    body = newline.join([json.dumps(metadata).encode(), *files])
    sha256 = hashlib.sha256(body).hexdigest()
    signature = json.dumps({"sha256": sha256, "signature": "sig"}).encode()
    return body + newline + signature + newline, sha256


def test_parse_update_file_reads_metadata_and_trailing_checksum():
    content, sha256 = make_update_file({"version": "1.0"})
    assert generate.parse_update_file(content) == ({"version": "1.0"}, sha256, "sig")


def test_parse_update_file_without_checksum_line():
    content = json.dumps({"version": "1.0"}).encode() + b"\nBINARYDATA"
    assert generate.parse_update_file(content) == ({"version": "1.0"}, None, None)


def test_parse_update_file_reports_mismatched_checksum(capsys):
    content, sha256 = make_update_file({"version": "1.0"})
    tampered = content.replace(b"file-one", b"file-0ne")
    assert generate.parse_update_file(tampered) == (
        {"version": "1.0"},
        sha256,
        "sig",
    )
    assert "does not match" in capsys.readouterr().err


def test_fetch_update_file_success(monkeypatch):
    content, sha256 = make_update_file({"version": "1.0"})

    class MockResponse:
        status_code = 200

    MockResponse.content = content
    monkeypatch.setattr(generate.requests, "get", lambda url: MockResponse())
    result = generate.fetch_update_file("http://example.com/update.json")
    assert result == ({"version": "1.0"}, sha256, "sig")


def test_fetch_update_file_failure(monkeypatch):
    class MockResponse:
        status_code = 404
        content = b""

    monkeypatch.setattr(generate.requests, "get", lambda url: MockResponse())
    assert generate.fetch_update_file("http://example.com/missing.json") is None


def test_parse_release_versions():
    body = (
        "Some notes\n"
        "## Versions\n"
        "**Vector**: `1.3.11-dev83`\n"
        "**Sys11**: `1.0.0-dev83`\n"
        "**WPC**: `0.0.0-dev83`\n"
        "**EM**: `0.0.1-dev83`\n"
        "**Data East**: `0.0.1-dev83`\n"
        "**Whitestar**: `0.0.1-dev83`\n"
        "**Classic**: `0.0.2-dev83`\n"
        "<!-- END VERSIONS SECTION -->\nMore text"
    )
    versions = generate.parse_release_versions(body)
    assert versions == {
        "vector": "1.3.11-dev83",
        "sys11": "1.0.0-dev83",
        "wpc": "0.0.0-dev83",
        "em": "0.0.1-dev83",
        "dataeast": "0.0.1-dev83",
        "whitestar": "0.0.1-dev83",
        "classic": "0.0.2-dev83",
    }


def test_normalize_product_name_handles_separators():
    assert generate.normalize_product_name("Data East") == "dataeast"
    assert generate.normalize_product_name("data_east") == "dataeast"
    assert generate.normalize_product_name("Data-East") == "dataeast"


def test_product_version_lookup_uses_normalized_key():
    versions = {"dataeast": "0.1.0"}
    product = "data_east"
    assert versions.get(generate.normalize_product_name(product), "fallback") == "0.1.0"


def test_parse_release_versions_missing():
    body = "No version info"
    versions = generate.parse_release_versions(body)
    assert versions == {}



def test_parse_release_versions_whitespace():
    body = (
        "Intro text\r\n"
        "##   VERSIONS   \r\n"
        "**Vector** :   `2.0`\r\n"
        "<!-- END VERSIONS SECTION -->\r\n"
    )
    assert generate.parse_release_versions(body) == {"vector": "2.0"}


def test_main_uses_versions_parser_for_formatted_and_setext_headings(monkeypatch, tmp_path):
    class MockAsset:
        def __init__(self):
            self.name = "update_wpc.json"
            self.browser_download_url = "https://example.com/update_wpc.json"
            self.download_count = 3

    class MockRelease:
        def __init__(self, body):
            self.tag_name = "wpc-9.9.9"
            self.body = body
            self.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
            self.published_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def get_assets(self):
            return [MockAsset()]

    class MockRepository:
        def __init__(self, body):
            self._body = body

        def get_releases(self):
            return [MockRelease(self._body)]

    bodies = [
        (
            "## **Versions**\n"
            "**Vector**: `1.3.11`\n"
            "**WPC**: `0.0.0-beta-7`\n"
            "<!-- END VERSIONS SECTION -->\n"
        ),
        (
            "Versions\n"
            "--------\n"
            "**Vector**: `1.3.11`\n"
            "**WPC**: `0.0.0-beta-8`\n"
            "<!-- END VERSIONS SECTION -->\n"
        ),
    ]

    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setattr(
        generate, "fetch_update_file", lambda _: ({"ok": True}, "abc", "sig")
    )

    for index, body in enumerate(bodies):
        out_dir = tmp_path / str(index)
        monkeypatch.setattr(
            generate,
            "Github",
            lambda token, release_body=body: type(
                "MockGithub",
                (),
                {"get_repo": lambda self, _: MockRepository(release_body)},
            )(),
        )
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "generate.py",
                "--owner",
                "warped-pinball",
                "--repo",
                "vector",
                "--out-dir",
                str(out_dir),
            ],
        )
        generate.main()

        beta_path = out_dir / "vector" / "wpc" / "beta.json"
        with beta_path.open() as beta_file:
            beta_releases = json.load(beta_file)
        assert len(beta_releases) == 1
        assert beta_releases[0]["version"].startswith("0.0.0-beta-")


VERSION_ROWS = (
    "**Vector**: `1.3.11-dev83`\n"
    "**Sys11**: `1.0.0-dev83`\n"
    "**WPC**: `0.0.0-dev83`\n"
    "<!-- END VERSIONS SECTION -->\n"
)


@pytest.mark.parametrize(
    "heading",
    [
        "## Versions\n",
        "   ## Versions\n",
        "## **Versions**\n",
        "## Versions ##\n",
        "Versions\n--------\n",
    ],
)
def test_strip_release_note_versions_removes_the_section(heading):
    body = "Some notes\n" + heading + VERSION_ROWS + "More text"

    stripped = generate.strip_release_note_versions(body)

    assert stripped == "Some notes\nMore text"


def test_strip_release_note_versions_supports_crlf():
    body = "Some notes\r\n## Versions\r\n" + VERSION_ROWS.replace("\n", "\r\n") + "More text"

    assert generate.strip_release_note_versions(body) == "Some notes\r\nMore text"


def test_strip_release_note_versions_leaves_other_notes_alone():
    assert generate.strip_release_note_versions("") == ""
    assert generate.strip_release_note_versions(None) == ""
    body = "## What's Changed\n- A thing\n"
    assert generate.strip_release_note_versions(body) == body
    # A heading with no end marker is not the generated section.
    unfinished = "## Versions\n**Vector**: `1.0.0`\n## What's Changed\n- A thing\n"
    assert generate.strip_release_note_versions(unfinished) == unfinished


def test_release_notes_to_html_has_no_versions_section():
    md = "## Versions\n" + VERSION_ROWS + "## What's Changed\n- A thing"

    html = generate.release_notes_to_html(generate.strip_release_note_versions(md))

    assert "Versions" not in html
    assert "1.3.11-dev83" not in html
    assert "A thing" in html


def test_release_notes_to_html_sanitizes_and_strips_images():
    md = "Hello! ![img](http://example.com/a.png) <script>alert('x')</script>"
    html = generate.release_notes_to_html(md)
    assert "<img" not in html
    assert "script" not in html
    assert "Hello" in html


def test_release_notes_to_html_converts_newlines_to_br():
    md = "Line 1\nLine 2"
    html = generate.release_notes_to_html(md)
    assert "<br" in html



def test_build_latest_release_data_uses_tag():
    entry = {
        "version": "0.0.2-beta493",
        "tag": "1.3.11-beta493",
        "url": "https://github.com/warped-pinball/vector/releases/download/1.3.11-beta493/update_wpc.json",
        "notes": "notes",
        "published_at": "2025-07-18T20:12:57+00:00",
    }

    result = generate.build_latest_release_data("warped-pinball", "vector", entry)
    assert result["release_page"].endswith("/releases/tag/1.3.11-beta493")
    assert result["version"] == entry["version"]


def test_short_notes_reach_a_board_unchanged():
    html = generate.release_notes_to_html("## Highlights\n\nA new web page.")
    assert generate.notes_for_boards(html, "https://example.com/release") == html


def test_long_notes_are_cut_between_blocks_and_link_to_the_rest():
    md = "First.\n\n- one\n- two\n\n## Long list\n\n" + "\n".join(f"- change {i}" for i in range(200))
    html = generate.release_notes_to_html(md)
    assert generate.notes_for_boards(html, "https://example.com/release") == (
        "<p>First.</p>\n<ul>\n<li>one</li>\n<li>two</li>\n</ul>\n"
        '<p><a href="https://example.com/release">Read the full release notes</a></p>'
    )


def test_notes_are_not_cut_inside_a_spaced_out_list():
    html = generate.release_notes_to_html("First.\n\n" + "\n\n".join(f"- change {i}" for i in range(200)))
    assert generate.notes_for_boards(html, "https://example.com/release").startswith("<p>First.</p>\n<p><a ")


def test_notes_do_not_end_on_a_line_that_introduces_a_list():
    html = generate.release_notes_to_html("First.\n\n## More\n\nNow also:\n\n" + "\n".join(f"- change {i}" for i in range(200)))
    assert generate.notes_for_boards(html, "https://example.com/release").startswith("<p>First.</p>\n<p><a ")


def test_the_file_a_board_reads_stays_small_however_long_the_notes_are(monkeypatch, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    monkeypatch.setenv(generate.SIGNING_KEY_ENV, pem)
    release = FakeRelease("1.0.0", 1)
    release.body += "\n\n" + "\n\n".join(f"Change {i} is described here." for i in range(500))
    run_generator(monkeypatch, tmp_path, [release])

    folder = tmp_path / "vector" / "sys11"
    for name in ("latest.json", "latest-v2.json"):
        assert (folder / name).stat().st_size < 4500
    assert "Change 499" in read_outputs(tmp_path)["vector/sys11/all.json"][0]["notes"]


def test_build_file_entry():
    file_entry = generate.build_file_entry(
        "sys11",
        "1.0.0",
        "prod",
        "https://example.com/update.json",
        "deadbeef",
        "c2ln",
        "cafef00d",
    )

    assert "download_count" not in file_entry
    assert file_entry["sha256"] == "deadbeef"
    assert file_entry["signature"] == "c2ln"
    assert file_entry["metadata_sha256"] == "cafef00d"


def test_calculate_json_hash_unique():
    first = {"x": 1}
    second = {"x": 2}
    assert generate.calculate_json_hash(first) != generate.calculate_json_hash(second)


def test_parse_update_file_crlf():
    content, _ = make_update_file({"foo": "bar"}, newline=b"\r\n")
    metadata, _, _ = generate.parse_update_file(content)
    assert metadata == {"foo": "bar"}


def test_parse_release_versions_whitespace():
    body = (
        "Intro text\r\n"
        "##   VERSIONS   \r\n"
        "**Vector** :   `2.0`\r\n"
        "<!-- END VERSIONS SECTION -->\r\n"
    )
    assert generate.parse_release_versions(body) == {"vector": "2.0"}


class FakeAsset:
    def __init__(self, tag, name="update.json", download_count=1):
        self.name = name
        self.browser_download_url = (
            f"https://github.com/warped-pinball/vector/releases/download/{tag}/{name}"
        )
        self.download_count = download_count


class FakeRelease:
    def __init__(self, tag, day):
        self.tag_name = tag
        self.body = f"Notes for {tag}"
        self.created_at = datetime(2026, 1, day, tzinfo=timezone.utc)
        self.published_at = self.created_at

    def get_assets(self):
        return [FakeAsset(self.tag_name)]


def run_generator(monkeypatch, out_dir, releases, *extra_args):
    """Run main() against ``releases`` and return the URLs it downloaded.

    The update files here are stand-ins with made up checksums, so mirroring
    the latest one is switched off by serving it as a 404; see mirror_sync.
    """

    fetched = []

    class NotFound:
        def __init__(self, url, **kwargs):
            self.content = None
            self.status_code = 404

    monkeypatch.setattr(generate.requests, "get", NotFound)

    def fake_fetch(url):
        fetched.append(url)
        tag = generate.tag_from_asset_url(url)
        return {"version": tag}, f"sha-{tag}", f"sig-{tag}"

    # GitHub lists releases newest first
    newest_first = sorted(releases, key=lambda r: r.created_at, reverse=True)
    repository = type("Repo", (), {"get_releases": lambda self: newest_first})()
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setattr(generate, "fetch_update_file", fake_fetch)
    monkeypatch.setattr(
        generate,
        "Github",
        lambda token: type("Gh", (), {"get_repo": lambda self, _: repository})(),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["generate.py", "--owner", "warped-pinball", "--repo", "vector"]
        + ["--out-dir", str(out_dir), *extra_args],
    )
    generate.main()
    return [generate.tag_from_asset_url(url) for url in fetched]


def read_outputs(out_dir):
    # mirrored update files are not single JSON documents, so leave them out
    return {
        path.relative_to(out_dir).as_posix(): json.loads(path.read_text())
        for path in sorted(out_dir.rglob("*.json"))
        if "updates" not in path.relative_to(out_dir).parts
    }


def mirror_sync(monkeypatch, out_dir, tags, extra=None):
    """Sync ``tags`` with update files whose checksums are real, and ``extra`` files served by URL."""

    releases = [FakeRelease(tag, day) for day, tag in enumerate(tags, start=1)]
    by_url = {
        FakeAsset(tag).browser_download_url: make_update_file({"version": tag})[0]
        for tag in tags
    }
    by_url.update(extra or {})
    fetched = []

    class Response:
        def __init__(self, url, **kwargs):
            fetched.append(url)
            self.content = by_url.get(url)
            self.status_code = 200 if url in by_url else 404

    newest_first = sorted(releases, key=lambda r: r.created_at, reverse=True)
    repository = type("Repo", (), {"get_releases": lambda self: newest_first})()
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setattr(generate.requests, "get", Response)
    monkeypatch.setattr(
        generate,
        "Github",
        lambda token: type("Gh", (), {"get_repo": lambda self, _: repository})(),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["generate.py", "--owner", "warped-pinball", "--repo", "vector"]
        + ["--out-dir", str(out_dir)],
    )
    generate.main()
    return by_url, fetched


def test_latest_update_file_is_mirrored_and_served_over_http(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    by_url, _ = mirror_sync(monkeypatch, tmp_path, ["1.0.0"])

    mirrored = tmp_path / "vector" / "sys11" / "updates" / "1.0.0" / "update.json"
    github_url = FakeAsset("1.0.0").browser_download_url
    # byte for byte, or the board's checksum would not match
    assert mirrored.read_bytes() == by_url[github_url]

    outputs = read_outputs(tmp_path)
    assert outputs["vector/sys11/latest.json"]["url"] == (
        "http://software.warpedpinball.com/vector/sys11/updates/1.0.0/update.json"
    )
    # the release history still points at GitHub, the sync reads tags from it
    assert outputs["vector/sys11/all.json"][0]["url"] == github_url
    assert outputs["builds.json"][0]["url"] == github_url


def test_only_the_latest_update_file_is_kept(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    mirror_sync(monkeypatch, tmp_path, ["1.0.0", "1.1.0"])

    updates = tmp_path / "vector" / "sys11" / "updates"
    assert [p.name for p in updates.iterdir()] == ["1.1.0"]
    latest = read_outputs(tmp_path)["vector/sys11/latest.json"]
    assert latest["url"].endswith("/updates/1.1.0/update.json")


def test_an_unchanged_mirror_is_not_downloaded_again(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    _, fetched = mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    # only the compressed update, which this release does not have, is looked for again
    assert [url.rsplit("/", 1)[1] for url in fetched] == ["update.bin"]


def with_compressed_update(monkeypatch, by_url, tag):
    """Serve a compressed update beside ``tag``'s update file."""

    url = FakeAsset(tag).browser_download_url[: -len(".json")] + ".bin"
    extra = {url: make_update_file({"update_file_format": "2.0"}, files=(b"\x78\x9c packed",))[0]}
    fetched = []

    class Response:
        def __init__(self, url, **kwargs):
            fetched.append(url)
            self.content = {**by_url, **extra}.get(url)
            self.status_code = 200 if self.content is not None else 404

    monkeypatch.setattr(generate.requests, "get", Response)
    return extra, url, fetched


def test_latest_v2_json_names_the_mirrored_compressed_update(monkeypatch, tmp_path):
    """latest.json is untouched; latest-v2.json is the same record with the .bin in ``url``."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    monkeypatch.setenv(generate.SIGNING_KEY_ENV, pem)
    content = make_update_file({"update_file_format": "2.0"}, files=(b"\x78\x9c packed",))[0]
    url = FakeAsset("1.0.0", "update.bin").browser_download_url
    monkeypatch.setattr(FakeRelease, "get_assets", lambda self: [FakeAsset(self.tag_name), FakeAsset(self.tag_name, "update.bin")])
    _, fetched = mirror_sync(monkeypatch, tmp_path, ["1.0.0"], extra={url: content})

    folder = tmp_path / "vector" / "sys11" / "updates" / "1.0.0"
    assert (folder / "update.bin").read_bytes() == content
    outputs = read_outputs(tmp_path)
    latest, v2 = outputs["vector/sys11/latest.json"], outputs["vector/sys11/latest-v2.json"]
    assert latest["url"].endswith("/updates/1.0.0/update.json")
    assert "v2" not in latest and "bin" not in latest
    assert v2["url"] == "http://software.warpedpinball.com/vector/sys11/updates/1.0.0/update.bin"
    assert (v2["sha256"], v2["signature"]) == (generate.own_checksum(content), "sig")
    # the rest is latest.json's, and the signed record is all a board trusts
    assert {k: v2[k] for k in ("version", "release_page", "notes", "published_at")} == {k: latest[k] for k in ("version", "release_page", "notes", "published_at")}
    signed = json.loads(v2["signed"]["payload"])
    assert (signed["product"], signed["url"], signed["sha256"]) == ("sys11", v2["url"], v2["sha256"])

    # and a good copy is kept, not downloaded again
    fetched.clear()
    generate.main()
    assert fetched == []
    assert (folder / "update.bin").exists()


def test_every_list_has_a_twin_for_the_compressed_update(monkeypatch, tmp_path):
    """all.json and its siblings are untouched; each ``-v2`` twin lists the same release with the ``.bin``."""
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    content = make_update_file({"update_file_format": "2.0"}, files=(b"\x78\x9c packed",))[0]
    url = FakeAsset("1.0.0", "update.bin").browser_download_url
    monkeypatch.setattr(FakeRelease, "get_assets", lambda self: [FakeAsset(self.tag_name), FakeAsset(self.tag_name, "update.bin")])
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"], extra={url: content})

    outputs = read_outputs(tmp_path)
    entry, twin = outputs["vector/sys11/all.json"][0], outputs["vector/sys11/all-v2.json"][0]
    assert entry["url"].endswith("/1.0.0/update.json") and "v2" not in entry
    assert twin == {**entry, "url": url, "sha256": generate.own_checksum(content), "signature": "sig"}
    assert outputs["vector/sys11/prod.json"] == [entry] and outputs["vector/sys11/prod-v2.json"] == [twin]
    assert outputs["vector/sys11/beta-v2.json"] == outputs["vector/sys11/dev-v2.json"] == []


def test_the_twin_lists_survive_a_later_sync(monkeypatch, tmp_path):
    """A sync that finds nothing new rebuilds every file from what is on disk, compressed updates included."""
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    content = make_update_file({"update_file_format": "2.0"}, files=(b"\x78\x9c packed",))[0]
    url = FakeAsset("1.0.0", "update.bin").browser_download_url
    monkeypatch.setattr(FakeRelease, "get_assets", lambda self: [FakeAsset(self.tag_name), FakeAsset(self.tag_name, "update.bin")])
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"], extra={url: content})
    first = read_outputs(tmp_path)

    state = generate.load_existing_state(str(tmp_path))
    generate.write_outputs(state, str(tmp_path), "warped-pinball", "vector")

    assert read_outputs(tmp_path) == first


def test_a_release_without_a_compressed_update_is_in_no_twin_list(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"])

    outputs = read_outputs(tmp_path)
    assert "v2" not in outputs["vector/sys11/all.json"][0]
    assert outputs["vector/sys11/all-v2.json"] == []
    # boards that read it install the usual file too, so it is never missing
    assert outputs["vector/sys11/latest-v2.json"] == outputs["vector/sys11/latest.json"]


def test_a_damaged_compressed_update_is_not_mirrored(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    by_url, _ = mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    extra, url, _ = with_compressed_update(monkeypatch, by_url, "1.0.0")
    extra[url] = extra[url].replace(b"packed", b"broken")
    generate.main()

    folder = tmp_path / "vector" / "sys11" / "updates" / "1.0.0"
    assert not (folder / "update.bin").exists()
    assert (folder / "update.json").exists()


def test_latest_json_keeps_the_github_url_when_the_mirror_fails(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    # run_generator serves no update files, so the mirror download is a 404
    run_generator(monkeypatch, tmp_path, [FakeRelease("1.0.0", 1)])

    assert not (tmp_path / "vector" / "sys11" / "updates").exists()
    latest = read_outputs(tmp_path)["vector/sys11/latest.json"]
    assert latest["url"] == FakeAsset("1.0.0").browser_download_url


def test_a_network_failure_while_mirroring_does_not_stop_the_sync(
    monkeypatch, tmp_path
):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    # lose the copy, then lose the network: the sync has to fetch it again
    shutil.rmtree(tmp_path / "vector" / "sys11" / "updates")

    def unreachable(url, **kwargs):
        raise generate.requests.ConnectionError("connection reset")

    monkeypatch.setattr(generate.requests, "get", unreachable)
    generate.main()

    assert not (tmp_path / "vector" / "sys11" / "updates").exists()
    latest = read_outputs(tmp_path)["vector/sys11/latest.json"]
    assert latest["url"] == FakeAsset("1.0.0").browser_download_url


def test_the_signed_record_names_the_mirrored_url(monkeypatch, tmp_path):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    monkeypatch.setenv(generate.SIGNING_KEY_ENV, pem)

    mirror_sync(monkeypatch, tmp_path, ["1.0.0"])
    latest = read_outputs(tmp_path)["vector/sys11/latest.json"]

    signed = latest["signed"]
    # raises if the payload is not what the key signed
    key.public_key().verify(
        base64.b64decode(signed["signature"]),
        signed["payload"].encode(),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    mirrored_url = (
        "http://software.warpedpinball.com/vector/sys11/updates/1.0.0/update.json"
    )
    # current boards only trust the payload, so the URL has to be in there too
    assert json.loads(signed["payload"])["url"] == mirrored_url
    assert latest["url"] == mirrored_url


def test_a_tampered_update_file_is_not_mirrored(tmp_path):
    content, sha256 = make_update_file({"version": "1.0.0"})
    assert generate.update_file_matches(content, sha256)
    assert not generate.update_file_matches(content.replace(b"one", b"two"), sha256)
    assert not generate.update_file_matches(content, "0" * 64)
    assert not generate.update_file_matches(content, None)


def test_sync_only_fetches_releases_newer_than_the_site(monkeypatch, tmp_path):
    first = [FakeRelease("1.0.0", 1), FakeRelease("1.1.0-beta2", 2)]
    later = first + [FakeRelease("1.2.0-dev3", 3), FakeRelease("1.2.0", 4)]

    assert run_generator(monkeypatch, tmp_path / "site", first) == [
        "1.0.0",
        "1.1.0-beta2",
    ]
    assert run_generator(monkeypatch, tmp_path / "site", later) == [
        "1.2.0-dev3",
        "1.2.0",
    ]
    assert run_generator(monkeypatch, tmp_path / "site", later) == []

    run_generator(monkeypatch, tmp_path / "scratch", later)
    assert read_outputs(tmp_path / "site") == read_outputs(tmp_path / "scratch")

    latest = read_outputs(tmp_path / "site")["vector/sys11/latest.json"]
    assert latest["version"] == "1.2.0"
    assert latest["sha256"] == "sha-1.2.0"
    assert latest["signature"] == "sig-1.2.0"


def test_full_flag_refetches_every_release(monkeypatch, tmp_path):
    releases = [FakeRelease("1.0.0", 1), FakeRelease("1.1.0", 2)]
    run_generator(monkeypatch, tmp_path, releases)
    assert run_generator(monkeypatch, tmp_path, releases, "--full") == [
        "1.0.0",
        "1.1.0",
    ]


def test_full_rebuild_drops_deleted_releases(monkeypatch, tmp_path):
    run_generator(monkeypatch, tmp_path, [FakeRelease("1.0.0", 1)])
    run_generator(monkeypatch, tmp_path, [FakeRelease("1.1.0", 2)], "--full")
    builds = read_outputs(tmp_path)["builds.json"]
    assert [entry["version"] for entry in builds] == ["1.1.0"]


def test_builds_json_from_older_generator_triggers_full_rebuild(
    monkeypatch, tmp_path
):
    releases = [FakeRelease("1.0.0", 1), FakeRelease("1.1.0", 2)]
    run_generator(monkeypatch, tmp_path, releases)

    builds_path = tmp_path / "builds.json"
    builds = json.loads(builds_path.read_text())
    for entry in builds:
        del entry["metadata_sha256"]
    builds_path.write_text(json.dumps(builds))

    assert run_generator(monkeypatch, tmp_path, releases) == ["1.0.0", "1.1.0"]


def test_incremental_sync_skips_production_build_identical_to_previous(
    monkeypatch, tmp_path
):
    releases = [FakeRelease("1.0.0", 1)]
    run_generator(monkeypatch, tmp_path, releases)

    # same metadata line as 1.0.0, so the same build republished
    def fake_fetch(url):
        return {"version": "1.0.0"}, "sha-same", "sig-same"

    repeat = FakeRelease("1.0.1", 2)
    repository = type("Repo", (), {"get_releases": lambda self: [repeat]})()
    monkeypatch.setattr(generate, "fetch_update_file", fake_fetch)
    monkeypatch.setattr(
        generate,
        "Github",
        lambda token: type("Gh", (), {"get_repo": lambda self, _: repository})(),
    )
    generate.main()

    outputs = read_outputs(tmp_path)
    assert [r["version"] for r in outputs["vector/sys11/prod.json"]] == ["1.0.0"]
    assert len(outputs["builds.json"]) == 2


def test_latest_json_is_signed_when_a_key_is_set(monkeypatch, tmp_path):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    monkeypatch.setenv(generate.SIGNING_KEY_ENV, pem)

    run_generator(monkeypatch, tmp_path, [FakeRelease("1.0.0", 1)])
    latest = read_outputs(tmp_path)["vector/sys11/latest.json"]

    signed = latest["signed"]
    key.public_key().verify(
        base64.b64decode(signed["signature"]),
        signed["payload"].encode(),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    payload = json.loads(signed["payload"])
    assert payload["product"] == "sys11"
    assert {k: v for k, v in latest.items() if k != "signed"} == {
        k: v for k, v in payload.items() if k != "product"
    }


def test_latest_json_is_unsigned_without_a_key(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    run_generator(monkeypatch, tmp_path, [FakeRelease("1.0.0", 1)])
    assert "signed" not in read_outputs(tmp_path)["vector/sys11/latest.json"]


def test_the_newest_betas_are_mirrored_over_http(monkeypatch, tmp_path):
    monkeypatch.delenv(generate.SIGNING_KEY_ENV, raising=False)
    monkeypatch.setattr(generate, "MIRRORED_BETAS", 2)
    monkeypatch.setattr(FakeRelease, "get_assets", lambda self: [FakeAsset(self.tag_name), FakeAsset(self.tag_name, "update.bin")])
    content = make_update_file({"update_file_format": "2.0"}, files=(b"\x78\x9c packed",))[0]
    site = "http://software.warpedpinball.com/vector/sys11/updates"

    def github(tag, name="update.bin"):
        return FakeAsset(tag, name).browser_download_url

    def sync(tags):
        _, fetched = mirror_sync(monkeypatch, tmp_path, tags, extra={github(tag): content for tag in tags})
        return read_outputs(tmp_path), fetched

    tags = ["1.0.0", "1.0.1-beta1", "1.0.1-beta2", "1.0.1-beta3"]
    outputs, _ = sync(tags)
    expected = {
        github("1.0.0", "update.json"): f"{site}/1.0.0/update.json",
        github("1.0.0"): f"{site}/1.0.0/update.bin",
        github("1.0.1-beta2"): f"{site}/1.0.1-beta2/update.bin",
        github("1.0.1-beta3"): f"{site}/1.0.1-beta3/update.bin",
    }
    assert outputs["vector/sys11/mirrored.json"] == expected
    updates = tmp_path / "vector" / "sys11" / "updates"
    assert (updates / "1.0.1-beta3" / "update.bin").read_bytes() == content
    # the lists keep the GitHub links
    assert [e["url"] for e in outputs["vector/sys11/beta-v2.json"]] == [github(tag) for tag in tags[1:]]

    # nothing new: nothing is downloaded again
    outputs, fetched = sync(tags)
    assert outputs["vector/sys11/mirrored.json"] == expected
    assert fetched == []

    # a newer beta takes the place of the oldest one
    sync(tags + ["1.0.1-beta4"])
    assert {p.name for p in updates.iterdir()} == {"1.0.0", "1.0.1-beta3", "1.0.1-beta4"}


def test_a_beta_that_cannot_be_mirrored_keeps_its_github_link(monkeypatch, tmp_path):
    entry = {"tag": "1.0.1-beta1", "url": FakeAsset("1.0.1-beta1").browser_download_url, "published_at": "2026-01-01", "v2": {"url": "https://github.com/x/update.bin", "sha256": "0" * 64, "signature": "sig"}}
    content = make_update_file({"update_file_format": "2.0"})[0]

    class Response:
        status_code = 200

        def __init__(self, url, **kwargs):
            self.content = content

    monkeypatch.setattr(generate.requests, "get", Response)
    assert generate.mirror_beta_updates(str(tmp_path), "sys11", [entry]) == {}
    assert not (tmp_path / "vector").exists()
