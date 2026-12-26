
import os
from kivy.app import App
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.graphics import Color, RoundedRectangle
from kivy.utils import platform

BG = (0.035, 0.055, 0.09, 1)
PANEL = (0.075, 0.10, 0.15, 1)
BLUE = (0.18, 0.48, 0.95, 1)
GREEN = (0.12, 0.75, 0.52, 1)
WHITE = (0.92, 0.95, 1, 1)
MUTED = (0.55, 0.62, 0.73, 1)


class Panel(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.padding = dp(14)
        self.spacing = dp(8)
        with self.canvas.before:
            Color(*PANEL)
            self.rect = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[dp(14)]
            )
        self.bind(pos=self.update_rect, size=self.update_rect)

    def update_rect(self, *args):
        self.rect.pos = self.pos
        self.rect.size = self.size


class StockAssistantApp(App):
    def build(self):
        self.title = "智能选股助手"
        Window.clearcolor = BG

        self.root_box = BoxLayout(
            orientation="vertical",
            padding=[dp(14), dp(12), dp(14), dp(12)],
            spacing=dp(10)
        )

        scroll = ScrollView()
        content = BoxLayout(
            orientation="vertical",
            spacing=dp(13),
            size_hint_y=None
        )
        content.bind(minimum_height=content.setter("height"))

        content.add_widget(self.header())
        content.add_widget(self.scan_panel())
        content.add_widget(self.stats_panel())
        content.add_widget(self.category_panel())
        content.add_widget(self.result_panel())
        content.add_widget(self.history_panel())

        scroll.add_widget(content)
        self.root_box.add_widget(scroll)
        self.root_box.add_widget(self.bottom_bar())
        return self.root_box

    def text(self, value, size=14, color=WHITE, height=None):
        return Label(
            text=value,
            font_size=sp(size),
            color=color,
            size_hint_y=None,
            height=dp(height or 28),
            halign="left",
            valign="middle"
        )

    def header(self):
        box = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            height=dp(76),
            spacing=dp(3)
        )
        box.add_widget(self.text(
            "智能选股助手", 23, WHITE, 36
        ))
        box.add_widget(self.text(
            "SMART STOCK SCANNER  ·  V4.0",
            10, MUTED, 22
        ))
        return box

    def scan_panel(self):
        panel = Panel(
            orientation="vertical",
            size_hint_y=None,
            height=dp(174)
        )
        panel.add_widget(self.text("全市场扫描", 17))
        panel.add_widget(self.text(
            "沪深主板 · 日线 + 周线 · 收盘价≤50元",
            11, MUTED
        ))

        self.status_label = self.text(
            "状态：等待开始扫描", 12, GREEN
        )
        panel.add_widget(self.status_label)

        btn = Button(
            text="开始选股",
            size_hint_y=None,
            height=dp(48),
            background_normal="",
            background_color=BLUE,
            color=WHITE,
            font_size=sp(16),
            bold=True
        )
        btn.bind(on_release=self.start_scan)
        panel.add_widget(btn)
        return panel

    def stats_panel(self):
        panel = Panel(
            orientation="vertical",
            size_hint_y=None,
            height=dp(112)
        )
        panel.add_widget(self.text("本次扫描统计", 16))

        grid = GridLayout(
            cols=3,
            spacing=dp(5),
            size_hint_y=None,
            height=dp(58)
        )
        self.total_label = self.stat_item("扫描总数", "--")
        self.done_label = self.stat_item("已扫描", "--")
        self.pass_label = self.stat_item("合格股票", "--")

        grid.add_widget(self.total_label)
        grid.add_widget(self.done_label)
        grid.add_widget(self.pass_label)
        panel.add_widget(grid)
        return panel

    def stat_item(self, title, value):
        box = BoxLayout(orientation="vertical")
        box.add_widget(self.text(title, 11, MUTED, 23))
        label = self.text(value, 21, WHITE, 30)
        box.add_widget(label)
        return box

    def category_panel(self):
        panel = Panel(
            orientation="vertical",
            size_hint_y=None,
            height=dp(158)
        )
        panel.add_widget(self.text("选股形态", 16))

        for name in [
            "均线粘合蓄势",
            "20日箱体突破",
            "缩量回踩企稳"
        ]:
            btn = Button(
                text=name,
                size_hint_y=None,
                height=dp(32),
                background_normal="",
                background_color=(0.12, 0.17, 0.25, 1),
                color=WHITE,
                font_size=sp(12)
            )
            btn.bind(on_release=self.select_category)
            panel.add_widget(btn)
        return panel

    def result_panel(self):
        panel = Panel(
            orientation="vertical",
            size_hint_y=None,
            height=dp(150)
        )
        panel.add_widget(self.text("最新选股结果", 16))
        panel.add_widget(self.text(
            "股票名称       评分       评级",
            12, MUTED
        ))
        panel.add_widget(self.text(
            "扫描完成后显示真实入选股票",
            12, MUTED
        ))
        panel.add_widget(self.text(
            "暂无最新结果", 14, WHITE
        ))
        return panel

    def history_panel(self):
        panel = Panel(
            orientation="vertical",
            size_hint_y=None,
            height=dp(80)
        )
        panel.add_widget(self.text("扫描历史", 16))
        panel.add_widget(self.text(
            "保存每次扫描日期、耗时和入选数量",
            11, MUTED
        ))
        return panel

    def bottom_bar(self):
        bar = BoxLayout(
            size_hint_y=None,
            height=dp(42),
            spacing=dp(5)
        )
        for name in ["首页", "选股结果", "历史记录", "设置"]:
            btn = Button(
                text=name,
                background_normal="",
                background_color=(0.08, 0.12, 0.19, 1),
                color=WHITE,
                font_size=sp(11)
            )
            btn.bind(on_release=self.bottom_action)
            bar.add_widget(btn)
        return bar

    def start_scan(self, instance):
        self.status_label.text = (
            "状态：App界面已就绪，后台接口待接入"
        )

    def select_category(self, instance):
        self.status_label.text = (
            "当前查看形态：" + instance.text
        )

    def bottom_action(self, instance):
        self.status_label.text = (
            "当前页面：" + instance.text
        )


if __name__ == "__main__":
    StockAssistantApp().run()
