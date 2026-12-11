"""Application factory."""
from flask import Flask, jsonify, render_template

from .cache import cache
from .config import Config
from .db import close_db, init_db
from .routes.common import ApiError


def create_app(overrides=None):
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)

    init_db(app.config["DATABASE"], app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"],
            seed_demo=app.config.get("SEED_DEMO", True))
    app.teardown_appcontext(close_db)
    cache.init_app(app)

    from .tasks import init_celery
    init_celery(app)

    from .routes import admin, auth_routes, examiner, exports, student
    for module in (auth_routes, admin, examiner, student, exports):
        app.register_blueprint(module.bp)

    @app.errorhandler(ApiError)
    def api_error(e):
        return jsonify(error=e.message), e.status

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", cache=cache.backend)

    # The ONLY Jinja2 template: it loads Vue + Bootstrap from CDN.
    # Every screen after this is rendered by Vue.
    @app.get("/")
    def index():
        return render_template("index.html")

    return app
