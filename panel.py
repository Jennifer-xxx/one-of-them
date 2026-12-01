"""The backstage panel: http://127.0.0.1:7870 on the show Mac, out of the visitors' view.

Start a visit by hand, end one now (Reachy goes straight to the verdict), cancel
one (no verdict, back to waiting), choose the conversation style for the next
visit, whether the next verdict gives its evidence, or whether faces wake Reachy. Nothing needs it: Reachy runs the show alone. It listens on this Mac only
and refuses pages from anywhere else.
"""
import threading
from pathlib import Path
from urllib.parse import urlparse

PORT = 7870
PAGE = Path(__file__).resolve().with_name("panel.html")
LOCAL = {"127.0.0.1", "localhost", "::1"}


def serve(handler):
    """Serve the panel on its own thread. handler() returns the Sovereign once the app has made it."""
    import uvicorn
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse

    app = FastAPI()

    def guard(request):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        origin = request.headers.get("origin")
        if host not in LOCAL or (origin and urlparse(origin).hostname not in LOCAL):
            raise HTTPException(403, f"Open the panel at http://127.0.0.1:{PORT} on the show Mac.")

    @app.get("/")
    def page(request: Request):
        guard(request)
        return FileResponse(PAGE)

    def ask(request, method, value):
        """Call one of the Sovereign's panel methods; refusals come back as 409."""
        guard(request)
        sovereign = handler()
        if sovereign is None:
            raise HTTPException(503, "Reachy is still starting.")
        try:
            return getattr(sovereign, method)(value)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.get("/status")
    def status(request: Request):
        guard(request)
        sovereign = handler()
        return sovereign.panel_status() if sovereign else {"phase": "starting"}

    @app.post("/style/{name}")
    def style(name: str, request: Request):
        return {"style": ask(request, "panel_style", name)}

    @app.post("/evidence/{state}")
    def evidence(state: str, request: Request):
        return {"evidence": ask(request, "panel_evidence", state)}

    @app.post("/faces/{state}")
    def faces(state: str, request: Request):
        return {"faces": ask(request, "panel_faces", state)}

    @app.post("/{action}")
    def act(action: str, request: Request):
        return {"phase": ask(request, "panel_action", action)}

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="panel").start()
    return f"http://127.0.0.1:{PORT}"
