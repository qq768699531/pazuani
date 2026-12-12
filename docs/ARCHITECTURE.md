# 项目约束与运行

- 不以兜底掩盖问题，只修复根因；Godot 错误使用引擎原生错误信息推送，不自定义错误信息。
- 优先用清晰的结构和命名表达意图，必要时以精炼注释说明非显然原因；文档保持精简。
- 注释使用中文；项目函数调用层级不超过三层。
- 引擎层包含动画逻辑，保留已有动画实现与资源。
- 使用 Godot 原生机制；不推定原版规则、场景转场或服务契约，仅使用已确认授权的素材。
- Godot 4.7.2 是当前框架基线，不代表全游戏移植完成。

独立账号服务使用 Python 标准库，在 `server\account_service` 中设置 `PAZUANI_LISTEN_URL` 和 `PAZUANI_ACCOUNT_DB` 后运行 `python app.py`。监听 URL 必须是带显式端口、不含路径的 IP；数据库路径必须显式指定。服务没有内置 TLS 或登录限流，云端运行必须由反向代理提供 HTTPS 和登录限流，并通过防火墙禁止直接访问后端 HTTP 端口；数据库文件也需要限制访问。

此账号服务、原生登录界面及衔接均为新建，不代表原版协议或画面；界面默认日文，文本由 Godot 翻译资源管理。客户端通过项目设置 `network/service/base_url` 或环境变量 `PAZUANI_SERVER_URL` 指定服务；HTTP 仅允许回环地址，远程必须使用 HTTPS，回环地址指运行客户端的设备。Android 导出时须启用网络权限。Web 跨源部署时，服务端通过 `PAZUANI_GAME_ORIGINS` 指定逗号分隔的游戏来源（精确到协议、域名和端口），仅允许 HTTPS 或回环 HTTP。旧 Godot TCP 骨架不提供账号服务。

## 自建游戏服务 v1

此服务是早期原型，不是原版协议实现，也不能供原版 APK 直接使用。后续客户端需要的原版接口尚未完成；以下仅记录已有原型，不作为最终服务契约。

在启动账号服务前，将 `PAZUANI_GAME_SEED` 设置为种子 JSON 的路径；`example_seed.json` 仅为测试数据。未设置时账号服务仍可使用，游戏接口返回 503。种子中的 `characters`、`initial_team`、`stages` 均为非空且不重复的标识列表，初始编队必须属于角色列表。各账号首次访问时获得全部种子角色、初始编队和首个关卡；胜利解锁下一个关卡，失败不推进。这些都是自建规则，不是原版事实。种子在启动时加载；不要删除或重命名已有存档引用的标识，服务会拒绝不兼容的存档。

本机 PowerShell 启动示例（先切换到账号服务目录）：

```powershell
$env:PAZUANI_LISTEN_URL = "http://127.0.0.1:8765"
$env:PAZUANI_ACCOUNT_DB = "$HOME\pazuani.sqlite"
$env:PAZUANI_GAME_SEED = (Resolve-Path .\example_seed.json).Path
python .\app.py
```

使用同一数据库和种子重新启动即可恢复数据；运行 `python -m unittest -v test_game_service` 可执行本地接口与启动测试。端口占用时须选择空闲端口。手机与服务端同网时，应配置监听地址及防火墙，并通过提供可信 HTTPS 证书和登录限流的反向代理访问，在客户端填写电脑的局域网地址和代理端口；不要把本机的 `127.0.0.1` 当作手机地址。也可在开发时通过 USB 的 `adb reverse` 将手机回环端口映射到电脑回环端口。以上手机连接方式尚未经实机验证。

JSON 请求使用 `Content-Type: application/json`；除注册和登录外均使用 `Authorization: Bearer <token>`。响应为 JSON，错误体为 `{"error":"..."}`。

| 方法和路径 | 请求与响应 |
|---|---|
| POST `/api/v1/accounts` | `{"username":"player","password":"password123"}`；201 返回 `account_id`、`username` |
| POST `/api/v1/sessions` | 同上；200 返回 `account_id`、`username`、`token` |
| GET / DELETE `/api/v1/session` | 查询账号 / 注销；注销成功返回 204 |
| GET `/api/v1/home` | 返回 `characters`、`team`、`unlocked_stages`、`cleared_stages` 和 `active_battle` |
| PUT `/api/v1/team` | `{"team":["local_character_1"]}`；返回更新后的 `team` |
| POST `/api/v1/battles` | `{"stage_id":"local_stage_1"}`；201 返回战斗 `id`、`stage_id` 和开始时 `team` |
| POST `/api/v1/battles/{id}/result` | `{"outcome":"win"}` 或 `{"outcome":"loss"}`；返回战斗标识、结果及更新后的解锁和通关列表 |

一个账号同时只能有一场未结算战斗；主页返回其标识以便中断后恢复。同一结果可重复提交并返回原响应，不同结果返回 409。状态与账号保存在同一 SQLite 数据库中。结果由客户端提交，服务不验证战斗过程，不适用于不可信客户端或竞技场景。账号旧路径保留，与版本化路径使用同一状态。

离线客户端声明包含主页响应的 `pp` 和 `bgno`，也包含主页及战斗等请求路径，但尚不足以确定完整请求、认证和响应行为；因此没有声称支持原版 APK，亦未开放猜测的旧接口。游戏内容、战斗规则及其余原版服务行为仍待核实。

