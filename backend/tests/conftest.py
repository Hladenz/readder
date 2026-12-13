import os
import tempfile

os.environ["CONFIG_DIR"] = tempfile.mkdtemp()
os.environ["DISABLE_WORKER"] = "1"
os.environ["CHAPTARR_URL"] = "http://chaptarr"
os.environ["CHAPTARR_API_KEY"] = "k"
os.environ["CWA_URL"] = "http://cwa"
os.environ["SECRET_KEY"] = "test"

import pytest


@pytest.fixture(autouse=True)
def _fresh_chaptarr_caches():
    from app.clients import chaptarr
    chaptarr.clear_cache()
    chaptarr._search_cache.clear()
    chaptarr._paused_until.clear()
    chaptarr._known_books.clear()
    yield
