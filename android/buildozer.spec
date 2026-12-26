[app]
android.sdk_path = /home/runner/.buildozer/android/platform/android-sdk

title = 智能选股助手 V6.0
package.name = stockassistant
package.domain = org.stockassistant

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,csv,otf,ttf

version = 6.0.0

requirements = python3,kivy,certifi

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE

android.api = 36
android.minapi = 24
android.ndk = 29
android.ndk_api = 24
android.archs = arm64-v8a

p4a.branch = develop

android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1
