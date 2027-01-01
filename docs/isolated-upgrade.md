# Linux Docker 社区版隔离副本

本入口只接受独立、可信、已脱敏的社区版 v1.4.9 PostgreSQL 14 冷副本，在全新 Compose 项目和全新卷上使用 v1.4.11 镜像。需要本机 Unix Docker context、Compose v2、Python 3.10 以上与 PyYAML、OpenSSL 和已核准的本地镜像。运行前用独立渠道核对安装器、备份清单和所有镜像摘要。plan 输出的校验和仅作本地复核，不能替代正式独立签核。禁止使用来自未知来源的 PostgreSQL 数据目录。

使用本候选安装器的干净目录。COPY 为当前操作员独占的私有目录，仅包含以下四个普通文件。不要复制线上账号、授权或密钥。测试来源必须已停止，并由制备方验证旧长连接断开、重连被拒、原服务不会自行重启。此命令从不访问来源实例。

- pg.tar 是干净停库后的完整 PGDATA，无压缩，根目录含 PG_VERSION 和 global/pg_control。禁止链接、恢复信号、运行中或复制中的目录。
- keys.json 仅含 TP_DATABASE_PASSWORD、TP_NATIVE_DB_PASSWORD、TP_NOTIFICATION_KEYRING_B64、METADATA_CREDENTIAL_KEYRING_B64、TP_NOTIFICATION_SMTP_ADAPTER_TOKEN、TP_NOTIFICATION_UNIPUSH_ADAPTER_TOKEN 和 TP_NOTIFICATION_WEBHOOK_ADAPTER_TOKEN 七个合成值，与副本匹配。
- admin.json 仅含副本中已有的合成系统管理员 email 和 password。邮箱域必须是 example.invalid。
- manifest.json 含 product=community、version=v1.4.9、architecture、backend（已核准的来源镜像摘要）、postgres=14、scope=sanitized-cold-pg、tenant（已存在且 id 与 tenant_id 相同的测试租户），以及 archive、keyring、admin 三个文件的 SHA-256。参看 config/native/isolated.py 的 source。未支持的版本、来源及额外参数一律阻断。

```sh
umask 077
bash upgrade.sh --isolated-install plan "$JOB" "$COPY" "$MANIFEST_SHA256"
bash upgrade.sh --isolated-install status "$JOB"
bash upgrade.sh --isolated-install rehearse "$JOB" "$REVIEWED_PLAN_SHA256"
bash upgrade.sh --isolated-install execute "$JOB" "$REVIEWED_PLAN_SHA256"
bash upgrade.sh --isolated-install recover "$JOB" "$REVIEWED_PLAN_SHA256"
```

JOB 必须是尚不存在的目录。复核 plan.json 后才可预演。预演核对来源、架构、安装文件和镜像，恢复独立卷，执行原生迁移、凭据长度和会话代次检查，启动内部网络上的服务，登录读取旧租户。执行只在同一目标增加一名测试租户，重启后验证新旧数据和身份回执。已写入后重试按合成邮箱查找，禁止重新导入旧快照。状态和目标保留供复查。recover 仅在启动阶段或已授予测试写权后恢复当前目标。复制或迁移中断须保留现场，检查后使用新任务。此程序不会自动清理、替换原服务、转发端口或接生产流量。

内部网络无宿主端口，不挂宿主 Docker socket。检查默认插件注册、内部接口、调度和端口不等于已验证可选插件或真实投递。未覆盖 TDengine、原 Redis 待处理业务、外置文件、单独插件卷和外部密钥。缺失时不准正式切换。--isolated-docker 仅为一次性合成 SQL 和断连测试，不能代替此流程。

## 旧调用和恢复

| 原调用或状态 | 候选行为与操作 |
| --- | --- |
| 空目录新装 | 保留原一行安装入口和端口参数。检测到已有 Compose 或 .env 时停止。预置 .env 的目录也需人工核实，不能删文件后强装。 |
| bash upgrade.sh | 不再自动下载最新版本。先确认来源、目标和受信任的发行公钥。 |
| 同版 v1.4.11 维护 | 在已有安装目录中设置 TP_RELEASE_TRUST_ROOT 指向独立核准的公钥文件，运行 bash upgrade.sh v1.4.11。必须有匹配的签名发行清单。保留原更新事务锁、撤销列表和 ThingsVis 数据源检查。要求 Compose 可完整渲染、原项目容器仍在、镜像与服务对应且没有覆盖。 |
| v1.4.9 到 v1.4.11 | 只支持上文的脱敏冷副本和隔离命令。预演与执行复用经核对的计划摘要，不触碰原安装。 |
| 其他版本、定制镜像、未签名同版维护 | 拒绝更新。保留当前安装和原备份，先补齐匹配的发行来源与迁移证据。 |
| granted | 已允许隔离目标写入。先检查目标状态，使用原任务和摘要 recover，按合成账号核对是否已写入。 |
| written | 已有写入回执。不要恢复旧卷。检查服务状态和 Docker 负载，等进程退出后再用 recover 重试重启。 |
| restarted 或 verified | recover 只复查服务和新旧身份回执，拒绝重新预演。 |

