
[app]

title = 智能选股助手
package.name = stockassistant
package.domain = org.stockassistant

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,csv

version = 1.0.0

requirements = python3,kivy

orientation = portrait
fullscreen = 0

android.permissions = INTERNET

android.api = 35
android.minapi = 23
android.ndk = 27c
android.archs = arm64-v8a, armeabi-v7a

android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1
