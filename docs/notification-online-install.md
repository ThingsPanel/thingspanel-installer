# 通知插件的配套镜像安装

从 v1.4.3 起，标准安装已包含三项内置通知渠道和钉钉安装服务。直接使用默认 docker-compose.yml 即可，无需额外指定镜像或叠加文件。升级前请备份数据，确认没有保留旧版镜像覆盖值。原来使用 docker-compose.notification.yml 的安装可继续使用配套镜像覆盖配置。

- 已定制 TP_NOTIFICATION_PLUGIN_ORIGINS 的实例需保留原值并补齐 https://notification-webhook:5443 和 https://notification-dingtalk:5443 。

准备程序生成内网证书和随机服务令牌。SMTP、UniPush 和 Webhook 随系统启动并登记，未配置时显示待配置。各渠道设置目录、安装服务状态和令牌须持久保存。安装服务仅通过 Unix socket 接收本地超管授权的请求，无需 Docker 管理权限。

超管在资源中心的消息通知分类点击安装。服务从 r.thingspanel.cn 下载钉钉签名压缩包，核对签名、架构和程序摘要，启动后通过内部 TLS 登记。安装后在本地插件内单独授权租户，设置群机器人账号，校验并启用。租户再选择该群建立通知策略。测试发送会产生真实外发。

验收时检查新装三项、按需安装后的第四项、重复安装和停用后重启。升级前备份配置、证书、数据库与命名卷。回退时先停用新渠道，恢复匹配的镜像、配置和数据快照。

## 通知策略与卸载验收

通知核心和自动化使用同一版原生镜像。Gin 和自动化通过 Docker 内部的 frontend:8443 请求服务凭据、读取策略快照并投递事件，信任准备程序为本机生成的证书。不要向宿主机发布 8443。更新配置后应重建 backend、encore-api 和 frontend，并检查新租户在尚无可用渠道时能打开快速配置，默认策略接口应返回成功且没有默认项。

只允许超管卸载钉钉群机器人、阿里云短信和阿里云语音通知。先停用引用它的策略和渠道，撤销租户授权，等待在途发送完成，再停用插件并卸载。历史记录保留，原账号和授权不再可用。重装后需要重新授权与配置。SMTP、UniPush 和通用 Webhook 不提供卸载操作。

## 阿里云短信插件 1.0.2

配套镜像还需包含支持 TP_INSTALL_PLUGIN=aliyunsms 的安装服务。notification-aliyunsms 使用独立状态卷、独立发布公钥和 aliyunsms.sock，与钉钉共用 socket 目录。内部 TLS 地址为 https://notification-aliyunsms:5443，代理至容器内 5004；不发布宿主机端口。自定义 TP_NOTIFICATION_PLUGIN_ORIGINS 时需加入此地址。保留既有钉钉证书和公钥。安装后由超管授权租户并配置短信签名、模板和凭据；真实发送会产生费用，隔离验收不填写真实密钥或外发。

从 v1.4.4 起，在资源中心 → 插件 → 消息通知中点击阿里云短信名称，查看使用方法与[开源仓库](https://github.com/ThingsPanel/thingspanel-notification-aliyun-sms)。已安装 1.0.1 的用户可原位升级，保留账号和授权。升级前备份数据库和插件状态卷。升级后检查插件健康状态与租户授权。

短信账号需具备 dysms:SendSms 和 dysms:QuerySendDetails 权限。使用已审核的签名和模板代码。租户配置通知策略时选择供应商模板并映射参数，发布后绑定告警规则。通知服务会查询已受理的短信，查询不会再次发送。未获得明确结果时请检查渠道状态、授权和查询权限。真实发送可能产生费用。

## 阿里云语音通知 1.0.0

从 v1.4.5 起，超管可在资源中心 → 插件 → 消息通知安装[阿里云语音通知](https://r.thingspanel.cn/marketplace/plugins/notification/aliyunvoice)。安装服务按需下载签名程序，使用独立的发布公钥、状态卷和 aliyunvoice.sock。自定义 TP_NOTIFICATION_PLUGIN_ORIGINS 时请保留原有地址并加入 https://notification-aliyunvoice:5443。服务不占用宿主机端口。

在本地插件授权租户后，新建语音渠道，选择 simulate，填写虚拟访问密钥、地域 cn-hangzhou、模板 TTS_DEMO 和变量名 message。校验并启用后，租户在通知策略选择语音渠道、手机号和文本内容，发布并绑定设备告警。模拟受理编号以 mock-call- 开头，不会拨打电话。

正式使用时请新建账号，用已审核的语音模板和密钥选择 public 或 dedicated。专属模式需填写主叫号码。正式账号试发会拨号并可能产生费用。受理成功不代表接听。
