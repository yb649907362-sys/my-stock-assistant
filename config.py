# =====================================================
# 智能选股助手 V4.0
# 全局配置文件
# =====================================================

from pathlib import Path


# -----------------------------
# 版本信息
# -----------------------------

APP_NAME = "智能选股助手"
VERSION = "V4.0"


# -----------------------------
# 股票范围
# -----------------------------

MARKET_PREFIXES = (
    "sh.60",
    "sz.00",
)

PRICE_LIMIT = 50.0

EXCLUDE_ST = True
EXCLUDE_DELISTING = True


# -----------------------------
# 日线与周线参数
# -----------------------------

LOOKBACK_DAYS = 420

MIN_DAILY_BARS = 60
MIN_WEEKLY_BARS = 30

DAILY_MA_PERIODS = (5, 10, 20)
WEEKLY_MA_PERIODS = (5, 10, 20)

# 均线粘合率
MA_CONVERGENCE_LIMIT = 3.0


# -----------------------------
# 三大选股形态
# -----------------------------

ENABLE_BOTTOM_CONVERGENCE = True
ENABLE_BOX_BREAKOUT = True
ENABLE_SHRINK_PULLBACK = True

# 箱体周期
BOX_PERIOD = 20

# 突破成交量最低倍数
BREAKOUT_VOLUME_RATIO = 1.2

# 缩量标准
SHRINK_VOLUME_RATIO = 1.1

# 均线回踩允许偏离
PULLBACK_DISTANCE_LIMIT = 3.0


# -----------------------------
# 评分参数
# -----------------------------

MIN_SCORE = 55

GRADE_A_SCORE = 80
GRADE_B_SCORE = 70
GRADE_C_SCORE = 55


# -----------------------------
# 行情与扫描参数
# -----------------------------

MAX_WORKERS = 3

MAX_PENDING = 12

PROGRESS_INTERVAL = 50

STALE_DAYS = 7

REQUEST_RETRY = 2

RETRY_DELAY_SECONDS = 2


# -----------------------------
# 输出文件
# -----------------------------

BASE_DIR = Path(__file__).resolve().parent

RESULT_DIR = BASE_DIR / "results"

HISTORY_DIR = RESULT_DIR / "history"

CSV_FILE = RESULT_DIR / "latest.csv"

JSON_FILE = RESULT_DIR / "latest.json"

STATUS_FILE = RESULT_DIR / "status.json"


# -----------------------------
# 数据安全设置
# -----------------------------

SAVE_EMPTY_RESULTS = True

USE_ATOMIC_SAVE = True

CSV_ENCODING = "utf-8-sig"

JSON_ENCODING = "utf-8"


# -----------------------------
# 扫描任务设置
# -----------------------------

FULL_MARKET_SCAN = True

ALLOW_CONCURRENT_SCANS = False

SAVE_SCAN_HISTORY = True

INCLUDE_SCAN_DETAILS = True
