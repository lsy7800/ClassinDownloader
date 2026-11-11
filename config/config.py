# config/config.py
from pathlib import Path

# =========================
# 项目根目录
# =========================
BASE_DIR = Path(__file__).resolve().parent.parent


# =========================
# ClassIn 账号信息
# ⚠️ 建议后续改为环境变量
# =========================
CLASSIN_USERNAME = "your_username"
CLASSIN_PASSWORD = "your_password"
DATA_DIR = BASE_DIR / "data"


# =========================
# 路径配置
# =========================
DATA_DIR = BASE_DIR / "data"
COOKIE_FILE = DATA_DIR / "cookies.json"
DOWNLOAD_DIR = DATA_DIR / "videos"


# =========================
# 浏览器 & 爬虫配置
# =========================
CHROME_DRIVER_PATH = None  # 如果已加入 PATH，可保持 None
PAGE_LOAD_TIMEOUT = 30
IMPLICIT_WAIT = 10
LOGIN_TIMEOUT = 120  # 提交登录后最长等待秒数（含手动验证码时间）


# =========================
# 课程筛选相关
# =========================
DATE_FORMAT = "%Y-%m-%d"

# =========================
# 课程接口地址
COURSE_DATA_API = "https://dynamic.eeo.cn/saasajax/course.ajax.php"
# =========================

# =========================
# 学校接口地址
# =========================
SCHOOL_DATA_API = "https://dynamic.eeo.cn/saasajax/school.ajax.php"

# =========================
# 下载任务清单 & 网络重试
# =========================
MANIFEST_FILE = DATA_DIR / "manifest.json"
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60
MAX_RETRIES = 6          # 单次请求最多尝试次数（指数退避）
MAX_ROUNDS = 3           # 下载失败后自动补下的轮数
ROUND_INTERVAL = 30      # 每轮补下之间的等待秒数
