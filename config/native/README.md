# 社区版原生服务安装

Linux 服务器准备好 Docker Compose v2、Python 3 和 OpenSSL 后，执行原来的命令：

```sh
curl -fsSL https://install.thingspanel.io/install.sh | sh
```

完成后访问 `http://服务器地址:8080`。安装目录默认 `/opt/thingspanel`，不需要手工生成凭据、建库、执行 SQL 或分批启动服务。

脚本自动下载本仓库 Compose 和配置，逐个拉取镜像，为本机生成持久凭据及内部 TLS 证书，启动 PostgreSQL/Redis，执行镜像携带的尚未执行迁移，再启动服务并检查实际 API、通知认证和定时唤醒。失败会退出，不会重新运行整套安装器或改用其他镜像名。

社区数据库按 `sys_version` 升级；Broker 迁移及 `device_metadata`、`automation`、`notification` 三个资源库按迁移记录执行。自托管 Encore 镜像不自动执行 SQL，由安装脚本完成。重复安装保留 `.env`、数据和迁移记录；已有库密码必须与 `.env` 一致。凭据只保存在本机，不提交仓库。

Encore/通知核心共用 `thingspanel-encore:v1.4.0`；Mosquitto/Owner 共用 `thingspanel-mosquitto:v1.4.0`，分别运行不同进程。后端镜像也被定时唤醒进程复用。所有镜像由组件仓库的发布 Action 上传阿里云，安装器负责拉取与启动。

通知未配置插件时可管理通知页面，外发全部拒绝；实际发送仍需配置通知渠道和 SMTP。内部 TLS 的 8443 端口不对宿主机开放。MQTT 默认是 TCP 1883，不提供旧 GMQTT 的 WebSocket 端口。

安装器为原生设备凭据生成持久化密钥，并通过 Docker 内网 TLS 连接 Broker Owner 完成注册。需要在设备「连接」页显示 MQTT 服务器地址时，在 `.env` 设置 `TP_DEVICE_CONNECTION_ENDPOINT` 为设备实际可达的地址，例如 `mqtt://iot.example.com:1883`。此设置只影响页面显示和连接信息 API。

受管插件目录使用官方签名。安装器按 Docker 架构验证目录、Agent 和目录中各镜像的摘要，导入镜像后检查实际镜像 ID 和架构。已激活目录在新版下载失败时可继续使用。Linux 上 Agent 启用后，Broker 范围同步会跟踪设备以及受管插件的有效安装代次。受管 HTTP 和 Modbus 使用各自的 MQTT 账号，空设备范围只允许连接。

当前 Compose 为全新安装准备受管插件入口。超管在「设备 → 插件安装」启用插件后，HTTP 设备可访问 19090 端口的上报、轮询和回执接口，Modbus 网关从 502 端口连接。插件健康和表单回调在 Compose 网络内访问。

新版安装器从 `plugins/connectors/` 获取适配 Linux amd64、arm64 及 Docker classic、containerd 的签名目录，保留旧版 `plugins/` 目录和下载工具。全新安装只预载 Home Assistant、HTTP 和 Modbus。其他设备插件在管理员首次安装时由 Agent 从 GitHub Release 下载对应架构的镜像，校验已签名目录中的大小、SHA-256 和载入后的镜像 ID。请确保 Agent 可通过 HTTPS 访问 github.com 和 release-assets.githubusercontent.com。已载入的镜像可以复用，升级下载失败时保留已激活目录。部分协议仍需要独立网桥或现场网关，详见各插件说明。受管 Modbus 制品流程见 [Modbus 接入说明](../../docs/MODBUS-MANAGED.md)。

查看运行状态和错误：

```sh
cd /opt/thingspanel
docker compose ps
docker compose logs --tail=100
```

## v1.4.9 native gateway owner

This draft requires the forthcoming `thingspanel-go:v1.4.9`, `thingspanel-encore:v1.4.9`, `thingspanel-mosquitto:v1.4.9`, and `thingspanel-vue:v1.4.9` images. Version and default image tags remain unchanged for coordinated release review; select candidate images through `TP_BACKEND_IMAGE`, `TP_ENCORE_IMAGE`, and `TP_BROKER_IMAGE`. Do not merge or enable this configuration against old default images. It requires no local binary overlay. The backend image must contain its configuration messages, Community SQL, `pkg/global/global.go`, and the Encore automation, device metadata, notification, and connector catalog migrations. Its executable must expose the standalone Community Encore HTTP owner on port 9999, including the existing `--version` command.

`prepare.py` generates the platform owner JSON inside `config/native` with mode 0600. It points to the existing `ThingsPanel` database and Redis device cache database 1. The installer creates separate column-read-only PostgreSQL identities for current/history readings and the simulator; existing elevated roles are refused. Gateway runtime identity is derived from this installation's deployment ID. Broker evidence credentials remain private and distinct from the MQTT accounts.

The generated owner JSON, message file, and internal trust bundle participate in the installer's existing recovery transaction. Do not copy these generated files between installations. Bootstrap extracts connector catalog migrations and messages from the selected backend image before starting the native owner. The backend adopts the dictionary schema before the Encore platform owner can become ready.

Before publication, validate a clean installation using the actual v1.4.9 registry images, then check login, dictionary reads, provider listing, gateway activation and child membership, MQTT telemetry, current/history readings, and simulator sending. Configuration and unit checks alone do not establish that published image acceptance has passed.
