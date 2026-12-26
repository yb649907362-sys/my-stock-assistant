
[app]

title = 智能选股助手 V5.0
package.name = stockassistant
package.domain = org.stockassistant

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,csv

version = 5.0.0

requirements = python3,kivy,certifi

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE

android.api = 35
android.minapi = 23
android.ndk = 27c
android.archs = arm64-v8a

android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1
