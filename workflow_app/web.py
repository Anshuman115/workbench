from pathlib import Path

from flask import abort, g, render_template, send_file

from .preferences import read as read_appearance


def register(app):
    static = Path(__file__).parent / "static"

    @app.get("/")
    def index():
        appearance = read_appearance()
        return render_template("app.html" if g.auth else "login.html", **appearance)

    @app.get("/static/<name>")
    def static_file(name):
        if name not in ("style.css", "login.js", "app.js", "favicon.svg", "ibm-plex-sans-latin-400-normal.woff2", "ibm-plex-sans-latin-600-normal.woff2"):
            abort(404)
        return send_file(static / name, conditional=False)

    @app.get("/favicon.ico")
    def favicon():
        return send_file(static / "favicon.ico", mimetype="image/vnd.microsoft.icon", conditional=False)
