"""浅色主题回归：文字、关闭叉、预设按钮与色块不再使用白色叠加。"""

import sys

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from lumistdo.app_settings import AppSettings, radio_qss
from lumistdo.floating_window import CloseButton, make_color_btn
from lumistdo.main_window import build_qss
from lumistdo.settings_dialog import SettingsWindow


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


def light_settings():
    return AppSettings(
        bg_color="#f2f2f4",
        text_color="#2c2c32",
        bg_opacity=248,
        blur_behind=False,
        appearance_preset="素白",
    )


def test_radio_text_uses_theme_color_instead_of_fixed_gray():
    light = radio_qss(light_settings().to_theme())
    dark = radio_qss(AppSettings().to_theme())
    assert "color: #2c2c32;" in light
    assert "color: #e9e9ef;" in dark
    assert "#c8c8d2" not in light and "#c8c8d2" not in dark


def test_footer_hover_is_readable_on_light_theme():
    light = build_qss(light_settings().to_theme())
    dark = build_qss(AppSettings().to_theme())
    assert "QPushButton#footerBtn:hover { color: #2c2c32; }" in light
    assert "QPushButton#footerBtn:hover { color: #e9e9ef; }" in dark
    assert "#d0d0d8" not in light and "#d0d0d8" not in dark


def test_close_button_switches_ink_and_hover_for_light_background(app):
    button = CloseButton()
    assert button._normal_color.name() == "#9a9aa5"
    light = light_settings().to_theme()
    button.set_theme(light)
    assert button._normal_color.name() == light.fixed_title_color.name()
    assert button._hover_color.name() == "#2c2c32"
    assert button._hover_bg.getRgb() == (0, 0, 0, 22)
    button.set_theme(AppSettings().to_theme())
    assert button._normal_color.name() == "#9a9aa5"
    assert button._hover_bg.getRgb() == (255, 255, 255, 30)
    button.deleteLater()


def test_color_chip_border_follows_background(app):
    light = make_color_btn(QColor("#112233"), light_settings().to_theme())
    dark = make_color_btn(QColor("#112233"))
    assert "border: 1px solid rgba(0, 0, 0, 110);" in light.styleSheet()
    assert "rgba(255, 255, 255, 30)" not in light.styleSheet()
    assert "border: 1px solid rgba(255, 255, 255, 30);" in dark.styleSheet()
    light.deleteLater()
    dark.deleteLater()


def test_settings_window_surfaces_refresh_when_theme_changes(app):
    settings = light_settings()
    win = SettingsWindow(settings)
    for btn in [*win._preset_btns.values(), win._custom_btn]:
        assert "255, 255, 255" not in btn.styleSheet()
    assert "rgba(0, 0, 0, 110)" in win._preset_btns["素白"].styleSheet()
    assert "rgba(0, 0, 0, 8)" in win._custom_btn.styleSheet()
    assert win.header.close_btn._normal_color.name() == "#5c5c66"
    assert "rgba(0, 0, 0, 110)" in win._bg_btn.styleSheet()
    assert "rgba(0, 0, 0, 110)" in win._txt_btn.styleSheet()
    # 不是只在创建时算一次：切回深色也必须立即跟随。
    settings.bg_color = "#25262c"
    settings.text_color = "#e9e9ef"
    win.apply_theme()
    assert win.header.close_btn._normal_color.name() == "#9a9aa5"
    assert "rgba(255, 255, 255, 40)" in win._preset_btns["素白"].styleSheet()
    assert "rgba(255, 255, 255, 45)" in win._custom_btn.styleSheet()
    assert "rgba(255, 255, 255, 30)" in win._bg_btn.styleSheet()
    win.deleteLater()
