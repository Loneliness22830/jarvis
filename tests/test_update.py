import hashlib, io, json
import pytest
from jarvis import updater


def test_repo_and_versions():
    for t in ("ivan/jarvis", "https://github.com/ivan/jarvis", "github.com/ivan/jarvis.git", "https://github.com/ivan/jarvis/releases"):
        assert updater.parse_repo(t) == "ivan/jarvis"
    assert updater.parse_repo("просто текст") == "" and updater.parse_repo("https://evil.com/a/b") in ("",)
    k = updater.version_key
    assert k("v1.10.0") > k("1.9.9") > k("1.9") and k("1.2.0") > k("1.2.0-beta")


def release(data, digest=True, tag="v1.1.0"):
    sha = hashlib.sha256(data).hexdigest()
    a = {"name": "Jarvis-Setup-1.1.0.exe", "browser_download_url": "https://x/f.exe", "size": len(data)}
    if digest: a["digest"] = "sha256:" + sha
    return {"tag_name": tag, "body": "нове", "assets": [a]}


def test_download_is_verified(monkeypatch):
    data = b"MZ" + b"x" * 5000
    served = {"exe": data}
    monkeypatch.setattr(updater, "_get", lambda url, accept="": io.BytesIO(json.dumps(release(data)).encode() if "api." in url else served["exe"]))
    info = updater.check("a/b", "1.0.0")
    assert info["version"] == "1.1.0" and updater.check("a/b", "1.1.0") is None
    assert updater.download(info).read_bytes() == data
    served["exe"] = data[:-1] + b"y"
    with pytest.raises(updater.UpdateError): updater.download(info)


def test_release_without_checksum_is_refused(monkeypatch):
    monkeypatch.setattr(updater, "_get", lambda url, accept="": io.BytesIO(json.dumps(release(b"1", digest=False)).encode()))
    with pytest.raises(updater.UpdateError): updater.check("a/b", "1.0.0")
