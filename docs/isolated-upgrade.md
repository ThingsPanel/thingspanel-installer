# Linux Docker 社区版隔离副本

本入口只接受独立、可信、已脱敏的社区版 v1.4.9 PostgreSQL 14 冷副本，在全新 Compose 项目和全新卷上使用 v1.4.11 镜像。需要本机 Unix Docker context、Compose v2、Python 3.10 以上与 PyYAML、OpenSSL 和已核准的本地镜像。运行前用独立渠道核对安装器、备份清单和所有镜像摘要。plan 输出的校验和仅作本地复核，不能替代正式独立签核。禁止使用来自未知来源的 PostgreSQL 数据目录。

使用本候选安装器的干净目录。COPY 为当前操作员独占的私有目录，仅包含以下四个普通文件。不要复制线上账号、授权或密钥。测试来源必须已停止，并由制备方验证旧长连接断开、重连被拒、原服务不会自行重启。此命令从不访问来源实例。

- pg.tar 是干净停库后的完整 PGDATA，无压缩，根目录含 PG_VERSION 和 global/pg_control。禁止链接、恢复信号、运行中或复制中的目录。
- keys.json 仅含 TP_DATABASE_PASSWORD、TP_NATIVE_DB_PASSWORD、TP_NOTIFICATION_KEYRING_B64 和 METADATA_CREDENTIAL_KEYRING_B64 四个合成值，与副本匹配。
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
