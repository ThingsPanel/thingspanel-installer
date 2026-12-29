# ThingsPanel Apple 家庭桥接 0.1.0-rc.1（免费开源候选）

这是 ThingsPanel → Apple 家庭的北向生态桥，不是把 HomeKit 设备接入 ThingsPanel 的南向连接器。无需另外启动 Home Assistant。当前安装方式是独立 Linux companion，并非 stock Agent 插件。项目计划 Apache-2.0，第三方许可独立保留，未声称 Apple/MFi 认证。该候选不能表述为已在资源中心发布、已正式支持 iPhone 或已经过物理设备测试。

## 支持范围
- 同一租户明确选中的 1–32 台设备；开关、灯光（0–100%、开关）、温度（摄氏）、湿度（0–100%）。
- 开关、亮度仅在已配置实际设备命令、设备报告成功且独立新遥测回读一致时返回成功。传感器只读。温度物模型必须实际为 °C，湿度必须 %RH，不能自动推测单位。
- 需要 CE 1.4.10 自带正式 backend 1.4.9 的 ingress_v1 MQTT 路由、实际设备在线及持续上报；平台已有 `x-api-key`、耐久命令和单设备 current 接口。正常遥测需连续新鲜（30s）；慢上报设备本版本会显示不可用，不得用作安全告警/紧急控制。
- 初次设置和本地控制限定同一受信 LAN。iPhone/iPad Apple Home 可用于现场首次配对；Mac 只用于 Bonjour/TCP 诊断，不能代替首次配对。Apple 官方：https://support.apple.com/en-us/104998 。不承诺 Home Hub/远程/Siri 或所有 Apple Home OS 版本。

## 安装前提（仅隔离验收候选）
Ubuntu 24.04 amd64、systemd、Python 3.12、OpenSSL；与 ThingsPanel 处于同一主机或经操作者明确信任的 HTTPS 平台。不可安装到 stock Agent 只读容器；该模式需要持久密钥和明确 LAN IPv4 地址。防火墙由主机管理员显式允许选定 LAN 上 TCP 51877 / UDP 5353，禁止 WAN 端口转发或 来宾网/公网。IPC TCP 51876 仅回环并强制 mTLS；该后端地址不发布到 mDNS。安装不得降级 AppArmor 或打开全局容器特权。

## 配置步骤
1. 从实际 ThingsPanel 租户选择一台非危险测试灯/插座。设备 ID 是平台该条设备 ID，不是设备序列号；记录官方物模型 telemetry key、命令 identify、参数名称，并手动在平台验证命令回执和独立遥测。申请仅用于本桥的租户 API Key（现 stock Key 实际权限为租户管理员，故只能保存在独立 broker 账号，切勿交给 iPhone 或 bridge）。
2. 获取可信 HTTPS 平台证书 CA。独立生成项目 mTLS CA、两角色叶子证书，客户端/服务端分别相应 EKU，两叶子 SHA256 指纹互相固定。实际部署密钥由操作者生成，示例不包含密钥。为 bridge 生成 32 字节随机 master key，并为两边生成同一个32字节 capability 的独立私有文件（ASCII hex，不是共享目录）。
3. `broker.example.json` 和 `bridge.example.json` 中相同 tenant、device、AID、kind、writable 必须一致。`base` 中的物模型 key/identify/argument 均由实际设备确认。`upstream_origin` 仅接受 HTTPS 根地址、无路径/重定向。`lan_ipv4` 填实际执行服务的受控 IPv4；不接受 0.0.0.0，更不接受公网地址。`enrollment_file` 默认为 null，显式授予配对许可时由私有文件设置。
4. 系统服务需两个不同系统用户，父配置目录 root 0711，仅穿越；各角色目录0700、每文件0600归对应用户。`/opt/tp-home-bridge` root 所有只读，`/var/lib/tp-home-bridge` 由 bridge service StateDirectory 0700 永久保留。发行候选的服务启动包待实测，不要使用测试用 `systemd-review/run.sh` 部署现场，它会配置模拟环境。详见 `systemd-review/README.md`。
5. 先启动 broker，确认只监听127.0.0.1:51876，再启动 bridge，确认只监听明确 LAN 地址51877。任何服务启动拒绝均处理具体故障，禁止回退同一账号或将 tenant API key 放到 bridge。日志只应反馈启动/失败类别。
6. 创建一次性、最多5分钟到期的 owner permit（nonce 32位hex、expires_at Unix 秒、PIN 格式 XXX-XX-XXX），只给 bridge 用户读取。服务启动后最长60秒窗口；旧 permit 重启不重新打开。不公开PIN、不在截图或shell命令参数显示。用 Apple 家庭 App → 添加配件 → 更多选项/手动输入配对码。若失败不要无限重试，需明确重新授权新窗口。
7. 实际验证：初始 Home 读到设备真实状态；点开/关后平台命令成功、设备真实动作，并再次从平台读取的新遥测与 Home 一致；在 ThingsPanel 实际设备上变更状态，确认 Home 自动更新。温湿度没有可写按钮。停止服务/撤销平台 API key 后不得有新命令。如果改名后重建，保留状态目录/master key，必须使用相同 AID、设备ID和映射，仍为原 Home tile 和房间。切勿删除状态或恢复撤销前备份来规避配对。正式现场要记录 OS、软件包 SHA、设备型号、日期，不记录真实 PIN/凭据。

