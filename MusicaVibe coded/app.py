"""
MUSICA / Musicavibe - Official Website Flask Server
Presents MUSICA, its features, FAQ, About story, and the official Windows Download page.
Music transcription now runs locally inside the standalone MUSICA Windows Desktop App.
"""

import hashlib
import json
import os
from flask import Flask, redirect, render_template, send_file, url_for, abort

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RELEASE_CONFIG_PATH = os.path.join(BASE_DIR, "release_config.json")


def _format_size(num_bytes):
    if not num_bytes or num_bytes <= 0:
        return "Not yet built"
    mb = num_bytes / (1024.0 * 1024.0)
    return f"{mb:.1f} MB ({num_bytes:,} bytes)"


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_release_info():
    """Load release metadata and check whether a genuine Windows installer exists."""
    cfg = {
        "app_name": "MUSICA",
        "current_version": "2.0.1",
        "release_tag": "v2.0.1",
        "release_date": "2026-12-04",
        "platform": "Windows 10 & Windows 11 (64-bit)",
        "installer_filename": "MUSICA-Setup.exe",
        "use_github_release": True,
        "github_release_url": "https://github.com/MohiCodeTech/Projects/releases/tag/v2.0.1",
        "local_installer_paths": ["releases/MUSICA-Setup.exe"],
        "portable_zip_paths": ["releases/MUSICA-Portable-Win64.zip"],
        "releases": [],
    }
    if os.path.exists(RELEASE_CONFIG_PATH):
        try:
            with open(RELEASE_CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass

    found_installer = None
    for rel_path in cfg.get("local_installer_paths", []):
        abs_p = os.path.join(BASE_DIR, rel_path)
        if os.path.isfile(abs_p) and os.path.getsize(abs_p) > 0:
            found_installer = abs_p
            break

    found_portable = None
    for rel_path in cfg.get("portable_zip_paths", []):
        abs_p = os.path.join(BASE_DIR, rel_path)
        if os.path.isfile(abs_p) and os.path.getsize(abs_p) > 0:
            found_portable = abs_p
            break

    installer_size_bytes = os.path.getsize(found_installer) if found_installer else 0
    installer_sha256 = _file_sha256(found_installer) if found_installer else None
    use_github = bool(cfg.get("use_github_release") and cfg.get("github_release_url"))

    if use_github:
        download_url = cfg["github_release_url"]
        download_available = True
        download_source = "GitHub Releases"
    elif found_installer:
        download_url = url_for("download_windows_installer")
        download_available = True
        download_source = "Direct Installer Package"
    else:
        download_url = None
        download_available = False
        download_source = "Not Published"

    cfg["download_available"] = download_available
    cfg["download_url"] = download_url
    cfg["download_source"] = download_source
    cfg["local_installer_path"] = found_installer
    cfg["installer_size_display"] = _format_size(installer_size_bytes)
    cfg["installer_sha256"] = installer_sha256
    cfg["portable_available"] = bool(found_portable)
    cfg["portable_path"] = found_portable
    cfg["portable_size_display"] = _format_size(os.path.getsize(found_portable)) if found_portable else None
    return cfg


@app.route("/")
@app.route("/index.html")
def index():
    release = load_release_info()
    return render_template("index.html", release=release)


@app.route("/download")
@app.route("/download.html")
def download():
    release = load_release_info()
    return render_template("download.html", release=release)


@app.route("/download/windows/MUSICA-Setup.exe")
def download_windows_installer():
    release = load_release_info()
    installer_path = release.get("local_installer_path")
    if not installer_path or not os.path.isfile(installer_path):
        abort(404, description="MUSICA-Setup.exe has not been built or published yet.")
    return send_file(
        installer_path,
        as_attachment=True,
        download_name=release.get("installer_filename", "MUSICA-Setup.exe"),
        mimetype="application/vnd.microsoft.portable-executable",
    )


@app.route("/download/windows/MUSICA-Portable-Win64.zip")
def download_windows_portable():
    release = load_release_info()
    portable_path = release.get("portable_path")
    if not portable_path or not os.path.isfile(portable_path):
        abort(404, description="Portable package is not available.")
    return send_file(
        portable_path,
        as_attachment=True,
        download_name="MUSICA-Portable-Win64.zip",
        mimetype="application/zip",
    )


@app.route("/transcribe")
@app.route("/transcribe.html")
def transcribe_redirect():
    """Redirect legacy web transcription links to the official Windows Download page."""
    return redirect(url_for("download"))


@app.route("/faq")
@app.route("/faq.html")
def faq():
    release = load_release_info()
    return render_template("faq.html", release=release)


@app.route("/about")
@app.route("/about.html")
def about():
    release = load_release_info()
    return render_template("about.html", release=release)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "False").lower() in ("true", "1")
    print("=" * 60)
    print(f"  MUSICA Official Website Running on http://127.0.0.1:{port}")
    print("=" * 60)
    app.run(host="127.0.0.1", port=port, debug=debug)
