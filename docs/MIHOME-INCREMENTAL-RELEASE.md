# MiHomeHub 18 插件增量发布

目标：在现有 51 条签名目录（48 接入插件和 3 基础插件）之后增加 18 条；既有条目、镜像、Agent 和信任公钥保持字节一致。新目录 69 条，版本 1.5.0，Release 为 plugin-connectors-v1.0.2。

## 发布输入

- `../release.tsv`：18 行 ID、中文显示名、说明，以 Tab 分隔。
- `../repos/thingspanel-plugin-<id>/`：每个独立公开仓库的干净 checkout，模板 `plugin-catalog-entry.example.json` 在仓库根目录。先完成 commit，再生成锁文件。
- `images/<id>-image-linux-amd64.tar` 与 arm64：共 36 个新镜像。必须同时提供一致的 Docker 和 OCI 清单，Linux 架构匹配，入口 `/app`，用户 `65534:65534`。复用现有 archive 验证，不放宽安全检查。
- 现有 v1.0.1 的 102 个镜像、2 个 Agent；只能从既有正式 Release 下载，校验签名目录中的 SHA-256。
- GitHub 既有 Secret `TP_PLUGIN_CATALOG_SIGNING_KEY`，仅在 Actions 临时文件使用；不获取、不复制到本地，不更换信任根。

## 准备并审查

在安装器目录执行（images 为汇总目录）：

```sh
python3 tools/build_incremental_connector_catalog.py prepare --plan ../release.tsv --repos ../repos --images ../images --lock packaging/mihome-release.json
```

锁文件记录每个独立仓库的 40 位 commit、模板哈希和双架构镜像完整元数据。任何未提交源码、架构错误、不安全镜像、非18条输入都会停止。锁文件应随本次安装器变更提交。不得手写或填假摘要。

本地审查可提取现有公开信任根，运行 build；不签名：

```sh
python3 -c 'import sys; sys.path.insert(0,"config/native"); import update; sys.stdout.buffer.write(update.PLUGIN_TRUST_PEM)' > /tmp/tp-plugin-root.pem
python3 tools/build_incremental_connector_catalog.py build --repos ../repos --images ../images --lock packaging/mihome-release.json --out ../candidate --installer-commit "$(git rev-parse HEAD)" --trust-root /tmp/tp-plugin-root.pem
```

## 签名、发布与激活顺序

1. 将18个源码仓库和固定提交公开发布。创建 installer 的 v1.0.2 草稿 Release，上传36个新镜像。禁止覆盖 v1.0.1 资产。
2. 将锁文件、增量工具和 `mihome-plugin-signing.yml` 提交至 main，执行此 workflow。prepare 从公开固定 commit 获取源码，校验102个原镜像和2 Agent，生成4份69条目录，补齐草稿资产。sign 作业使用原密钥签名并重新验签，输出 `signed-mihome-catalogs` artifact。
3. 人工或主发布流程将 artifact 的4个 JSON、4个 sig、2个 Agent 上传至同一草稿 Release；核对草稿包含138个镜像、2 Agent、8目录文件，共148资产。核对全部文件摘要与四份目录一致后发布 Release。
4. **先发布完整 Release，再激活目录**：用同一 artifact 的8份目录文件更新仓库 `plugins/connectors/`；保持 `plugins/` 原样。目录上线前必须确认所有138个镜像和2 Agent公开可下载，否则按需安装会失败。
5. 通过现有安装器目录刷新/Agent更新入口使运行实例取得新签名目录；资源中心应显示69条。用独立实例逐个安装18插件，确认表单字段、服务同步、插件在线、真实上报读取。仅目录出现、容器健康或模拟数据不能算真实设备验收。

## 回退与当前状态

发布前失败保留 v1.0.1 的全部公开目录和资产，不激活候选目录。发布后回退需要先保留现场配置与运行状态；签名目录有发布时间单调约束，不能假定直接复制旧目录即可完成已更新 Agent 的回退，应生成更晚时间且恢复原条目的新签名目录。

最终提交与36个新增镜像已由固定提交的独立快照校验，`packaging/mihome-release.json` 记录正式候选锁。4份候选目录在本地生成和验证；正式签名仍由GitHub Actions中的既有签名密钥完成。当前尚未推送、正式签名、发布或激活。

## 可重入的分步发布命令

下载工作流 artifact `signed-mihome-catalogs` 至 `../signed/` 后，`../images/` 应包含全部138个镜像。以下每一步都先验签四份目录及全部本地文件；远端已存在同名资产必须 SHA-256 和大小相同，冲突立即停止，绝不覆盖。

```sh
python3 tools/publish_mihome_release.py check --signed ../signed --images ../images --trust-root /tmp/tp-plugin-root.pem
python3 tools/publish_mihome_release.py upload --signed ../signed --images ../images --trust-root /tmp/tp-plugin-root.pem
python3 tools/publish_mihome_release.py publish --signed ../signed --images ../images --trust-root /tmp/tp-plugin-root.pem
python3 tools/publish_mihome_release.py activate --signed ../signed --images ../images --trust-root /tmp/tp-plugin-root.pem
```

`upload` 仅补齐缺失资产并核对远端精确148项。`publish` 核对后公开完整 Release，不标为安装器最新普通版本。`activate` 要求已公开、远端148项摘要全部一致，匿名 HEAD 检查每个下载地址成功，然后只将8份 JSON/sig 写入本地 `plugins/connectors/`；最后需 review、commit、push 才会触发站点激活。脚本不自动提交或推送。

