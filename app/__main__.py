"""Allow running BriefReady 2.0 directly via `python -m app`."""

import uvicorn

from app.config import get_settings

if __name__ == "__main__":
    cfg = get_settings()
    uvicorn.run("app.main:app", host=cfg.app_host, port=cfg.app_port, reload=False)
