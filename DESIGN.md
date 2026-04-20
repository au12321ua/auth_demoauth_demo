# JWT + Nginx 透传 Demo 设计文档

## 1. 目标

本 demo 用 Python 与 Nginx 展示一条最小可运行的统一认证链路：

1. 由 AuthClient 负责签发和校验 Token。
2. 使用 JWT access token 与 refresh token 机制。
3. Nginx 在入口层解析 access token，完成合法性校验。
4. Nginx 将用户身份信息注入 HTTP Header，再转发给后端业务服务。
5. 后端业务服务不重复查库，直接从 Header 获取 UserID 与 Role。

本 demo 的目标是验证逻辑和链路，不追求生产级完整性，也不依赖 Docker 部署。

## 2. 已确认决策

| 项目 | 决策 |
| --- | --- |
| Token 颁发与校验 | 由 AuthClient 负责 |
| Token 类型 | access token + refresh token |
| 黑名单 | 暂不实现 |
| JWT 方案 | 无状态 JWT |
| 载荷核心字段 | sub, role, jti, type, aud, iat, exp |

## 3. 架构说明

demo 由 4 个部分组成：

1. AuthClient：Python 服务，负责登录、签发 token、刷新 token、提供公钥或 JWKS。
2. Nginx：网关入口，负责校验 access token、提取用户身份、注入 header、转发请求。
3. Business API：Python 业务服务，模拟 6 个业务容器中的任意一个，只读取 header，不做重复鉴权。
4. Client：通过 curl 或简单脚本模拟前端请求。

推荐链路如下：

Client -> Nginx -> Business API
Client -> AuthClient -> 获取 access token / refresh token

## 4. Token 设计

### 4.1 Access Token

用途：访问业务接口。

建议载荷：

| 字段 | 含义 | 说明 |
| --- | --- | --- |
| sub | 用户 ID | 作为用户主体标识 |
| role | 角色 ID | 例如 role_admin |
| jti | token 唯一 ID | 便于追踪 |
| type | access | 区分 token 类型 |
| aud | api-gateway | 指定受众为网关 |
| iat | 签发时间 | Unix 时间戳 |
| exp | 过期时间 | 例如 15 分钟后 |

### 4.2 Refresh Token

用途：在 access token 过期后重新换取新 token。

建议载荷：

| 字段 | 含义 | 说明 |
| --- | --- | --- |
| sub | 用户 ID | 作为用户主体标识 |
| role | 角色 ID | 可选，demo 中可保留便于展示 |
| jti | token 唯一 ID | 与 access token 不同 |
| type | refresh | 区分 token 类型 |
| aud | auth-server | 只能发给认证服务 |
| iat | 签发时间 | Unix 时间戳 |
| exp | 过期时间 | 例如 7 天后 |

## 5. 签名与校验方案

为了演示“网关校验 token，但不持有签名密钥”的思路，建议使用非对称签名：

1. AuthClient 持有私钥，用于签发 JWT。
2. Nginx 通过公开接口从 AuthClient 获取公钥或 JWKS。
3. Nginx 使用公钥验证 access token 签名。

这样可以让网关完成校验，但不暴露签名私钥。

## 6. Nginx 透传逻辑

### 6.1 请求流程

1. Client 携带 access token 调用网关。
2. Nginx 读取 Authorization 头。
3. Nginx 解析 Bearer token 并验证签名。
4. Nginx 检查 aud 是否匹配 api-gateway。
5. Nginx 检查 type 是否为 access。
6. Nginx 检查 exp 是否有效。
7. 验证通过后，从 JWT 中提取 sub 与 role。
8. Nginx 注入到请求头，例如 X-User-ID 和 X-User-Role。
9. Nginx 继续反向代理到后端业务服务。

### 6.2 Header 规范

建议至少注入以下 header：

| Header | 内容 |
| --- | --- |
| X-User-ID | JWT 中的 sub |
| X-User-Role | JWT 中的 role |
| X-Token-JTI | JWT 中的 jti，便于日志追踪 |
| X-Auth-Type | access |

### 6.3 Header 覆盖策略

为了避免客户端伪造头部，Nginx 应在转发时覆盖或清理来自外部的同名 header，再写入自己计算出的值。

## 7. AuthClient 接口设计

为了让 demo 简单，AuthClient 只保留最少接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| 登录签发 | POST /api/v1/auth/login | 输入账号密码，返回 access token 和 refresh token |
| 刷新 token | POST /api/v1/auth/refresh | 输入 refresh token，返回新的 access token |
| 公钥下发 | GET /api/v1/auth/public-key | 返回公钥，供 Nginx 校验 |
| 受保护示例 | GET /api/v1/auth/me | 用于验证 token 解析结果，可选 |

## 8. 业务服务设计

业务服务只做两件事：

1. 读取请求头中的 X-User-ID 和 X-User-Role。
2. 返回这些信息，证明网关注入成功。

示例返回结构：

| 字段 | 含义 |
| --- | --- |
| user_id | 头部中的 X-User-ID |
| role | 头部中的 X-User-Role |
| service | 当前业务服务名称 |
| received_at | 服务收到请求的时间 |

## 9. 本地运行形态

demo 以本地运行作为默认方式，不要求 Docker。

推荐启动三个本地进程：

1. auth-client：Python 服务，监听本地端口，提供登录、刷新和公钥接口。
2. nginx-gateway：本地 Nginx 进程，监听入口端口，负责校验和透传。
3. business-api：Python 服务，监听本地端口，接收 Nginx 转发请求。

如果需要更贴近“6 个业务容器”的概念，可以先用 1 个业务服务做逻辑验证，后续再复制成多个本地服务实例或不同端口。

## 10. 目录建议

建议项目结构如下：

auth-demo/
  DESIGN.md
  nginx/
    nginx.conf
  auth_client/
    app.py
    requirements.txt
  business_api/
    app.py
    requirements.txt

## 11. Demo 验证用例

### 用例 1：正常访问

1. 调用 /api/v1/auth/login 获取 access token。
2. 带 access token 请求业务接口，例如 /api/v1/business/profile。
3. Nginx 验证通过并注入 header。
4. 业务服务返回 user_id 和 role。

### 用例 2：token 过期

1. 使用过期 access token 请求业务接口。
2. Nginx 拒绝请求并返回 401。
3. 客户端使用 refresh token 调用 /api/v1/auth/refresh。
4. 获取新的 access token 后再次访问成功。

### 用例 3：伪造 header

1. 客户端自己携带 X-User-ID 头。
2. Nginx 覆盖客户端 header。
3. 后端只看到 Nginx 注入的真实身份。

## 12. 生产与 demo 的边界

本次实现只演示链路，不覆盖以下内容：

1. refresh token 黑名单。
2. 分布式会话存储。
3. 细粒度权限系统。
4. 完整的 JWKS 自动轮换。
5. 多租户、审计、风控。

## 13. 验收标准

设计审核通过后，后续实现至少满足：

1. 能通过 /api/v1/auth/login 接口签发 access token 和 refresh token。
2. Nginx 能验证 access token 并把 sub、role 注入 header。
3. 业务服务能直接读取 header 并返回用户信息。
4. 过期 token 会被拒绝，refresh token 可通过 /api/v1/auth/refresh 换新 access token。
