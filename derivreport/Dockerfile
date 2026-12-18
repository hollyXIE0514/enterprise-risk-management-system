# DerivReport 镜像（api / worker / CI 测试共用）
#
# 构建优化：
#   - 多阶段：base（系统依赖+Python 包） → runtime（默认）/ test（加 tests）
#   - BuildKit 缓存挂载：apt 与 pip 的下载缓存在**层外**，重建不重复下载
#   - 字体只保留 Noto Sans CJK（删掉 Serif，省 ~53 MB）
#   - 不装 playwright / pandas / scipy（前两者仅本地脚本用，scipy 已由 math.erf 取代）
# syntax=docker/dockerfile:1.7

FROM python:3.12-slim AS base

ARG TYPST_VERSION=0.15.1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TYPST_BIN=/usr/local/bin/typst

WORKDIR /app

# 系统依赖：中文字体 + 下载 typst 所需工具
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
      fonts-noto-cjk ca-certificates curl xz-utils \
    && rm -f /usr/share/fonts/opentype/noto/NotoSerifCJK-*.ttc \
    && rm -rf /var/lib/apt/lists/*

# Typst 固定版本（必须与 deriv_report/config.py 的 TYPST_VERSION 一致）
RUN curl -fsSL "https://github.com/typst/typst/releases/download/v${TYPST_VERSION}/typst-x86_64-unknown-linux-musl.tar.xz" \
      -o /tmp/typst.tar.xz \
    && tar -xJ -C /usr/local/bin --strip-components=1 -f /tmp/typst.tar.xz \
    && rm -f /tmp/typst.tar.xz \
    && typst --version

# 依赖层单独成层：源码变化不会触发重装
COPY requirements-app.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements-app.txt

# 源码层（变更频繁，放在最后）
COPY deriv_report/ deriv_report/
COPY api/ api/
COPY worker/ worker/
COPY scripts/ scripts/
COPY typst/ typst/

# ---------------------------------------------------------------
# 测试镜像：额外带 tests 与 pytest 配置（含 data/ 全量夹具）
# ---------------------------------------------------------------
FROM base AS test
COPY tests/ tests/
COPY pytest.ini .
COPY data/ data/
CMD ["python", "-m", "pytest", "-q"]

# ---------------------------------------------------------------
# 运行时镜像（默认目标）：api / worker
# 只带交付数据集，不带 tests / reverse / golden / 本地 DB 与日志
# ---------------------------------------------------------------
FROM base AS runtime
COPY data/bundles/ data/bundles/
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
