"""Static acceptance checks for the Android client wiring."""
import ast
from pathlib import Path

source = Path("android/main.py").read_text(encoding="utf-8")
tree = ast.parse(source)
methods = {
    node.name for cls in tree.body if isinstance(cls, ast.ClassDef)
    for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}
required = {
    "build", "test_connection", "connection_success", "start_scan",
    "scan_success", "refresh_status", "status_success", "get_results",
    "results_success", "run_hotlist_selection", "hotlist_success",
    "hotlist_error", "run_background", "request_api",
}
missing = required - methods
assert not missing, f"Android callbacks missing: {sorted(missing)}"
assert "Clock.schedule_once(lambda dt: self.test_connection(None), 0.5)" in source
assert "SERVER_URL.rstrip(\"/\")" in source
assert "self.hotlist_error" in source
assert "self.poll_scan_status" in source
assert "TextInput" not in source and "url_input" not in source
assert "JsonStore" not in source and "save_connection_settings" not in source
config = Path("android/server_config.py").read_text(encoding="utf-8")
assert 'APP_VERSION = "6.2.0"' in config
assert "https://" in config and "REQUEST_TIMEOUT = 180" in config
spec = Path("android/buildozer.spec").read_text(encoding="utf-8")
assert "version = 6.2.0" in spec
assert "%(source.dir)s/assets/app_icon.png" in spec
print("ANDROID_CLIENT_ACCEPTANCE_PASS auto_connect=ok callbacks=ok hotlist_error=ok scan_polling=ok fixed_server=ok launcher_icon_path=ok")
