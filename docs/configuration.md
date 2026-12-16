# configuration.md
# ThingsPanel 配置说明

所有配置通过安装目录下的 `.env` 文件管理。

## 变量列表

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `TP_VERSION` | 自动 | ThingsPanel 核心版本号 |
| `POSTGRES_PASSWORD` | 随机生成 | 数据库密码（勿手动修改已部署环境）|
| `REDIS_PASSWORD` | 随机生成 | Redis 密码 |
| `TP_THINGSVIS_AUTH_SECRET` | 随机生成 | ThingsVis 认证签名密钥（至少 32 个字符）|
| `TP_THINGSVIS_SEED_ADMIN_PASSWORD` | 独立随机生成 | 只传给 ThingsVis Server，用于首次创建本地管理员或替换旧默认密码。重启和升级保留已修改的管理员密码。自定义值至少 32 个字符，至少包含 6 种不同字符，不能复用签名密钥。|
| `DATA_DIR` | `./data` | 数据持久化目录 |
| `HTTP_PORT` | `8080` | Web 访问端口 |
| `MQTT_PORT` | `1883` | MQTT 设备接入端口 |
| `MODBUS_TCP_PORT` | `502` | Modbus TCP 端口 |
| `MODBUS_RTU_PORT` | `503` | Modbus RTU 端口 |
| `TZ` | `Asia/Shanghai` | 时区 |
| `TP_LOG_LEVEL` | `error` | 日志级别（debug/info/warn/error）|

## 修改配置后重启

安装器搭配 ThingsVis Server 和 Studio `v1.0.25.1`。通过安装器从旧版未验证的 SSO 配置升级时，会一次性轮换签名密钥，原有 ThingsVis 会话需要重新登录。请妥善保管安装目录中的 `.env`，不要将它或完整的 `docker compose config` 输出发给他人。

如果曾在 `.env` 中手动指定 `TP_THINGSVIS_IMAGE` 为 `v1.0.23` 或更早版本，请先移除旧镜像覆盖项，让安装器使用配套镜像。旧镜像可能将初始化密码写入日志。

```bash
docker compose -f /opt/thingspanel/docker-compose.yml up -d
```

## 已安装的 ThingsVis v1.0.25.1 启动失败

仅当日志显示数据库已同步，随后在 `Seeding initial data` 提示缺少 `SEED_ADMIN_PASSWORD` 时，在安装主机用安装账号执行一次以下脚本。将路径换成实际安装目录。需要 Docker Compose v2、Bash 和 OpenSSL。

```bash
bash tools/repair-thingsvis.sh /opt/thingspanel
```

脚本会启动安装目录中的 PostgreSQL，运行原镜像的初始化程序，等待 ThingsVis 健康后继续启动原有服务。它不删除卷或更改 Compose 文件。首次创建账号或替换旧默认密码时，请妥善保管脚本提示的 `.thingsvis-seed.*` 私有文件。若管理员已自行改密，仍使用原密码。看到 `thingsvis-server` 为 `healthy` 后，无需再次运行。

## 数据目录结构

```
data/
├── postgres/          # 数据库文件（勿手动修改）
├── redis/             # Redis 持久化文件
├── gmqtt/             # MQTT Broker 配置和数据
└── backend/
    ├── files/         # 上传的文件
    └── configs/       # 后端自定义配置
```
