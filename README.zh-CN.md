# 软件制品迁移与恢复工具包

[English](README.md) · [存储格式和故障处理](docs/design.md)

这是一套在本地运行的命令行工具。它可以从一个静止的导出目录生成快照，在源仓库离线时恢复到另一个目录，并精确找出缺失或损坏的文件。第一版支持按 Maven 坐标选择需要修复的版本。

## 先跑一次故障演练

解压后打开终端，进入含有本文件的项目根目录。需要 Python 3.10 或以上版本，不需要安装第三方 Python 库。以下命令要求使用一个尚不存在的目录，每次重跑时换个目录名即可。

```sh
python3 -m artifact_toolkit demo drill
```

打开 `drill/report.html`，点右上角的「中文」，再切换「修复前」和「修复后」。`drill/drill.json` 记录了每一步的测量值。整个演练只使用工具新建的样例目录，不用公司账号、凭证或项目文件。

如果本机有 JDK 17 或更高版本，可以再运行这个版本。

```sh
python3 -m artifact_toolkit demo drill-java --modules 120 --java
```

这条命令生成 120 个模拟模块和 600 个文件，创建快照后移除临时源目录。它先恢复一个模块，再继续剩余迁移，接着模拟一个 JAR 内容损坏和一个 POM 丢失。工具按坐标修复前者，再恢复后者。测试成功时会看到如下输出字段。

| 字段 | 预期值 | 含义 |
| --- | ---: | --- |
| `files_verified` | 600 | 全部文件与原始快照一致 |
| `faults_detected` | 2 | 同时识别内容变化和缺失 |
| `repairs` | 2 | 只修改受影响的目标文件 |
| `repeat_writes` | 0 | 重跑没有重复写入 |
| `java` | `Scale.convert(6) = 42` | Java 客户端实际调用了恢复后的示例类 |

Java 验证只运行内置样例。它没有执行 Maven 完整构建，也没有从网络下载依赖。演练结果对应本地合成数据。

## 迁移前只读预检（0.2 开发版）

完成上面的演练后，可以先用合成样例估算容量，无需创建新备份库。以下命令不会创建目标目录。请把报告保存在源目录和目标目录之外，并使用新的文件名。

```sh
python3 -m artifact_toolkit preflight drill/destination --target new-copy
python3 -m artifact_toolkit preflight drill/destination --target new-copy --html > preflight.html
```

打开报告后可切换到中文。预检会显示去重后的对象大小、校验异常、目标文件冲突、需要补齐的文件、预计写入和隔离的字节数。目标路径不存在时按空目录处理，请核对路径。省略 `--target` 可只评估源目录。

- `ready` 退出码为 0。只缺文件时可继续，仍需核实可用空间和写入权限。
- `review` 或 `blocked` 退出码为 1。前者需要人工检查冲突或额外文件，后者需要先修正源目录中的校验问题。
- 扫描失败返回 2。仅在本地排查时加 `--details 20`，诊断信息可能包含敏感路径。

默认 JSON 和 HTML 省略路径、文件内容和摘要值。分享前请确认文件数量和大小可以公开。见[预检说明与复现实验](docs/preflight.md)。

## 不接触真实项目，也可以手动试一次

在第一次演练完成后，把生成的 `drill/destination` 当作另一份独立的测试数据。以下命令适合 macOS 或 Linux 的终端。

```sh
SID=$(python3 -m artifact_toolkit snapshot drill/destination backup --id-only)
echo "$SID"
python3 -m artifact_toolkit check backup "$SID"
python3 -m artifact_toolkit restore backup "$SID" restored
python3 -m artifact_toolkit restore backup "$SID" restored --apply
python3 -m artifact_toolkit verify backup "$SID" restored
```

保持备份库和目标目录独立。完整迁移到另一台机器时，复制整个 `backup`，并从独立保存的记录取得原先的快照 ID。没有 `--apply` 的恢复命令只预览。已有文件内容不同时，默认拒绝整批写入。

如需修复指定版本，请先预览差异，再决定是否替换。以下恢复动作会把内容冲突的原文件保存在 `backup/quarantine/` 下，不会删除多余的文件。

```sh
GAV=org.example.fixture:fixture-0000:1.0.0
python3 -m artifact_toolkit restore backup "$SID" restored --gav "$GAV"
python3 -m artifact_toolkit restore backup "$SID" restored --gav "$GAV" --apply --repair
python3 -m artifact_toolkit verify backup "$SID" restored
```

`verify` 返回 1 代表有差异，返回 2 代表输入错误、校验失败或操作受阻。意外中断后可重跑原命令。工具会重新验证并跳过内容正确的文件，按文件恢复，不支持文件内部断点续传。

## 使用边界

请先在独立测试目录验证。从真实仓库获取数据之前，确认有权使用这份导出，并在整个操作期间停止其他写入。备份库存放明文数据。不要公开上传真实制品、快照清单、错误日志、凭证或隔离文件。

当前版本不直接连接线上制品库，不迁移权限或索引，也不解析传递依赖。迁移到具体产品时仍需按该产品的导入方式完成后续步骤。样例数据和本地演练不能证明外部使用或生产性能。

## 反馈演练结果

在 GitHub 新建 issue 时选择 **Recovery drill feedback**，填写工具版本、运行环境、复现命令和合成样例的汇总结果。请勿上传真实制品、内部路径、凭证或客户信息。可参考 [v0.1.0 验证记录](docs/release-v0.1.0.md)。
