# Kouboo 后端服务

智能口播数字人后端 API 服务。

## 快速开始

### 1. 安装依赖

```bash
cd backend
pip install -e ".[dev]"
```

### 2. 启动开发环境

```bash
# 启动 PostgreSQL、Redis 和 MinIO
docker compose -f ../infra/compose/docker-compose.dev.yml up -d

# 复制环境变量
cp .env.example .env
```

### 3. 运行测试

```bash
pytest -v
```

### 4. 启动服务

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

访问：
- API: http://localhost:8000
- 文档: http://localhost:8000/docs
- MinIO 控制台: http://localhost:9001 (minioadmin/minioadmin)

## 开发规范

- 遵循测试先行 (TDD) 原则
- 所有 API 端点必须有测试覆盖
- 配置通过环境变量管理
- 生产模式必须有强密钥和禁用 debug
