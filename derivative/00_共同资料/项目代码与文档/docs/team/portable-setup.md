# 新电脑复现交接基线（Windows）

交接版：2026-11-05。本文补充项目内的[原开发机运行记录](../../infra/README.md)；后者的 D:\python、D:\redis 等绝对路径只适用于原电脑。真实来源、模型密钥、企业资料和行情授权不会随交接包分发。

## 1. 恢复同一代码

收齐 project-baseline.bundle、baseline-manifest.json 和自己的个人 ZIP。核对 bundle 的 SHA-256 与清单相同。在空目录运行以下命令；branch 的实际值以清单为准：

    git clone --branch team-handoff-2026-11-05 project-baseline.bundle project
    cd project
    git rev-parse HEAD

输出必须等于 baseline-manifest.json 的 commit。个人 ZIP 是阅读副本；开发从上述克隆目录开始。先读项目根目录 AGENTS.md、README.md 和 docs/team/roles/ 中自己的任务书。

## 2. 安装工具与项目依赖

需要 Windows、Git、Python 3.13、Node.js/npm、MongoDB 7（含 mongosh）、Redis。Pandoc 只在重新生成交接 HTML 时需要，阅读 HTML 不需要安装它。先确认命令可以找到：

    python --version
    node --version
    npm --version
    git --version
    mongod --version
    mongosh --version
    redis-server --version

若 MongoDB 或 Redis 没有进入 PATH，可在下文把 mongoExe 或 redisExe 变量设为本机程序的完整路径；不要复制原开发机的绝对路径。Python 依赖版本在 backend/pyproject.toml，前端锁文件为 frontend/package-lock.json。在项目根目录执行：

    python -m venv backend/.venv
    & backend/.venv/Scripts/python.exe -m pip install -e "./backend[test]"
    Push-Location frontend
    npm ci
    Pop-Location

安装缓存和虚拟环境不提交 Git。当前后端没有独立锁文件；上述命令使用 pyproject 中固定的直接依赖版本，若依赖解析因外部包变化失败，记录版本与错误交给 D 处理，不擅自改业务代码或降低版本。

## 3. 先验证不依赖数据库的部分

在项目根目录：

    & backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -p "test_demo*.py" -q
    Push-Location frontend
    npm test
    npm run test:api
    npm run build
    Pop-Location

这只验证演示报告相关后端测试和前端；不能替代 MongoDB/Redis 集成验收。请把命令、退出码和测试数量记入自己的 DELIVERY.md。

## 4. 启动本机 MongoDB 和 Redis

打开两个独立 PowerShell 终端，并在各终端进入项目根目录。MongoDB 终端执行：

    $mongoExe = (Get-Command mongod -ErrorAction Stop).Source
    New-Item -ItemType Directory -Path runtime/mongo -Force | Out-Null
    & $mongoExe --dbpath (Resolve-Path runtime/mongo).Path --replSet rsDev --bind_ip 127.0.0.1 --port 27018

Redis 终端执行：

    $redisExe = (Get-Command redis-server -ErrorAction Stop).Source
    New-Item -ItemType Directory -Path runtime/redis -Force | Out-Null
    & $redisExe --port 6381 --bind 127.0.0.1 --dir (Resolve-Path runtime/redis).Path --save '' --appendonly no

若 Get-Command 找不到程序，在该终端把对应变量设为本机已安装程序的完整路径再继续。MongoDB 必须以支持事务的副本集方式运行，不能使用 standalone。

首次启动 MongoDB 时，在另一个终端初始化副本集一次；已初始化时不要重复执行：

    mongosh --quiet --host 127.0.0.1 --port 27018 --eval 'rs.initiate({_id:"rsDev",members:[{_id:0,host:"127.0.0.1:27018"}]})'

运行目录在 Git 忽略的 runtime/ 内。不要把数据库文件、日志、密钥或真实受限材料放进提交。

## 5. 跑集成测试与最小任务链

MongoDB 和 Redis 就绪后，在项目根目录运行：

    & backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -q

再按[本机服务说明](../../infra/README.md)分别启动 API、relay 和 worker，前端用 npm run dev。检查 API 的 /api/v1/health/ready；创建普通任务时，因为尚无获准真实来源，预期为 NEED_MORE_DATA，正式 /report 返回 409。显式演示任务的 12 章预览仍只代表模拟情景。不要把这些路径当真实企业研究或衍生品模型验收。

## 6. 返还开发成果

从共同提交建立自己的分支，提交对应模块与测试，写 DELIVERY.md：基线提交、变更文件、输入/输出样例、执行命令与结果、来源和模型版本、未关闭条件、需要下游接的字段。将分支打成 Git bundle 交给 D，D 在共同基线上导入、评审和联调；不要直接覆盖别人的工作副本。若环境无法启动，先交可重现的命令、错误和操作系统/工具版本，不宣称测试通过。
