from datetime import timedelta
from io import BytesIO
import secrets
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, render_template, request, session, send_file
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, HTTPException

from .catalog import Catalog, ROOT
from .documents import Chapters, ChineseChapters
from .errors import GameError, require
from .game_store import GameStore
from .haunt import document_side
from .rule_references import RuleReferences, reference_ids
from .state import uid
from .updates import event_stream
from .guide import OPERATIONS, CONFLICTS, CHECKLIST


def create_app(runtime_dir=None, test_config=None):
    app = Flask(__name__)
    catalog = Catalog()
    store = GameStore(catalog, runtime_dir or ROOT / "data" / "runtime")
    key_path = store.directory / "secret_key.txt"
    if not key_path.exists():
        try:
            with key_path.open("x", encoding="ascii") as stream:
                stream.write(secrets.token_hex(32))
                stream.flush()
                import os
                os.fsync(stream.fileno())
        except FileExistsError:
            pass
    key = key_path.read_text(encoding="ascii").strip()
    if len(key) < 64:
        raise RuntimeError("Cookie 密钥文件无效，请人工检查 secret_key.txt")
    app.config.update(SECRET_KEY=key, PERMANENT_SESSION_LIFETIME=timedelta(days=30),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=False, MAX_CONTENT_LENGTH=64 * 1024)
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False
    chapters = Chapters(catalog)
    chinese_chapters = ChineseChapters(catalog)
    rule_references = RuleReferences(catalog)
    app.extensions.update(game_store=store, catalog=catalog, chapters=chapters, chinese_chapters=chinese_chapters,
                          rule_references=rule_references)

    @app.before_request
    def establish_session():
        if request.path.startswith("/static/"):
            return
        if "player_id" not in session:
            session["player_id"] = uid("p")
            session.permanent = True
        if request.method == "POST":
            # A signed session-derived token allows same-origin clients without storing secrets in state responses.
            from itsdangerous import URLSafeSerializer
            serializer = URLSafeSerializer(app.secret_key, salt="table-csrf")
            try:
                verified = serializer.loads(request.headers.get("X-CSRF-Token", ""))
            except Exception:
                verified = None
            require(verified == session["player_id"], "页面会话已变化，请刷新后重试", 403)
            origin = request.headers.get("Origin")
            if origin:
                require(urlsplit(origin).netloc == request.host, "请求来源不允许", 403)

    def csrf():
        from itsdangerous import URLSafeSerializer
        return URLSafeSerializer(app.secret_key, salt="table-csrf").dumps(session["player_id"])

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.path.startswith("/api/") and request.path != "/api/updates":
            response.headers["Cache-Control"] = "no-store"
            response.headers["Vary"] = "Cookie"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'self'; frame-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'self'"
        return response

    @app.errorhandler(GameError)
    def game_error(error):
        response = {"error": str(error)}
        if error.status == 409:
            response.update(store.snapshot(session.get("player_id")))
        return jsonify(response), error.status

    @app.errorhandler(BadRequest)
    @app.errorhandler(RequestEntityTooLarge)
    def invalid_request(error):
        return jsonify(error="请求内容无效或过大"), error.code

    @app.errorhandler(ValueError)
    @app.errorhandler(TypeError)
    @app.errorhandler(KeyError)
    def invalid_parameters(error):
        app.logger.warning("Invalid action or state field: %s", type(error).__name__)
        return jsonify(error="操作参数无效，请刷新后重新选择"), 400

    @app.errorhandler(Exception)
    def unexpected_error(error):
        # API clients must always receive JSON. A bare HTML/empty 500 surfaces in
        # the browser as "Unexpected end of JSON input" and hides the real cause.
        if isinstance(error, HTTPException):
            if request.path.startswith("/api/"):
                return jsonify(error=error.description or "请求无法处理"), error.code
            return error
        app.logger.exception("Unhandled error while serving %s", request.path)
        if request.path.startswith("/api/"):
            return jsonify(error="服务器处理失败；如果这次操作可能已经保存，请使用页底的重试按钮"), 500
        return "服务器处理失败，请查看主机控制台", 500

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/guide")
    def game_guide():
        return render_template("guide.html", operations=OPERATIONS, conflicts=CONFLICTS, checklist=CHECKLIST)

    @app.get("/api/bootstrap")
    def bootstrap():
        return jsonify(**store.snapshot(session["player_id"]), catalog=catalog.public(), csrf_token=csrf())

    @app.post("/api/join")
    def join():
        body = request.get_json()
        require(isinstance(body, dict), "请求必须是对象")
        if body.get("restore_player_id"):
            session["player_id"] = store.recovery_player(body["restore_player_id"], body.get("recovery_code"))
            return jsonify(**store.snapshot(session["player_id"]), csrf_token=csrf())
        body["type"] = "join"
        response = store.commit(session["player_id"], body)
        return jsonify(**response, csrf_token=csrf())

    @app.post("/api/actions")
    def actions():
        body = request.get_json()
        require(isinstance(body, dict) and body.get("type") != "join", "请使用加入接口")
        return jsonify(store.commit(session["player_id"], body))

    @app.get("/api/updates")
    def updates():
        viewer = session["player_id"]
        token, queue = store.subscribe(viewer)
        response = Response(event_stream(store, token, queue), mimetype="text/event-stream",
                            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
        response.call_on_close(lambda: store.unsubscribe(token))
        return response

    @app.get("/api/haunt/current.pdf")
    def current_chapter():
        # Keep authorization and extraction in one transaction, even if identity changes concurrently.
        with store.lock:
            side = document_side(store.state, session["player_id"])
            definition = catalog.haunts[store.state["haunt"]["number"]]["documents"][side]
            data = chapters.extract(definition["path"], definition["pdf_pages"])
        return send_file(BytesIO(data), mimetype="application/pdf", download_name="current-chapter.pdf", max_age=0)

    def private_chapter_context():
        with store.lock:
            viewer = session["player_id"]
            side = document_side(store.state, viewer)
            number = store.state["haunt"]["number"]
            chapter = chinese_chapters.get(number, side)
            chapter.update(my_identity=store.state["haunt"]["identities"][viewer],
                           shared_survivor=number in (12, 31, 34, 43, 50),
                           hidden_identity=number in (34, 43),
                           conversion_label=store.state["haunt"].get("conversions", {}).get(viewer),
                           player_name=store.state["players"][viewer]["nickname"])
            chapter["references"] = [rule_references.get(key) for key in reference_ids(chapter, chapter["my_identity"])]
            return chapter

    @app.get("/api/haunt/chapter")
    def current_chapter_json():
        # Query parameters never select a chapter, path, or faction.
        return jsonify(private_chapter_context())

    @app.get("/api/haunt/references/<reference_id>.pdf")
    def current_reference_pdf(reference_id):
        with store.lock:
            context = private_chapter_context()
            reference = next((r for r in context["references"] if r["id"] == reference_id), None)
            require(reference is not None, "当前没有获准的引用通则", 403)
            data = chapters.extract("rules/规则书.pdf", reference["pdf_pages"])
        return send_file(BytesIO(data), mimetype="application/pdf", download_name="current-reference.pdf", max_age=0)

    @app.get("/haunt/chapter")
    def current_chapter_zh():
        from flask import make_response
        response = make_response(render_template("chapter.html", chapter=private_chapter_context()))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Vary"] = "Cookie"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response

    @app.get("/api/rules/common")
    def common_rules():
        data = chapters.extract("rules/规则书.pdf", list(range(2, 13)))
        return send_file(BytesIO(data), mimetype="application/pdf", download_name="common-rules.pdf", max_age=0)

    return app
