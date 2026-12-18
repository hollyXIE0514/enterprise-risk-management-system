"""DerivReport 配置（pydantic-settings 加载 .env + 环境变量）。"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM（DeepSeek）
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-chat"
    DEEPSEEK_TIMEOUT: int = 120
    DEEPSEEK_MAX_TOKENS: int = 8192

    # N3 辩论
    DEBATE_MAX_CLAIMS: int = 8      # 单次报告最多辩论多少条主张（控成本）
    DEBATE_MAX_TOKENS: int = 8192   # 辩论输出较长（4 轮/条），单独放大上限

    # 认证与授权（v8-A）
    JWT_SECRET: str = "dev-secret-change-me"
    JWT_TTL_HOURS: int = 24

    # 成本与预算（v8-D）
    PRICE_INPUT_PER_M: float = 2.0      # 元 / 百万 input tokens
    PRICE_OUTPUT_PER_M: float = 8.0     # 元 / 百万 output tokens
    MAX_TOKENS_PER_TASK: int = 0        # 0 = 不限制

    # 语义核验（v8-E）
    SEMANTIC_ENABLED: bool = True
    SEMANTIC_BATCH: int = 10
    SEMANTIC_MAX_TOKENS: int = 4096
    SEMANTIC_BLOCK_RATIO: float = 0.0   # >0 时，UNSUPPORTED 占比达到该值即阻断发布

    # 配额与告警（v8-G）
    DEFAULT_TASKS_PER_DAY: int = 200    # 0 = 不限
    DEFAULT_TOKENS_PER_DAY: int = 0     # 预留：按租户 token 限额
    ALERT_PENDING_THRESHOLD: int = 100
    ALERT_LEASE_CONFLICTS_PER_MIN: int = 5

    # 存储
    REDIS_URL: str = "redis://localhost:6379/0"
    # 宿主机默认用 directConnection：副本集成员对外宣告的是容器名 mongo:27017，
    # 宿主机做拓扑发现会解析失败；容器内由 compose 显式覆盖为 mongodb://mongo:27017。
    MONGO_URL: str = "mongodb://127.0.0.1:27017/?directConnection=true"
    MONGO_DB: str = "derivreport"

    # 排版（v6：Typst 为主，html 仅逃生舱）
    RENDER_BACKEND: str = "typst"          # typst | html
    TYPST_BIN: str = ""                    # 空 = 自动探测（.tools/typst/typst.exe → PATH）
    TYPST_TIMEOUT: int = 60                # 单次编译超时（秒）
    TYPST_FONT_PATH: str = ""              # 额外字体目录（生产指向 typst/fonts）
    TYPST_TEMPLATE_DIR: str = "typst"      # 模板库目录
    TYPST_WORK_ROOT: str = "build/typst"   # 编译工作目录（避免落在受控数据目录内）
    TYPST_CACHE: bool = True               # 按内容哈希缓存编译结果
    TYPST_VERSION: str = "0.15.1"          # 与 .tools/typst、Docker 镜像保持一致
    TEMPLATE_VERSION: str = "1.0.0"        # typst/ 模板库版本（主题/组件变更时递增）


settings = Settings()
