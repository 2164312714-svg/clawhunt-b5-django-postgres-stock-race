# B5 缺陷修复 · Django + Postgres 并发重复扣库存（Harbor 题包）

ClawHunt problem 21318 交付。全部代码原创（脱敏自建场景，无真实生产
数据/凭证/隐私），授权覆盖训练与评测改写。

## 结构

- `docs/task.md` — 任务说明：背景、复现、约束、验收口径
- `docs/trial-record.md` — 强模型试做记录与判分（证据见 evidence/）
- `workspace/` — 初始 Django 项目（含 bug；下单页 `GET /` 与接口 `POST /api/orders/` 联动）、docker-compose（Postgres 16）、种子命令
- `reference/` — 参考解 `services.py`、`fix.patch`（仓库根目录 `git apply`）、根因说明
- `verifier/` — 复现脚本、pytest 并发/回归/防作弊测试、Rubric 与 Blocking Criteria
- `evidence/verification.log` — 真实验证原始输出（环境版本、修复前后各 3 次对照）

## 前置条件

- Python >= 3.10（验证环境 3.12.3）
- Docker + Compose v2（或任意可达的 Postgres 16，见下方环境变量）

## 快速验证

```bash
cd workspace
docker compose up -d --wait        # --wait 等 healthcheck 通过再继续
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py seed
python ../verifier/reproduce.py    # 修复前：FAIL 超卖（exit 1）
cp shop/services.py /tmp/services.py.buggy
cp ../reference/services.py shop/services.py
python ../verifier/reproduce.py    # 修复后：PASS（exit 0）
cd ../verifier && pytest . -v      # 全部通过
cp /tmp/services.py.buggy ../workspace/shop/services.py   # 恢复初始状态
```

注意：`reproduce.py` 与 `seed` 会重置商品 pk=1 并清空订单，只在开发库跑。

## 数据库连接

`workspace/config/settings.py` 默认连 `127.0.0.1:54329` 的
`shop/shop/shop`（库/用户/密码），与 `docker-compose.yml` 对齐；
可用环境变量 `DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD` 覆盖
（例如指向已有的 Postgres 16 实例，此时无需 docker compose）。

## 来源与授权

全部代码为资深工程师构建的脱敏自建场景、原创编写，无真实生产数据、
有效凭证、个人隐私或第三方素材；授权覆盖 AI 模型训练与评测并允许
改写加工。`settings.py` / `docker-compose.yml` 中的 `shop/shop` 与
`dev-only-insecure-key` 是仅供本地练习的占位值，不是有效凭证。
第三方依赖（仅通过包管理器安装，未 vendoring 进仓库）：
Django（BSD-3-Clause）、psycopg（LGPL-3.0-only）、
pytest（MIT）、pytest-django（BSD-3-Clause）。

## 验证环境说明

构建机已安装 Docker 29.1.3 + Compose v2.40.3，`docker compose config`
校验通过（exit 0），官方 `postgres:16` 镜像已拉取并校验 digest。
但构建机 VM 禁止容器运行时所需的 setns/netns 操作（无 CAP_NET_ADMIN），
容器无法在此启动；因此 `evidence/verification.log` 的实测是把该镜像
文件系统导出后、直接运行其中 PostgreSQL 16.16 二进制完成的，监听
`127.0.0.1:54329`，库/用户/密码与 healthcheck 命令与 compose 服务
完全一致，全套验证（修复前后各 3 次、pytest 15、git apply 一致性、
下单页联动、作弊拦截抽查）均真实跑通。验收方在正常 Docker 环境用
`docker compose up -d --wait` 起库即可复现同一流程。