## 已核实的原版请求

版本检查使用 `GET /~app03/v63000/request_app_version.php`，响应正文含整数 `app_version`。原版传输使用 UTF-8、RC4、Base64 和 HMAC-SHA1；响应解密后依次为签名、响应头、响应正文，以换行分隔。携带数据的请求使用 `data` 表单字段，签名开启时还携带 `signature`。存档检查和创建仅在以下本地测试模式提供有限实现；认证、主页及战斗等接口和状态变化仍未完成，不能据此认定 APK 可玩。

启用版本检查时须同时设置 `PAZUANI_ORIGINAL_CIPHER_KEY_FILE`、`PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE` 和 `PAZUANI_ORIGINAL_APP_VERSION`。前两项指定包含原始密钥字节的本地文件；不要将密钥或密钥文件提交到仓库。版本号是本地服务的配置，不代表已知的原服务器配置。未配置时版本请求返回 503；仅配置部分项目或密钥为空时服务拒绝启动。

访问日志仅记录方法、状态码及少量已确认的固定路径；其他路径记为 `<other>`，不记录查询参数、请求正文或凭据。

## 原版存档接口的本地测试

设置 `PAZUANI_ORIGINAL_LOCAL_TEST=1` 才启用存档检查与创建，必须监听 `127.0.0.1:53164`；未开启时这两个接口返回 404。仅接受回环客户端，拒绝带 `Origin` 或非回环 Host 的请求。此模式不验证 Mobage、账号或会话，只适合受信任的本机测试，不可通过代理暴露给其他设备或网络。

两个原版路径均接收签名的加密表单。检查请求使用 `user_id`；创建请求还包含整数 `character_id` 和字符串 `inviteCode`。本地测试状态按传入的 `user_id` 分开保存：不存在返回 `result: 0`，存在返回 `result: 1`；创建成功返回空对象并记录所选角色，同一用户重复创建不覆盖。客户端只确认 `result > 0` 表示存在，创建只确认成功响应头；具体数值、创建正文、重复创建策略和存档内容均为本地测试选择，不是已确认的原版服务端规则。

该模式也提供原版临时凭据 GET 和令牌凭据 POST 路径：二者返回本地 `session_id`，临时响应另带空字符串 `oauth_token`，以通过客户端的非空引用检查；它是占位值，不是 OAuth 凭据，不创建真实会话。令牌请求仍使用签名加密表单，包含字符串 `verifier`、`session_id`、`user_id` 和 `device_id`；此模式不验证它们的认证意义。会话值和空占位均为本地测试选择，不是原版认证实现。主页和战斗仍未实现，不能据此认定 APK 可玩。

本地模式也接收设备状态上报的签名请求并返回空对象，不执行设备状态校验或保存设备标识；这是本地测试选择，非原服务端规则。

本地测试身份可通过 `GET /local/test-session` 取得，返回的 `user_id` 为 `"1"`，`session_id` 为 `"pazuani-local-session-1"`。这是客户端和服务端约定的固定测试标识，不是认证凭据，也不代表原版会话；业务接口不验证该值。

## 离线本地身份

这是自建的离线身份机制，不是 Mobage 认证，也不生成或重放 Mobage 凭据。设置 `PAZUANI_LOCAL_IDENTITY=1` 后启用；仅允许回环地址监听和回环客户端，拒绝带 `Origin` 的请求。未启用时本地身份接口不可用。

使用 JSON 请求：

- `POST /local/identities`：请求 `{"device_id":"设备标识"}`，返回 `user_id` 和 `local_token`。每次创建新身份；客户端须安全保存两者以便重启后恢复。数据库仅保存凭据和设备标识的摘要；丢失凭据无法恢复身份。
- `POST /local/identities/verify`：请求 `{"user_id":"本地标识","device_id":"设备标识"}`，在 `X-Local-Session` 请求头传入本地凭据。标识、设备和凭据匹配时返回 `{"valid":true}`，否则返回 401。
- `POST /local/sessions`：使用同样的请求和请求头，验证成功返回 201 和 `{"local_session_id":"本地会话标识"}`，失败返回 401。每次签发都会使该身份此前的本地会话失效。
- `POST /local/sessions/verify` 和 `POST /local/sessions/revoke`：请求包含 `user_id`、`device_id`、`local_session_id`，同样需要 `X-Local-Session` 凭据；校验或注销成功返回 `{"valid":true}`，失败返回 401。

本地标识是本地数据库生成的正整数十进制字符串，并由独立本地凭据识别；数值可能与第三方账号重合，但不关联或代表任何真实账号。`local_token` 是长期本地身份凭据；`local_session_id` 是服务端另行生成的本地会话标识，两者均为独立随机值，数据库只保存摘要。本地会话不自动过期，服务重启后仍有效；替换或注销后失效，可凭身份凭据和同一设备标识重新签发。丢失会话标识可重新签发，丢失身份凭据则不能恢复身份。

原版令牌响应的 `session_id` 已确认是字符串，但实际值格式、服务端校验及过期规则未知；本地会话不等于已证实的原版会话，也未接入原版业务请求。客户端能否使用此标识、保存凭据及附加请求头尚未验证，不能据此认定 APK 可玩。此机制仅供受信任的本机环境使用，不提供远程访问能力。
