# Node-RED 受管实例

本能力默认关闭。Linux tp-agent 使用原插件控制 socket 和 bearer token。系统维护 socket 不提供本接口。若现有 Agent 容器缺少宿主机脚本或 Docker CLI，建议在宿主机运行独立应用 Agent，仅把该私有 socket 所在目录及独立令牌挂载给后端。两种方式选一种。现有 Nginx 的 /api 已转发业务后端，勿向公网代理 Agent。

## 宿主机配置

准备可信的 ThingsPanel Node-RED 包，管理脚本及其父目录只允许部署管理员修改。Agent 用户需要可执行 manage.sh、Python 3、Docker CLI 及 Compose，并可访问对应 Docker Engine。按包内 README 准备密钥。以下变量配置在 Agent 进程环境，包含路径的参数均为绝对路径。

```sh
export TP_NODE_RED_MANAGER=/opt/thingspanel-node-red/manage.sh
export NR_INSTANCE_ID=tp-nr-example NR_PORT=1881
export NR_SSO_SECRET_FILE=/etc/thingspanel/nr-sso
export TP_API_KEY_FILE=/etc/thingspanel/nr-key
export TP_PLATFORM_URL=https://platform.example.org
```

独立运行时在 agent 目录构建。示例目录须归 Agent 用户所有，权限 0700，令牌文件权限 0600，至少 32 字节。令牌独立生成，已有文件不得覆盖。选择未占用的私有 socket 路径，重启会替换同路径旧 socket。

```sh
go build -o /usr/local/bin/tp-app-agent ./cmd/tp-app-agent
tp-app-agent -socket /run/tp-app/agent.sock -token-file /run/tp-app/token
```

## 后端调用

通过私有 Unix socket 发送 POST /v1/applications/node-red，使用 Authorization 头，值为 Bearer 加空格及令牌。JSON 请求示例为 `{"instance_id":"tp-nr-example","operation":"status"}`。实例必须完全匹配。只支持 status、install、enable、disable、upgrade、uninstall，不接受附加参数。变更后再读取状态及集成包版本，示例为 `{"state":"enabled","version":"0.1.0"}`。状态还包括 disabled、failed、uninstalled。未安装或旧实例未标注时版本为空。变更操作持锁执行，独立超时 15 分钟，浏览器断开不会中止变更。管理脚本仅通过 status 和 version 分别提供单行值，version 不对调用方开放。

401 表示鉴权失败，400 表示参数无效，409 表示正在执行其他操作，502 表示管理脚本失败或返回值异常。请求超时后先查询状态，避免重复发起变更。测试使用临时脚本，执行 `go test ./internal/control` 无需操作实际 Docker 实例。