安全审查：沿用现有 workflow 已引用的 `TP_PLUGIN_CATALOG_SIGNING_KEY` Secret 名；只在 sign 作业暴露该 Secret，prepare 可写草稿但无密钥。既有 HA/HTTP 资产名使用现有 `plugin_bundle._release_image_name` 映射（ha/http），不是直接拼 homeassistant/http-adapter。基线3插件没有 image_archive_size 字段，仍严格校验既有签名 SHA-256；新18插件额外锁定大小。工作流 YAML 解析、全部 shell 块 bash -n、Python语法、既有镜像验证2测试通过。尚未运行GitHub工作流，Secret真实存在及权限需Actions实际执行确认。

源码去重：16个新仓库根目录提供模板；`xiaomi` 复用 `thingspanel-device-connector-xiaomi/service-connector`，`go2rtc` 复用 `thingspanel-adapter-go2rtc/service-connector`。commit和干净状态校验都在既有仓库根执行，模板路径由受控映射锁定，不接受任意外部目录。

## 18项去重后的模拟预检

`python3 -m unittest discover -s tools -p test_incremental_connector_release.py` 已执行通过：先使用安装器内置生产公钥验当前4份正式基线，再用独立临时测试密钥、合成镜像和基线负载完成 prepare→build→4目录验签→148资产收集→模拟草稿首次上传与重复上传；并确认同ID覆盖、远端同名摘要冲突均被拒绝。原51条在每份候选中保持原顺序和完整字段一致。测试未上传GitHub、未使用正式密钥、未替换正式目录；它验证发布控制逻辑，不代表真实36镜像已完成验收。

2026-12-27 检查远端 installer/main 与本地基线同为 `7cf2ae2f88c7c2f3088079a92ff1e3833a95216b`；既有目录中的 xiaomi/go2rtc 均未占用，因此18项增量没有ID冲突。

## 原版制品和安装器激活复核

原生产 Release 为 `plugin-connectors-v1.0.1`（公开、非预发布，2026-12-26T07:09:19Z 发布）。原102镜像和2 Agent 的实际汇总位置为本次工作区 `../dist/official/images/`，核对记录在 `../checks/baseline-assets.json`。同名本地包只有 SHA-256 与四份正式签名目录一致才可复用；不一致的本地新版本不能代替已签名原包。

不需要修改 `config/native/update.py`、信任公钥或 `PLUGIN_HELPER_PROFILES`：当前 updater 已调用 `stage_plugin_bundle(..., connectors=True)`；现有 `tools/connector_bundle.py` 从 `https://install.thingspanel.io/plugins/connectors/` 取签名目录，镜像与 Agent 的下载 Release 根据目录 `release_tag` 动态选择。现有第一组 helper 哈希均已核对与文件一致。此批只新增发布工具和8份最终签名目录，既有 helper 未改，入口脚本的 updater pin 无需变化。

不能修改/覆盖原 v1.0.1 Release；用完整新 v1.0.2 Release 承载138镜像和2 Agent，然后替换 `plugins/connectors/` 的8份目录并推送站点源。运行实例还需通过现有安装器更新流程刷新签名 bundle；单独发布 GitHub Release 不会自动刷新运行实例。

## 从本地固定提交准备源码

原工作区可能有不应发布的说明文件修改（如 stategrid-power 的 `.gitignore`、`RESULT.md`）。预检工具从本地已有 Git 对象创建独立 detached clone，不复制任何未提交内容、不访问网络、不修改来源仓库：

```sh
python3 -B tools/preflight_incremental_connector_sources.py --plan ../release.tsv --repos ../repos --images ../dist/official/images --out ../checks/source-preflight17
```

默认跳过等待最终合并的 xiaomi。它对其他17项检查固定HEAD模板、双架构安全元数据，使用 `GOPROXY=off` 离线重编译，并与镜像层 `/app` 的SHA-256逐字节对照；再执行离线Go测试。输出每仓日志和 `report.json`。模板不满足生产规则时仍独立检查镜像和测试，再以失败报告阻止签名。它不会生成最终18项锁文件。

收到最终小米提交后，用新的输出目录及参数 `--skip`（后不加ID）验证全部18项，再将 `prepare` 的 `--repos` 指向该输出的干净 `repos/`，而不是带未提交说明文件的原工作区。既有快照遇到HEAD变化会拒绝复用，须用新输出目录重新固定版本。

Agent动态加载策略已检查：`validDelivery()` 使用通用ID、哈希、架构、大小和Release标签校验，不含48插件白名单。将生产补丁中的原函数和原正则原样提取到隔离测试，18个新ID全部被接受，非法路径ID被拒绝，记录 `../checks/delivery-policy-review.json`。这项检查不等同于运行实例的安装或真实硬件验收。

## 最终候选锁

最终源码锁包含18项，xiaomi固定 `33fe537459abcde79ac23915a352c33586f6ef5b`，roborock-lan固定 `ebefb6ea90879a14e21d3e9cb306b46c65782631`。来源仓库和精确commit公开链接均已核对。最终18项离线预检使用干净本地clone，不含原工作区未提交文件；36个/app与固定源码重建一致后才生成锁。4份正式候选目录保持原51条和原Agent完全不变，合计69条、148个发布资产。

本地为发布器做的签名自检仅使用临时测试密钥并在临时目录进行，测试签名不会写入候选输出或提交。GitHub Actions执行前，须将本地分支合并到main、创建完整新镜像草稿Release，再调用 `mihome-plugin-signing.yml`；正式信任根与密钥沿用现行生产配置。
