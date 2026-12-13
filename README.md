# IPMS

IPMS（Integrated Product Management System）是创新产品管理平台的 Docker 化版本。

- 项目版本：1.0
- 开发者：0+3 代码库
- 容器镜像：`ghcr.io/jelsonliang/ipms:1.0`

## 本地运行

复制环境变量模板并按部署环境修改：

```bash
cp .env.example .env
docker compose up --build
```

应用默认监听 `8080` 端口。

## Docker 镜像

推送到 `main`/`master` 分支或创建版本标签后，GitHub Actions 会自动构建并发布镜像：

```text
ghcr.io/jelsonliang/ipms:1.0
ghcr.io/jelsonliang/ipms:latest
```
