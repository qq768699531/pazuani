# 角色与成长：检查

**更新：** 2026-12-12 · [设计](design.md) · [实现](implementation.md)

- [x] 当前、半程及下一阈值分别返回 0、0.5、1，超过阈值不超过 1。(test_experience_progress.gd)
- [x] 低于当前阈值保留负结果；间隔小于 1 返回 1。(test_experience_progress.gd)
- [x] 差值保留有符号 32 位回绕；转换及除法保留单精度。(test_experience_progress.gd)
- [x] 独立入口能运行；无效整数输入显式报错且不返回有限进度。(test_experience_progress.gd)
- [ ] 原版经验表与稀有度绑定、阈值查询、等级变化及界面进度。(尚未实现或观察验证)

本项检查不证明升级、成长消耗或奖励流程已经实现。
