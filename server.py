"""The production entry point: the website and the API on one address.

In development, Vite serves the site and forwards /api/... to Flask (see
web/vite.config.ts). In production there is no Vite, so this file plays the
same role:

    /api/...    -> the Flask API in app.py (with the /api stripped off)
    everything  -> the built site in web/dist

Because the browser only ever talks to one origin, there is still no CORS to
configure. app.py itself is unchanged and its tests don't know this file
exists.

Build the site first, then run with a real WSGI server (not app.run):
    cd web && npm run build && cd ..
    gunicorn server:application
"""

from pathlib import Path

from flask import Flask, send_from_directory
from werkzeug.middleware.dispatcher import DispatcherMiddleware

import app as api

# Under gunicorn there is no __main__, so set logging up here.
api.configureLogging()

SITE_DIR = Path(__file__).parent / "web" / "dist"

site = Flask(__name__, static_folder=None)


@site.get("/", defaults={"path": ""})
@site.get("/<path:path>")
def serveSite(path):
    # A real file (the JavaScript bundle, the favicon) is sent as-is. Any
    # other path, such as /notes/<id>, is a page inside the React app, so it
    # gets index.html and the app works out which screen to show.
    if path and (SITE_DIR / path).is_file():
        return send_from_directory(SITE_DIR, path)
    return send_from_directory(SITE_DIR, "index.html")


# DispatcherMiddleware strips the "/api" prefix before handing the request to
# the API, exactly like the Vite proxy's rewrite does in development.
application = DispatcherMiddleware(site, {"/api": api.app})