## 常见问题
- 搜不到：确认选定 LAN IP 存在、同一网络且非来宾隔离、Bonjour 可达、明确 enrollment 窗口已开放。初次请使用 iPhone/iPad，不要在 macOS Home 添加。
- 出现无响应：确认遥测时间字段、设备/租户、bool/数值类型正确且不旧于30s；验证实际 MQTT 已上报。拒绝命令不要自动重发，尤其是已返回超时但实际设备可能已执行。
- 重装后变新桥：恢复加密状态、相同 master key 和映射。如果丢失/疑似回滚或撤销状态不确定，隔离旧桥、由设备所有者重新配对，禁止直接恢复旧配对资格。

## 验收证据
- [正式 CE 隔离模拟链路 52456382605](https://github.com/ThingsPanel/thingspanel-installer/actions/runs/52456382605)：真实 CE/MQTT/耐久命令/独立读回/HAP，实际设备为模拟。
- [Ubuntu systemd / 独立 veth 网络 52459272783](https://github.com/ThingsPanel/thingspanel-installer/actions/runs/52459272783)：两个 OS UID、零权限、Bonjour/HAP、重建和旧配对，平台 HTTPS 为模拟。
- 两条验收不能合并宣称整链已过；新的合并 CI 运行中。正式市场 ID、镜像、仓库、实机证据未建立，不编造。待通过真正同链及现场、签署相应上架材料。资源中心分类候选 northbound，免费；正式安装机制与 CE 运行方式待维护者确认。

### 待验证离线安装包（amd64）
候选 `install-review.sh --fresh-review-install` 只支持干净 Ubuntu 24.04 amd64，明确需要管理员本地执行；校验全部文件 SHA256，拒绝既有账户/目录/服务，离线安装锁定10个 runtime wheels、不安装测试客户端或模拟器、不联网，不自动启用或启动服务。首次安装需系统已有 Python3.12 venv 与 systemd。执行前仍须完成现场审批、审阅包 SHA。当前仅已通过独立干净 Python venv 离线哈希安装及 `pip check`/模块导入，尚未声称该安装脚本整体已在正式主机运行。系统的默认安全策略、防火墙和 CE 不变。第三方库各自许可及对应上游 LGPL/MPL sdist 随包归档，Python wheel 可单独替换，新版本需复核兼容性和重新锁定。主源码计划 Apache-2.0。
