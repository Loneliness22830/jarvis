import os, sys, tempfile
os.environ["JARVIS_DATA"] = tempfile.mkdtemp(prefix="jarvis-test-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
