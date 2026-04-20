# 本地运行说明（Python + Nginx JWT Demo）

## 1. 环境要求

1. Linux 或 macOS（Windows 可用 WSL）
2. Python 3.10+
3. Nginx（可执行 `nginx -v`）

## 2. 安装依赖

在项目根目录分别安装两个服务的依赖：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r auth_client/requirements.txt
pip install -r business_api/requirements.txt
```

## 3. 启动服务

在三个终端中分别执行：

终端 A（AuthClient，端口 8000）：

```bash
source .venv/bin/activate
python auth_client/app.py
```

终端 B（Business API，端口 9000）：

```bash
source .venv/bin/activate
python business_api/app.py
```

终端 C（Nginx 网关，端口 8080）：

```bash
mkdir -p nginx/logs
nginx -p "$PWD/nginx" -c "$PWD/nginx/nginx.conf"
```

停止网关：

```bash
nginx -p "$PWD/nginx" -c "$PWD/nginx/nginx.conf" -s stop
```

## 4. 验证链路

### 4.1 登录获取 token

```bash
curl -s -X POST http://127.0.0.1:8080/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}'
```

响应中会有 `access_token` 与 `refresh_token`。

### 4.2 访问业务接口（走网关鉴权 + 透传）

将上一步 `access_token` 放到环境变量后调用：

```bash
ACCESS_TOKEN='<替换为登录返回的access_token>'
curl -i -s http://127.0.0.1:8080/api/v1/business/profile \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

你会看到：

1. 业务响应包含 `user_id`、`role`（来自 Nginx 注入头）。
2. 响应头会包含 `X-Refresh-Recommended`（用于提醒刷新 token）。

### 4.3 刷新 access token

```bash
REFRESH_TOKEN='<替换为登录返回的refresh_token>'
curl -s -X POST http://127.0.0.1:8080/api/v1/auth/refresh \
  -H 'Content-Type: application/json' \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

## 5. 关键说明

1. 对外 API 前缀统一为 `/api/v1/`。
2. 网关通过 `auth_request` 调用 AuthClient 校验 access token，并将 `sub/role/jti/type` 注入到业务请求头。
3. 客户端即便伪造 `X-User-ID`，也会被网关覆盖为鉴权结果。
4. 本 demo 只演示核心链路，不实现 refresh token 黑名单。
