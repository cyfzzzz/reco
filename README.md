# reco 子项目使用说明（Django + MySQL）

`reco` 是题目推荐子系统，包含：
- Django Web 服务（`recommend_web`）
- MySQL 8.0 数据库（`recommend_db`）

## 1. 环境要求

- 已安装 Docker
- 已安装 Docker Compose（`docker compose` 可用）
- 可用端口：`8000`（Web）、`3307`（MySQL）

## 2. 目录结构（关键文件）

- `Dockerfile`：Web 镜像构建文件
- `docker-compose.yml`：reco 独立编排文件
- `recommend_problem.sql`：数据库初始化脚本
- `code/`：Django 项目源码

## 3. 启动方式

在 `reco` 目录执行：

```bash
docker compose up -d --build
```

启动后访问：
- Web：`http://localhost:8000`
- MySQL（本机连接）：`127.0.0.1:3307`

## 4. 默认数据库配置

- DB Name: `recommend_problem`
- DB User: `django`
- DB Password: `django123`
- Root Password: `rootpassword`

## 5. 常用命令

查看状态：

```bash
docker compose ps
```

查看日志：

```bash
docker compose logs -f
```

停止服务：

```bash
docker compose down
```

删除数据卷（谨慎，删除后会丢失数据库数据）：

```bash
docker compose down -v
```

## 6. 常见问题

1. 端口占用
- 现象：启动时报 `port is already allocated`
- 处理：释放占用端口或修改 `docker-compose.yml` 的端口映射

2. 首次启动慢
- 现象：首次构建/拉取镜像耗时较长
- 处理：耐心等待，或配置镜像加速后重试

3. 外部网络 `oj_default` 不存在
- 现象：报错提示 external network `oj_default` not found
- 处理：先执行：

```bash
docker network create oj_default
```

再执行启动命令。

## 7. 说明

本子项目文档仅针对 `reco` 独立运行。
如果你在 `work` 根目录使用总 `docker-compose.yml` 一键启动整套服务，请以根目录文档为准。
