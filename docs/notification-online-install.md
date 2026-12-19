# 通知插件的配套镜像安装

适用于含安装接口和签名安装服务的新版社区前端、Gin 和 Encore 镜像。现有 v1.4.1 固定镜像缺少这些程序，继续使用原有基础配置。新版在同一安装目录中先设置以下变量，再执行原生准备、安装和校验流程。所有 Compose 命令使用相同的文件组合。

- Linux 的 COMPOSE_FILE 设为 docker-compose.yml:docker-compose.notification.yml。
- TP_NOTIFICATION_FRONTEND_IMAGE 为包含资源中心安装入口的前端镜像。
- TP_BACKEND_IMAGE 为含 notification-installer 和 notification-legacywebhook 的社区后端镜像。
- TP_NOTIFICATION_CORE_IMAGE 为含 POST /api/v2/notification-plugin-installations 的 Encore 镜像。
- 已定制 TP_NOTIFICATION_PLUGIN_ORIGINS 的实例需保留原值并补齐 https://notification-webhook:5443 和 https://notification-dingtalk:5443 。

准备程序生成内网证书和随机服务令牌。SMTP、UniPush 和 Webhook 随系统启动并登记，未配置时显示待配置。各渠道设置目录、安装服务状态和令牌须持久保存。安装服务仅通过 Unix socket 接收本地超管授权的请求，无需 Docker 管理权限。

超管在资源中心的消息通知分类点击安装。服务从 r.thingspanel.cn 下载钉钉签名压缩包，核对签名、架构和程序摘要，启动后通过内部 TLS 登记。安装后在本地插件内单独授权租户，设置群机器人账号，校验并启用。租户再选择该群建立通知策略。测试发送会产生真实外发。

验收时检查新装三项、按需安装后的第四项、重复安装和停用后重启。升级前备份配置、证书、数据库与命名卷。回退时先停用新渠道，恢复匹配的镜像、配置和数据快照。
