import os


MIN_USERS_FOR_CF = 15
MIN_SOLVED_FOR_CF = 10
MAX_RATING_DIFF = 400
TOP_K_NEIGHBORS = 10
DEFAULT_TOP_N = 9
RATING_MATCH_RANGE = 800
RATING_BUCKETS = [
    800,
    1000,
    1200,
    1400,
    1600,
    1800,
    2000,
    2200,
    2400,
    2600,
    2800,
    3000,
    3200,
    3400,
    3600
]
AC_WEIGHT = 1.0
SUBMIT_ONLY_WEIGHT = 0.2
HALF_LIFE_DAYS = 60
REVIEW_MAX_DAYS = 120

# LLM API 配置（使用 DeepSeek，也兼容 OpenAI 格式的其他 API）
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = "https://api.deepseek.com"  # DeepSeek API 地址
LLM_MODEL = "deepseek-chat"
