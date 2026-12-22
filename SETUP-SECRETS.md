# 本地配置

1. 将 `agent-service/.env.example` 复制为 `agent-service/.env`，填写自己的 JWT 密钥、模型 API 密钥、MinerU Token 和数据库密码。JWT 密钥请使用随机长字符串。
2. 将 `deploy/milvus/user.yaml.example` 复制为 `deploy/milvus/user.yaml`，填写重排服务的 API 密钥。保留示例中的凭据名称，确保与 `RERANKER_CREDENTIAL` 一致。
3. 根据本机数据库和容器配置调整环境变量。上述两个本地凭据文件已被 Git 忽略。
