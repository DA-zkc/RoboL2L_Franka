# 输入输出样例说明

这些文件是连贯的格式/协议测试样例，全部 `example_only=true`。证据、catalog readiness、布局数值、哈希和 `/__examples_only__/` 路径均为合成 fixture，不是真实已运行任务或测量。生产加载器必须拒绝 example_only=true 的交付；哈希不是对应真实文件的摘要。真实资产来源引用用于说明来源关系，不代表这些组合已验证。

01 为五类输入：当前可构建的三个fixture family中，一个未覆盖的 F01，已有 9/15 guided 缺口的 F03，以及 15/15 但耗时较多的 F09；三种用途因此各一项。其余10类在这个小型格式样例中为candidate_only且未覆盖；真实系统须完成13类能力门，不能把不可用当已覆盖。03 一次提出三个不同 family 的完整任务。05 展示 F03 跨来源 can＋开放篮子的 config，参数来自明确标注的 fixture profile。06 展示缺物理适配时 skip。07 的 IK 有限搜索失败记 unknown，1001 不进入 08 的通过集合；08 在 19 个通过者中随机保留 15 个，所有引用仅为格式示意。09 是确定性构建器输出，10 是冻结后交付格式。

11 是与05配对的完整generator输入，显式给出冻结资产/部件、profile和每个可选择数值的范围；这些同样仅为fixture。

完整 JSON Schema 在上一级 `contracts.schema.json`。schema 之外的必检规则在 `schema-rules.md`；生产还必须解析所有真实引用、校验哈希、验证物理与重开。不得直接用这些 examples 启动 Player。
