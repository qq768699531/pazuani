# Windows 服务启动

将 `server` 复制到不随会话删除的目录，并在该目录创建 `runtime`。服务运行需要 `resource-candidate-53184.sqlite`、`original-cipher.key`、`original-signature.key`、`AssetList.txt`、`AssetListTutorial.txt`，以及包含资源绝对路径的 UTF-8 文件 `resource-root.txt`。确保只有一个服务使用存档。

将 `start_server.cmd` 和 `start_server.ps1` 放到包含 `server` 和 `runtime` 的同一目录，创建 `runtime\private` 和空的 `runtime\resource-candidate-53184.log`，并限制运行目录仅限授权用户和系统访问；密钥、存档、账号及日志不要提交或公开。目录中的资源根路径仅供读取，不连接原服务或支付。

需要使用自建游戏原型接口时，在 `runtime` 中提供 `game-seed.json`；不提供时账号接口仍可使用，游戏原型接口返回 503。种子格式参照 `example_seed.json`，不要重命名已有存档引用的标识。

完整请求诊断默认关闭。需要诊断时，在仓库外的受限目录中预先创建空的 `runtime\private\requests.jsonl`，然后以 `-EnableDiagnostics` 参数运行 PowerShell 启动脚本，或者创建空的 `runtime\private\enable-diagnostics` 标记以供双击启动使用。该日志可能包含凭据，须严格限制访问并在使用后安全处理。已运行的服务不会因再次运行入口而更改诊断设置。

安装 Python 3.11 或更新版本，并用 `python -m pip install -r server\account_service\requirements.txt` 安装监听依赖。双击 `start_server.cmd` 启动唯一服务，新闻页面和其他接口共用同一端口，不需要单独启动新闻模块。入口可放在部署根目录，也可直接从源码中的服务目录运行；运行数据均从部署根目录的 `runtime` 读取。窗口显示已有服务的日志；关闭窗口不会停止服务。端口被其他服务占用时不会启动，重复运行入口也不会创建第二个实例。当前联调配置只绑定 `127.0.0.1:53184`，设备端仍需由操作者配置原有的本地转发。

监听器使用 watchdog 监测服务代码和新闻页面，变更经防抖及语法检查后先停旧进程再启动新进程；监听器自身和测试文件不触发重载。控制目录中的 `service-watcher.stop` 文件会让监听器停止其服务并退出；停止成功后才删除标记，可再次双击启动。若存在残留停止标记，先确认旧服务已停止，再手动删除该标记。异常退出或启动失败不会循环重试；监听器退出时其子进程也会被终止。系统重启后须自行再次启动。

服务功能取决于所部署的代码版本；完整请求诊断与测试账号全图鉴需相应服务版本支持。若启用测试账号的全图鉴显示，将账号标识单独保存在受限的 `runtime\private\collection-test-user.txt`；这不会授予库存角色。模拟角色参数不代表原版数据。
