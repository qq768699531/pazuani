# 引导与设置：实现

**更新：** 2026-12-11 · [设计](design.md) · [检查](testing.md)

三个独立场景分别是 [pre_login.tscn](../../../content/screens/pre_login.tscn)、[home.tscn](../../../content/screens/home.tscn) 与 [secondary_interface.tscn](../../../content/screens/secondary_interface.tscn)，共用可观察通信界面的表现组件。职责边界见 [框架架构](../../ARCHITECTURE.md)。

[reference_interface.gd](../../../content/components/reference_interface.gd) 显示原版加载图像、窗口和按钮，按类别展示不同的已确认范围说明。进入游戏前及次要界面默认显示错误层，主界面仅显示加载层；这只是检查布局，不代表已确认原版进入条件。

本地按钮仅切换预览状态或返回目录，没有网络请求、账户状态、保存数据或玩法。猫形图案保持静态；原作动画时序与完整主页未实现。

[loading_progress.gd](../../../game_logic/loading_progress.gd) 为通信预览提供独立计数模型；调用方须在已知加载活动时提供真实待处理数量，并在对应周期结束时清零。状态变化信号是本项目的接入方式；当前预览不提供请求数量，也不将零值当作真实加载结果。

[asset_manifest.json](../../../content/art/asset_manifest.json) 记录已确认原图用途及用户授权。现有字体依附带的 SIL Open Font License 1.1 使用，补齐当前中文和日文界面字形。
