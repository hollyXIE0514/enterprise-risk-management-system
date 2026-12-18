# DerivReport 常用命令
# Windows 下用 Git Bash 的 make，或直接运行下面各目标里的命令。

.PHONY: up down logs build test test-docker ci api worker web dev

up:            ## 启动基础设施（redis + mongo rs0）
	docker compose up -d

down:          ## 停止并移除基础设施容器
	docker compose down

logs:          ## 跟踪容器日志
	docker compose logs -f

build:         ## 构建镜像（runtime + test 两个 target）
	docker compose build api worker
	docker compose --profile test build test

test:          ## 宿主机跑测试（需本机 redis/mongo 已 up）
	.venv/Scripts/python -m pytest -q

test-docker:   ## 容器内跑全量测试（与 CI 完全同构）
	docker compose --profile test run --rm --build test

ci:            ## 本地复现 CI：起基础设施 + 容器内测试
	docker compose up -d redis mongo
	docker compose --profile test run --rm --build test

api:           ## 起 API（热重载，http://127.0.0.1:8000）
	.venv/Scripts/python -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000

worker:        ## 起 worker（消费 Redis 队列）
	.venv/Scripts/python -m worker.main

web:           ## 构建前端到 api/static
	cd frontend && npm run build

dev:           ## 等同 make api（保留旧别名）
	.venv/Scripts/python -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
