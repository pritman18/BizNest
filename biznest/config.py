from pathlib import Path
import os

APP_NAME = "BizNest"
APP_VERSION = "2.7.3.2"

def data_dir() -> Path:
    # QA/test runs can be isolated from the live database by setting
    # BIZNEST_DATA_DIR to a dedicated directory before launching the app.
    override = os.environ.get("BIZNEST_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    else:
        base = os.environ.get("LOCALAPPDATA")
        path = Path(base) / APP_NAME if base else Path.home() / ".local" / "share" / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

DATABASE_PATH = data_dir() / "biznest.db"
