# Windows 服务启动

将 `server` 目录复制到不随会话删除的位置，然后运行顶层启动脚本。脚本会在 `server` 的上一级目录创建 `runtime`、私有控制目录和日志；SQLite 数据库在首次启动时由 Python 内置 `sqlite3` 自动创建表，此后同一路径保存账号和游戏状态。无需安装独立 SQLite 服务或预先创建数据库文件，也不要删除、替换已有数据库。

账号会话令牌在运行时安全生成，只存储摘要；账号、游戏状态和日志都保存在 `runtime`，不提交到仓库。限制该目录仅授权用户和系统访问。

新闻、账号接口及游戏原型无需密钥文件即可启动。`original-cipher.key` 和 `original-signature.key` 是旧客户端协议的加密/签名密钥，不是 SQLite 凭据或 APK 构建签名；它们必须是与目标协议匹配的一对可信密钥。不要生成伪造值，也不要从备份恢复。默认不配置时服务正常启动，旧协议版本/签名接口明确返回 503；只提供其中一个密钥时拒绝启动。固定测试 APK 的签名流程不受影响。

资源目录是可选的：只有在 `runtime` 同时提供 `resource-root.txt`、`AssetList.txt`、`AssetListTutorial.txt` 及其引用的资源时，服务才发布资源清单与文件；三项配置必须齐全，否则启动报错。未配置时账号和新闻等路由仍工作，资源路由返回未找到。资源根目录仅读取，不连接原服务或支付。

需要使用自建游戏原型接口时，在 `runtime` 中提供 `game-seed.json`；不提供时账号接口仍可使用，游戏原型接口返回 503。种子格式参照 `account_service\example_seed.json`，不要重命名已有存档引用的标识。

完整请求诊断默认关闭。需要诊断时，在受限目录中预先创建空的 `runtime\private\requests.jsonl`，然后以 `-EnableDiagnostics` 参数运行 PowerShell 启动脚本，或者创建空的 `runtime\private\enable-diagnostics` 标记以供双击启动使用。该日志可能包含凭据，须严格限制访问并在使用后安全处理。已运行的服务不会因再次运行入口而更改诊断设置。

安装 Python 3.11 或更新版本，并在 `server` 目录运行 `python -m pip install -r requirements.txt` 安装 watchdog 文件监听依赖；SQLite 无需另装。双击该目录中的 `start_server.cmd` 启动唯一服务，新闻页面、账号、资源及游戏接口由统一入口组合并共用同一端口。窗口显示日志；关闭窗口不会停止服务。端口被其他进程占用时不会启动，重复运行入口不会创建第二个实例。默认回环端口为 `53184`，可用 PowerShell 启动脚本的 `-Port` 参数选择其他空闲端口。

独立看门狗使用 watchdog 监测服务代码和新闻页面，变更经防抖及语法检查后先停旧进程再启动新进程；看门狗本身和测试文件不触发重载。`runtime\private\service-watcher.stop` 标记会让看门狗停止服务并退出；停止成功后才删除标记，可再次双击启动。若存在残留停止标记，先确认服务已停止，再手动删除该标记。异常退出或启动失败不会循环重试；看门狗退出时其子进程也会被终止。系统重启后须自行再次启动。

在 `server` 目录运行 `python -m unittest discover -s test -t . -v` 可执行服务端测试。

服务功能取决于所部署的代码版本；完整请求诊断与测试账号全图鉴需相应服务版本支持。若启用测试账号的全图鉴显示，将账号标识单独保存在受限的 `runtime\private\collection-test-user.txt`；这不会授予库存角色。模拟角色参数不代表原版数据。
