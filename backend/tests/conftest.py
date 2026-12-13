import os
import tempfile

os.environ["CONFIG_DIR"] = tempfile.mkdtemp()
os.environ["DISABLE_WORKER"] = "1"
os.environ["CHAPTARR_URL"] = "http://chaptarr"
os.environ["CHAPTARR_API_KEY"] = "k"
os.environ["CWA_URL"] = "http://cwa"
os.environ["SECRET_KEY"] = "test"
