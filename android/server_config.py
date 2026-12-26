
"""
智能选股助手 V5.0
云端连接配置
"""

APP_VERSION = "5.0.0"

# Render 部署成功后，将服务地址填写在这里。
# 示例：https://my-stock-assistant.onrender.com
SERVER_URL = "https://my-stock-assistant.onrender.com"

# API 密钥由 Render 自动生成。
# 请勿将真实密钥提交到公开仓库。
API_KEY = ""

# 网络请求超时时间（秒）
CONNECT_TIMEOUT = 30
SCAN_TIMEOUT = 60

# 每次获取的最大结果数量
RESULT_LIMIT = 100

# 选股价格限制
MAX_STOCK_PRICE = 50.0
