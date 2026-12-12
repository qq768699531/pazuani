# 角色与成长：实现

**更新：** 2026-12-12 · [设计](design.md) · [检查](testing.md)

[experience_progress.gd](../../../game_logic/experience_progress.gd) 接受实际累计经验和两个已知阈值，返回经验进度；不根据等级或稀有度生成阈值，也不改变角色等级。[test_experience_progress.gd](../../../tests/test_experience_progress.gd) 提供可运行入口，测试输入是构造用例，不是原版数值表。

[scalar_math.gd](../../../game_logic/scalar_math.gd) 提供与攻击属性共同使用的单精度保存和 32 位回绕运算；攻击属性行为保持不变。

仅接受有符号 32 位输入；非法输入显式报错并返回非数值，调用方不能当作有效进度。当前未接到角色界面、经验表、升级或奖励流程。