原任务使用原版本的候选脚本。脚本变动会改变计划校验结果，不能以新文件直接接管旧任务。锁冲突时等待持锁进程结束，不要删除锁文件。


## 合成身份与故障测试

原库已经保存插件注册时，启动初始化不会覆盖旧认证信息。三个合成适配器令牌各不相同，必须匹配已脱敏冷副本中的已有注册。以前只含四项的测试密钥文件不能继续使用。重新制备并独立复核清单，保留旧介质。不得从线上复制凭据。系统管理员的通知插件查询会触发三个默认适配器的健康探测。仅接受 healthy 或明确的 unconfigured。后者表示服务可认证但未配置投递渠道，两种状态都不证明投递成功。其他状态拒绝继续。

写入回执落盘后只重启后端，不连带重启前端。recover 发现只有调度器退出且退出码为 1 时，还需核实镜像、脚本、隔离网络、入口和最近的请求失败日志。遇到 OOM、其他退出码、未知原因或多服务停止时保持阻断。恢复后必须看到新的调度时间戳并重新检查服务及新旧回执。

开发仓中可对已验证的独立合成项目运行 `python3 -B tools/check_upgrade_runtime.py "$JOB" "$REVIEWED_PLAN_SHA256"`。此测试会创建禁用设备，暂停该项目调度器，创建只含等待步骤的一次性场景，再重启后端并恢复调度器。它不创建控制步骤或真实通知。不要对已有业务安装运行。复查每个幂等请求的设备 ID、停写期间的到期状态、恢复后是否只产生一条执行记录及默认插件返回状态。

`status` 中的 `phase=verified` 只表示在当时完成隔离安装和新旧回执检查。它不会授予业务切换权。业务复测另按任务保存每次独立的 `runtime-*.jsonl`。缺少结束标记、状态变化、健康异常、未配置或场景无终态时，复测不得通过。后一次检查不覆盖前一次异常。原安装标记不表示持续健康，任何本地测试都保持 `business_acceptance=blocked` 和 `delivery=false`。

仅连续查询五轮原 API 的插件状态可在上述工具命令后加 `--health`，该模式不暂停调度或创建设备。它也不能证明通知已送达。

常规 Compose 调度器使用 `unless-stopped`。隔离副本强制 `restart=no`，便于保留进程异常，须显式执行同一计划的 `recover`。恢复后用 `python3 -B tools/check_upgrade_runtime.py "$JOB" "$REVIEWED_PLAN_SHA256" --recovery` 只读复核上述唯一合成场景。要求运行中的调度器产生新心跳，前后两次核对同一租户、规则、触发及运行标识。过期且零步骤会报告 `expired_without_execution` 并返回 2，不能记作执行成功。缺失、重复、未完成或仍有待执行计时器都阻断。

`python3 -B tools/check_isolated_smtp.py` 在独立内部网络上用本地镜像和一次性 TLS 接收器检查 SMTP 适配器。只验证合成请求到模拟收件端，不验证已安装项目的发送策略、真实邮箱或其他渠道。

在上述项目恢复后使用 `--positive` 单独检查有效期内的调度。该模式先确认原场景引用的是未激活、已停用且没有运行实例的合成设备，再新建一条只等待一秒的独立场景和一次性计划。该场景只允许创建一次，原有触发与运行记录不变。检查到期后 API 只返回一次完成、数据库运行成功且只有一步，再核对下一轮心跳和记录一致性。这个结果不会消除先前的阻断。

### 隔离计划签名和运行诊断

计划具备签名时，从安装器根目录执行下列命令。OP 仅允许 rehearse、execute、recover。JOB 为当前用户独占的绝对路径，权限 0700。由独立可信渠道提供公钥文件的 SHA-256。签名覆盖 JOB/plan.json 的原始字节，沿用发行清单的 P-256 和 SHA-256 分离签名验证。换行变化也需要重新签核。

```sh
python3 -B tools/check_signed_plan.py "$OP" "$JOB" "$SIGNATURE" "$PUBLIC_KEY" "$PINNED_KEY_SHA256"
```

验证通过后仍走原摘要固定的隔离命令。工具不会生成信任根或签发正式许可。原摘要入口保留，单独使用该入口不能证明已签名。新装命令及发行锁保持原样。

调度请求失败时仅记录错误类别和 wget 退出码，调度进程退出 1。隔离项目 restart=no，排查后走 recover，常规项目按 unless-stopped 处理。恢复后检查进程、新心跳、同一有效等待任务的 API 与数据库终态和步骤数。same_task 仅记录该项，插件必须另外检查实际健康和模拟接收结果。unconfigured、unhealthy 或未知状态均阻断整体通过。禁止为通过检查接通外部渠道。

### 一次确认的试用入口

见 [社区版升级试用包](trial.md)。旧冷副本契约继续兼容。原生 API 建户时管理员 UUID 与 8 位租户号不同，新清单可显式携带 owner。迁移时要求该租户仅有一个管理员且与 owner 匹配，恢复后的 API 仍须同时核对两者，禁止改写归属。受信构建机在安装器仓库执行 `python3 -B tools/build_trial.py "$NEW_DIR"`，使用已验的 v1.4.9 发行提交和本地 ARM64 镜像，生成独立试用目录。交付前另行固定、核验整个归档的摘要。
