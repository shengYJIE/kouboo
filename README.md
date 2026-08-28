# Kouboo 智能口播数字人

基于已获商业授权的 LstmSync 构建的模块化多用户口播数字人系统。

## 公开源码发布说明

本仓库由 `D:\yuanma\yuanma\current-clean-source-6856eed` 整理而来，上传完整工程源码，包括后端 API、GPU Worker、Flutter 客户端、ECS/GPU 部署模板、测试和项目文档。

模型权重、用户媒体、生产凭证、数据库/Redis 数据、APK 构建产物、Git bundle、源码 ZIP、Gradle 缓存和截图不属于公开源码发布内容，已在上传前排除。

当前状态：P0 可复现模型基线准备中。正式设计和实施计划位于：

- `docs/superpowers/specs/2026-08-01-digital-human-agent-design.md`
- `docs/superpowers/plans/2026-08-01-digital-human-agent-implementation.md`

## 安全说明

- 模型权重、用户媒体、密钥和签名文件不进入 Git。
- 商业许可原件保存在内部合规位置，不提交到源码仓库。
- 生产部署、数据库变更和系统级配置需要单独批准。

模型权重排除的具体清单、原因和恢复要求见 [`docs/MODEL-WEIGHTS-NOT-INCLUDED.md`](docs/MODEL-WEIGHTS-NOT-INCLUDED.md)。
