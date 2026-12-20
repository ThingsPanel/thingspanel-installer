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

## 通知策略与卸载验收

通知核心和自动化使用同一版原生镜像。Gin 和自动化通过 Docker 内部的 frontend:8443 请求服务凭据、读取策略快照并投递事件，信任准备程序为本机生成的证书。不要向宿主机发布 8443。更新配置后应重建 backend、encore-api 和 frontend，并检查新租户在尚无可用渠道时能打开快速配置，默认策略接口应返回成功且没有默认项。

只允许超管卸载钉钉群机器人。先停用引用它的策略和渠道，撤销租户授权，等待在途发送完成，再停用插件并卸载。历史记录保留，原账号和授权不再可用。重装后需要重新授权与配置。SMTP、UniPush 和通用 Webhook 不提供卸载操作。

## 阿里云短信插件 1.0.1

配套镜像还需包含支持 TP_INSTALL_PLUGIN=aliyunsms 的安装服务。notification-aliyunsms 使用独立状态卷、独立发布公钥和 aliyunsms.sock，与钉钉共用 socket 目录。内部 TLS 地址为 https://notification-aliyunsms:5443，代理至容器内 5004；不发布宿主机端口。自定义 TP_NOTIFICATION_PLUGIN_ORIGINS 时需加入此地址。保留既有钉钉证书和公钥。安装后由超管授权租户并配置短信签名、模板和凭据；真实发送会产生费用，隔离验收不填写真实密钥或外发。
