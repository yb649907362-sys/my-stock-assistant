"""Runtime smoke test for Android screen construction and button callbacks.
Uses lightweight Kivy test doubles; it does not replace a physical-device test.
"""
import importlib.util
import sys
import types
from pathlib import Path

class Widget:
    def __init__(self, **kwargs):
        self.children = []
        self.bindings = {}
        for key, value in kwargs.items():
            setattr(self, key, value)
    def add_widget(self, widget):
        self.children.append(widget)
    def bind(self, **kwargs):
        self.bindings.update(kwargs)
    def setter(self, name):
        return lambda obj, value: setattr(obj, name, value)

class Button(Widget):
    def click(self):
        callback = self.bindings.get("on_release")
        assert callback is not None, "Button has no on_release callback"
        callback(self)

class Event:
    def cancel(self):
        self.cancelled = True

class FakeClock:
    @staticmethod
    def schedule_once(callback, delay=0):
        return Event()
    @staticmethod
    def schedule_interval(callback, interval):
        return Event()

def module(name, package=False):
    item = types.ModuleType(name)
    if package:
        item.__path__ = []
    sys.modules[name] = item
    return item

kivy = module("kivy", package=True)
app_mod = module("kivy.app")
class App:
    pass
app_mod.App = App
clock_mod = module("kivy.clock")
clock_mod.Clock = FakeClock
metrics_mod = module("kivy.metrics")
metrics_mod.dp = lambda x: x
metrics_mod.sp = lambda x: x
core = module("kivy.core", package=True)
module("kivy.uix", package=True)
window_mod = module("kivy.core.window")
window_mod.Window = types.SimpleNamespace(clearcolor=None)
text_mod = module("kivy.core.text")
labelbase_mod = module("kivy.core.text")
class LabelBase:
    @staticmethod
    def register(**kwargs):
        pass
text_mod.LabelBase = LabelBase
box_mod = module("kivy.uix.boxlayout")
box_mod.BoxLayout = Widget
scroll_mod = module("kivy.uix.scrollview")
scroll_mod.ScrollView = Widget
label_mod = module("kivy.uix.label")
label_mod.Label = Widget
button_mod = module("kivy.uix.button")
button_mod.Button = Button

android_dir = str(Path("android").resolve())
sys.path.insert(0, android_dir)
spec = importlib.util.spec_from_file_location("android_main_smoke", "android/main.py")
loaded = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loaded)

app = loaded.StockAssistantApp()
root = app.build()

def walk(widget):
    yield widget
    for child in getattr(widget, "children", []):
        yield from walk(child)

buttons = [w for w in walk(root) if isinstance(w, Button)]
assert len(buttons) >= 5, f"Expected functional controls, found {len(buttons)}"
assert all("on_release" in b.bindings for b in buttons), "A visible button is not wired"

def fake_request(path, method="GET", data=None, timeout=None):
    if path == "/health":
        return {"status": "ok", "version": "6.2"}
    if path == "/status":
        return {"status": "idle", "progress": 0, "message": "ready"}
    if path == "/scan":
        return {"success": True, "status": "running"}
    if path.startswith("/results"):
        return {"status": "success", "results": [
            {"名称": "测试股票", "代码": "sh.600000", "综合评分": 88, "评级": "A", "收盘价": 10}
        ]}
    if path.startswith("/hotlist"):
        return {"results": [
            {"名称": "热榜测试股", "代码": "sz.000001", "综合评分": 86, "形态评分": 15,
             "收盘价": 9.5, "评级": "A", "热榜排名": 3, "热度值": 12345}
        ]}
    raise AssertionError("Unexpected API path: " + path)

app.request_api = fake_request
def immediate_background(callback, success, failure=None):
    try:
        success(callback())
    except Exception as exc:
        (failure or app.show_error)(str(exc))
app.run_background = immediate_background

app.test_connection(None)
assert "服务已连接" in app.status_label.text
app.start_scan(None)
assert "扫描" in app.status_label.text or "状态" in app.progress_label.text
app.get_results(None)
assert "测试股票" in app.result_label.text
app.run_hotlist_selection(None)
assert "热榜测试股" in app.hotlist_label.text
assert app.hotlist_button.disabled is False

app.run_background = lambda callback, success, failure=None: failure("模拟网络错误")
app.run_hotlist_selection(None)
assert "精选失败" in app.hotlist_label.text
assert app.hotlist_button.disabled is False

print("ANDROID_UI_RUNTIME_SMOKE_PASS buttons=%d auto_health=ok scan_callback=ok results=ok hotlist=ok error_recovery=ok" % len(buttons))
