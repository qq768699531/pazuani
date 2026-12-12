# 引导与设置：检查

**更新：** 2026-12-11 · [设计](design.md) · [实现](implementation.md)

## 已验证范围
- [x] 目录分别打开三类独立场景，退出预览返回目录。([test_framework_navigation.gd](../../../tests/test_framework_navigation.gd))
- [x] 本地重试关闭错误层并保留键盘焦点，说明未完成登录。([test_framework_navigation.gd](../../../tests/test_framework_navigation.gd))
- [x] 三类场景保留原图加载元素，所用中文、日文抽样字形可读取。([test_framework_navigation.gd](../../../tests/test_framework_navigation.gd))
- [x] 加载计数按两类待处理数量更新，保留峰值和已完成数量，重复输入不发出变化事件，周期清零。([test_loading_progress.gd](../../../tests/test_loading_progress.gd))
- [ ] 加载状态何时触发计数更新及清零、实际进度文字和服务数据。(未证实：当前没有接入真实加载流程)
- [x] 目录及三类场景在 720×1280、720×960、1280×720、2560×1080、1080×2340 的界面区域内，无越界控件且有焦点。([test_framework_navigation.gd](../../../tests/test_framework_navigation.gd))
- [ ] 完整原版登录、主页及游戏内其他界面。(未证实：当前仅可观察通信加载及错误画面)
- [ ] 原版错误按钮后续行为与加载动画时序。(未证实：目前按钮仅有标注清楚的本地预览动作)
- [ ] 真机及实体手柄操作。(未证实：目前为桌面运行与自动检查)
