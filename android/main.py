
import json
import os
import threading
import urllib.request
import urllib.error

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.core.text import LabelBase
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button

from server_config import SERVER_URL, APP_VERSION, REQUEST_TIMEOUT


# Register a bundled Chinese font before creating any widgets.
# Kivy's default Roboto does not contain the required CJK glyphs.
CHINESE_FONT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "assets", "fonts", "NotoSansCJKsc-Regular.otf"
)
if os.path.isfile(CHINESE_FONT):
    LabelBase.register(name="Roboto", fn_regular=CHINESE_FONT)

BG = (0.035, 0.055, 0.09, 1)
PANEL = (0.075, 0.10, 0.15, 1)
BLUE = (0.18, 0.48, 0.95, 1)
GREEN = (0.12, 0.75, 0.52, 1)
WHITE = (0.92, 0.95, 1, 1)
MUTED = (0.60, 0.67, 0.77, 1)


class StockAssistantApp(App):

    def build(self):
        self.title = "阿斌优选"
        Window.clearcolor = BG

        root = BoxLayout(
            orientation="vertical",
            padding=dp(12),
            spacing=dp(8)
        )

        scroll = ScrollView()
        content = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            size_hint_y=None
        )
        content.bind(minimum_height=content.setter("height"))

        content.add_widget(self.make_label(
            "阿斌优选 V6.2", 24, WHITE, 42
        ))
        content.add_widget(self.make_label(
            "沪深主板 · 日线+周线 · 收盘价≤50元",
            12, MUTED, 30
        ))

        content.add_widget(self.make_label("服务状态", 17, WHITE, 30))
        self.status_label = self.make_label("正在自动连接免费行情服务……", 13, MUTED, 42)
        content.add_widget(self.status_label)
        content.add_widget(self.make_button("重新检查服务", self.test_connection))

        content.add_widget(self.make_label(
            "二、全市场扫描", 17, WHITE, 32
        ))
        self.scan_button = self.make_button(
            "开始全市场扫描", self.start_scan
        )
        content.add_widget(self.scan_button)
        content.add_widget(self.make_button(
            "查询扫描进度", self.refresh_status
        ))
        content.add_widget(self.make_button(
            "获取最新选股结果", self.get_results
        ))

        content.add_widget(self.make_label(
            "三、扫描进度", 17, WHITE, 32
        ))
        self.progress_label = self.make_label(
            "等待扫描任务", 13, MUTED, 40
        )
        content.add_widget(self.progress_label)

        content.add_widget(self.make_label(
            "四、最新选股名单", 17, WHITE, 32
        ))
        self.result_label = self.make_label(
            "暂无数据，请先启动全市场扫描并获取结果。",
            13, WHITE, 300
        )
        self.result_label.halign = "left"
        self.result_label.valign = "top"
        content.add_widget(self.result_label)

        content.add_widget(self.make_label(
            "五、同花顺热榜精选（当天前100）", 17, WHITE, 34
        ))
        content.add_widget(self.make_label(
            "读取同花顺公开日榜前100，再按V6.2趋势、形态、量价和周线条件复筛。",
            11, MUTED, 44
        ))
        self.hotlist_button = self.make_button(
            "筛选同花顺热榜 3—5 只", self.run_hotlist_selection
        )
        content.add_widget(self.hotlist_button)
        self.hotlist_label = self.make_label(
            "等待同花顺热榜数据", 13, WHITE, 220
        )
        self.hotlist_label.halign = "left"
        self.hotlist_label.valign = "top"
        content.add_widget(self.hotlist_label)
        content.add_widget(self.make_label(
            "五、集合竞价（9:15—9:25）\n当前免费数据源未能稳定提供完整真实竞价数据，因此暂不输出竞价选股名单，避免模拟数据误导。"
            , 11, MUTED, 62
        ))

        scroll.add_widget(content)
        root.add_widget(scroll)
        Clock.schedule_once(lambda dt: self.test_connection(None), 0.5)
        return root

    def make_label(self, text, size, color, height):
        label = Label(
            text=text,
            font_size=sp(size),
            color=color,
            size_hint_y=None,
            height=dp(height),
            halign="left",
            valign="middle"
        )
        label.bind(size=lambda obj, value:
                   setattr(obj, "text_size", value))
        return label

    def make_button(self, text, callback):
        button = Button(
            text=text,
            size_hint_y=None,
            height=dp(48),
            background_normal="",
            background_color=BLUE,
            color=WHITE,
            font_size=sp(15),
            bold=True
        )
        button.bind(on_release=callback)
        return button

    def run_hotlist_selection(self, instance):
        self.hotlist_button.disabled = True
        self.hotlist_label.text = "正在获取同花顺热榜并复筛，请稍候……"
        self.run_background(
            lambda: self.request_api("/hotlist/scan?limit=5", "POST", timeout=REQUEST_TIMEOUT),
            self.hotlist_success,
            self.hotlist_error
        )

    def hotlist_error(self, message):
        self.hotlist_button.disabled = False
        self.hotlist_label.text = "同花顺精选失败：\\n" + str(message)[:900]
        self.show_error(message)

    def format_shortlist(self, payload, source_label):
        stocks = payload.get("results", []) if isinstance(payload, dict) else []
        if not stocks:
            return source_label + "：本次没有股票通过全部筛选条件。\n" + json.dumps(
                payload, ensure_ascii=False, indent=2
            )[:1800]
        lines = [
            f"{source_label}：实际精选 {len(stocks)} 只（最多5只）",
            "注意：候选名单不是自动买入信号。",
        ]
        for index, stock in enumerate(stocks, 1):
            lines.append(
                f"\n{index}. {stock.get('名称', '')} {stock.get('代码', '')}"
                f"\n   综合评分：{stock.get('综合评分', '')} 形态分：{stock.get('形态评分', '')}"
                f"\n   收盘价：{stock.get('收盘价', '')} 评级：{stock.get('评级', '')}"
            )
            if "热榜排名" in stock:
                lines.append(
                    f"   同花顺排名：{stock.get('热榜排名')} 热度：{stock.get('热度值')}"
                )
            lines.append("   形态：" + str(stock.get("形态", ""))[:180])
        return "\n".join(lines)

    def hotlist_success(self, payload):
        self.hotlist_button.disabled = False
        self.hotlist_label.text = self.format_shortlist(payload, "同花顺热榜精选")
        self.hotlist_label.height = dp(max(220, len(self.hotlist_label.text.splitlines()) * 24))

    def get_server(self):
        return SERVER_URL.rstrip("/")

    def request_api(self, path, method="GET", data=None, timeout=None):
        server = self.get_server()
        url = server + path

        headers = {
            "Accept": "application/json"
        }

        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(
            url,
            data=body,
            headers=headers,
            method=method
        )

        with urllib.request.urlopen(request, timeout=timeout or REQUEST_TIMEOUT) as response:
            raw = response.read().decode("utf-8")
            if not raw:
                return {}
            return json.loads(raw)

    def run_background(self, callback, success, failure=None):
        def worker():
            try:
                result = callback()
                Clock.schedule_once(
                    lambda dt: success(result), 0
                )
            except urllib.error.HTTPError as error:
                code = error.code
                message = error.read().decode(
                    "utf-8", errors="replace"
                )
                Clock.schedule_once(
                    lambda dt, code=code, message=message: (failure or self.show_error)(
                        f"服务器错误 {code}：{message}"
                    ), 0
                )
            except Exception as error:
                message = str(error)
                Clock.schedule_once(
                    lambda dt, message=message: (failure or self.show_error)(message), 0
                )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    def show_error(self, message):
        self.status_label.text = "请求失败：" + message[:300]
        if hasattr(self, "scan_button"):
            self.scan_button.disabled = False

    def test_connection(self, instance):
        self.status_label.text = "正在自动检查免费行情服务……"
        self.run_background(
            lambda: self.request_api("/health", timeout=60),
            self.connection_success
        )

    def connection_success(self, result):
        if not isinstance(result, dict) or result.get("status") != "ok":
            self.show_error("服务健康检查未通过：" + json.dumps(result, ensure_ascii=False)[:250])
            return
        self.status_label.color = GREEN
        self.status_label.text = "服务已连接，无需密钥 · 服务版本 " + str(result.get("version", "?"))
        self.refresh_status(None)

    def start_scan(self, instance):
        self.scan_button.disabled = True
        self.status_label.text = "正在提交全市场扫描任务……"

        self.run_background(
            lambda: self.request_api("/scan", "POST"),
            self.scan_success
        )

    def scan_success(self, result):
        self.status_label.text = (
            "扫描任务已提交，正在自动跟踪进度……"
        )
        self.progress_label.text = json.dumps(
            result, ensure_ascii=False
        )[:500]
        if getattr(self, "poll_event", None):
            self.poll_event.cancel()
        self.poll_event = Clock.schedule_interval(
            self.poll_scan_status, 5
        )
        self.refresh_status(None)

    def poll_scan_status(self, dt):
        self.run_background(
            lambda: self.request_api("/status"),
            self.status_success
        )

    def refresh_status(self, instance):
        self.progress_label.text = "正在获取扫描进度……"

        self.run_background(
            lambda: self.request_api("/status"),
            self.status_success
        )

    def status_success(self, result):
        self.progress_label.text = json.dumps(
            result, ensure_ascii=False, indent=2
        )[:1500]
        state = str(result.get("status", "")).lower() if isinstance(result, dict) else ""
        if state in ("success", "completed", "done"):
            if getattr(self, "poll_event", None):
                self.poll_event.cancel()
                self.poll_event = None
            self.status_label.text = "扫描完成，正在自动获取最新名单……"
            self.scan_button.disabled = False
            self.get_results(None)
        elif state in ("failed", "error"):
            if getattr(self, "poll_event", None):
                self.poll_event.cancel()
                self.poll_event = None
            self.status_label.text = "扫描失败，请查看扫描进度中的错误信息。"
            self.scan_button.disabled = False
        elif state == "running":
            self.scan_button.disabled = True
            if not getattr(self, "poll_event", None):
                self.poll_event = Clock.schedule_interval(self.poll_scan_status, 5)
        else:
            self.scan_button.disabled = False

    def get_results(self, instance):
        self.result_label.text = "正在获取最新选股名单……"

        self.run_background(
            lambda: self.request_api("/results?limit=100"),
            self.results_success
        )

    def results_success(self, result):
        if isinstance(result, dict):
            stocks = result.get(
                "results",
                result.get("data", result.get("stocks", []))
            )
        elif isinstance(result, list):
            stocks = result
        else:
            stocks = []

        if not stocks:
            self.result_label.height = dp(300)
            self.result_label.text = (
                "暂时没有读取到选股名单。\n\n"
                "服务器返回：\n" +
                json.dumps(result, ensure_ascii=False, indent=2)[:3000]
            )
            return

        lines = []
        for index, stock in enumerate(stocks[:100], 1):
            if isinstance(stock, dict):
                name = stock.get("名称", stock.get("name", ""))
                code = stock.get("代码", stock.get("code", ""))
                score = stock.get(
                    "综合评分",
                    stock.get("score", "")
                )
                grade = stock.get(
                    "评级",
                    stock.get("grade", "")
                )
                lines.append(
                    f"{index}. {name} {code}\n"
                    f"   评分：{score} 评级：{grade}"
                )
            else:
                lines.append(f"{index}. {stock}")

        self.result_label.text = "\n\n".join(lines)
        # The results area must grow with the list; otherwise a fixed 300dp
        # label clips nearly all of the 100 returned candidates.
        self.result_label.height = dp(max(300, len(lines) * 52))


if __name__ == "__main__":
    StockAssistantApp().run()
