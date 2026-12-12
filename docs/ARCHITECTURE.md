# 框架架构

**更新：** 2026-12-11 · [游戏设计文档](GDD.md)

本文描述还原项目自身的组织方式，不推断原版游戏采用相同的内部层次。

## 职责划分
| 层次 | 职责 | 当前范围 |
|---|---|---|
| 引擎层 | Godot 项目设置、主场景、生命周期与场景装载 | 维护界面节点容器，并按界面标识切换场景 |
| 游戏逻辑层 | 应用流程，以及后续确认过的游戏规则 | 选择初始预览目录并转发目录发出的预览请求 |
| 游戏内容层 | 界面场景、表现，以及后续确认过的游戏数据 | 一个预览目录、三类独立界面、共用通信界面、已确认的图标和界面图像；保留早期占位页，不含玩法 |

## 启动流程
项目配置的主场景实例化应用流程节点。逻辑层请求显示框架目录；引擎层根据本项目的界面标识装载场景实例，并替换界面容器中的当前子场景。这个目录及其链接仅用于检查预览，不能代表原版场景顺序或转场条件。

## 预览交互
目录提供进入游戏前、游戏前主界面、游戏中次要界面三个独立入口，均可返回目录。每类使用相同的已观察通信界面，但有独立的用途和未知范围说明。主界面入口只显示目前观察到的加载状态，不补造主页菜单；进入游戏前的入口不实现或模拟平台认证。

错误层支持本地显示、隐藏及返回目录；重试只关闭预览弹窗，不进行连接或登录。便利导航及按钮替代动作始终标注为开发预览，不代表原版转场或服务结果。页面打开及关闭错误层后均设置可操作的键盘焦点。

## 游戏界面覆盖
原作主要场景和界面范围见 [游戏设计文档](GDD.md#主要场景与登录)。当前三类 Godot 场景是用户要求的项目组织方式，不表示原作有相同的场景划分。可见通信元素使用原图；错误文字以现有授权字体排版，加载图案不擅自添加未经确认的动画时序。

外层使用容器和固定比例适配，内部保留通信界面的参考比例。自动检查覆盖竖屏、较短竖屏及横屏；原作是否支持横屏并未因此得到确认。

## 边界
- 使用 Godot 原生项目、节点、场景和资源机制；不引入第三方游戏框架或自定义引擎抽象。
- 三层仅划分本项目职责，不对应或推断原版内部结构。
- 不把界面清单顺序当成运行时导航顺序；每条转场须有独立的原版依据。
- 仅接入用户确认有权使用且用途有依据的游戏资源；其他素材在用途确认前不导入。
- 当前基础不实现玩法规则，也不接入在线服务、账号系统或持久化。
- 当前框架基线为 Godot 4.7.2；本里程碑不代表完成全游戏引擎迁移，也不作最终引擎定案。

## 当前文件
- 引擎入口与场景切换：[app_bootstrap.gd](../engine/app_bootstrap.gd)、[bootstrap.tscn](../engine/bootstrap.tscn)。
- 初始流程与预览导航事件：[app_flow.gd](../game_logic/app_flow.gd)。
- 目录与三类独立场景：[framework_index.tscn](../content/screens/framework_index.tscn)、[pre_login.tscn](../content/screens/pre_login.tscn)、[home.tscn](../content/screens/home.tscn)、[secondary_interface.tscn](../content/screens/secondary_interface.tscn)。
- 共用预览界面：[framework_preview_screen.tscn](../content/components/framework_preview_screen.tscn)；可观察通信界面：[reference_interface.tscn](../content/components/reference_interface.tscn)、[reference_interface.gd](../content/components/reference_interface.gd)。
- 游戏应用图标：[app_icon.png](../content/art/app_icon.png)；来源与使用权记录：[asset_manifest.json](../content/art/asset_manifest.json)。
- 通信加载和窗口图像：[UI_loading.png](../content/art/UI_loading.png)、[UI_subWindow.png](../content/art/UI_subWindow.png)；只接入用途已确认的图像。
- 预览中文字形：[Noto Sans SC 子集](../content/fonts/NotoSansSC-UI-Subset.ttf)，依 SIL Open Font License 1.1 附带授权文本。
- 交互回归测试：[test_framework_navigation.gd](../tests/test_framework_navigation.gd)。
