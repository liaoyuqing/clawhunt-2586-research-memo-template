# 标杆研究备忘录模板与公开来源登记规范（S1-RES-001）

为「行业与标杆研究」模块提供一套可直接套用的研究备忘录模板、来源登记表、来源分级与引用规则，并附一份按模板填写的示范备忘录与**可机器校验**的检查器。全部产物是纯文本（Markdown / CSV / Python），无第三方运行时依赖。

## 目录结构

    templates/research-memo-template.md     备忘录模板（五章 + 六环节 + 三张带字段的表）
    templates/source-register.csv           来源登记表（8 列表头 + 9 行示例来源）
    docs/source-grading-and-citation.md     8 个平台模块 + A/B/C 分级判定 + 引用规则 + 禁止事项
    examples/memo-coworking-brand.md        示范备忘录（WeWork 中国，1166 字）
    scripts/validate.py                     校验器，逐条断言 AC1-AC4 并实测链接
    tests/test_validate.py                  pytest：正例 5 条 + 负例 18 条
    docs/checks/ac-states.log               逐 AC 的状态日志（机器可读）

## 环境与依赖

- Python 3.9 及以上（脚本只用标准库：`argparse` / `csv` / `json` / `re` / `urllib`）。
- 跑测试需要 `pytest`（`python -m pip install pytest`）；校验器本身不需要任何第三方包。
- 链接实测需要外网；离线环境用 `--no-links` 跳过网络部分。

## 怎么套用模板

1. 复制 `templates/research-memo-template.md` 为目标文件，例如 `memos/memo-<对象简称>.md`；把开头的「用法」引用块删掉。
2. 填「① 对象」六个字段。规模口径必须写清口径（社区数 / 工位数 / 管理面积 / 企业客户数）与统计时点。
3. 「② 做法」下六个二级小节标题逐字保留，只替换正文；每节 3-6 句，句末标来源编号。
4. 「③ 可借鉴点」每条一行，映射模块从 8 项里选一个，落地难度只填 高 / 中 / 低。
5. 「④ 不适用点」每条一行，原因类别只填 规模 / 资本投入 / 监管 / 商业模式 / 文化差异。
6. 「⑤ 公开来源链接」与登记表同编号同顺序，只列被正文引用过的来源。

## 怎么新增来源

1. 在 `templates/source-register.csv` 末尾追加一行，8 列顺序不可变：
   `编号,标题,发布方,发布日期,访问日期,来源类型,来源等级,链接`。
2. 编号用 `S<n>` 连续递增，删除来源后不复用旧编号。
3. `来源等级` 只能填 A / B / C，判定标准见 `docs/source-grading-and-citation.md` 第 2 节。
4. `发布日期` 用 `YYYY-MM-DD`，官网等无发布日期的页面填 `未标注`；`访问日期` 必须是实际打开页面的当天。
5. C 级来源可以登记，但同一结论必须另有至少一条 A 级或 B 级来源支撑，否则校验器判红（AC4.12）。
6. 新增后在正文里用 `[S<编号>]` 引用，一条结论引用多个来源写成 `[S1][S4]`。

## 怎么跑校验

    python scripts/validate.py                      # 全量（含 9 个链接的 HTTP 实测）
    python scripts/validate.py --no-links           # 离线，只跑结构与内容断言
    python scripts/validate.py --json out.json      # 另存机器可读结果
    python scripts/validate.py --root <规范包目录>   # 校验另一份拷贝
    python -m pytest tests -q                       # 正例 5 条 + 负例 18 条，共 23 条

退出码：0 全部通过，1 存在未通过项，2 用法错误。

校验器覆盖的断言：

| 断言 | 内容 |
| --- | --- |
| AC1.1-AC1.4 | 模板五个一级章节齐全且顺序为 ①②③④⑤，做法下 6 个环节小节齐全 |
| AC2.1-AC2.8 | 登记表表头 8 列且顺序精确、每行列宽 8、编号唯一、等级合法、链接为 http(s)、日期格式、A+B >= 5 |
| AC3.1-AC3.5 | 规则说明含 8 个模块名、A/B/C 三级判定、什么算/什么不算边界、[S3] 示例、四条禁止事项 |
| AC4.1-AC4.12 | 示范备忘录五章六环节齐全、字数 800-1200、映射模块合法、难度合法、每条借鉴点带来源、原因类别合法、引用编号存在、A+B 引用 >= 5、无仅 C 级支撑的结论 |
| LINK.S1-S9 | 登记表每个链接发 HEAD（失败退 GET），200/301/302/403 记为通过，其余如实报告域名与状态码 |

负例覆盖（全部在 `tests/test_validate.py`，证明校验器会变红）：缺章节、章节序号断裂、缺环节、CSV 少一列、表头顺序错、等级写成 D、A+B 不足 5 条、规则说明缺模块、缺 C 级判定、备忘录缺章、备忘录缺环节、备忘录不足 800 字、引用不存在编号、仅 C 级支撑、映射模块不在清单、原因类别非法、难度非法。

## 实测结果

```
python scripts/validate.py            -> 38 项全 PASS，RESULT: PASS，EXIT=0
python scripts/validate.py --no-links -> 29 项全 PASS，RESULT: PASS，EXIT=0
python -m pytest tests -q             -> 23 passed，EXIT=0
```

逐 AC 的状态日志见 `docs/checks/ac-states.log`。

## 边界与已知限制

- 字数按「中文按字 + 拉丁按词」计（与 Word 的字数统计口径一致），不是纯字符数；模板里的 Markdown 标记不计入正文断言。
- 链接检查只验证「可打开」，不验证内容是否仍与引用时的语义一致；页面改版需要人工复核。
- 校验器不做语义判断：一条借鉴点是否真的可落地、来源等级是否被错标（把软文标成 A 级），仍需研究员人工把关。
- C 级唯一依据的检测按句切分（中文句号、分号），跨句的复合结论可能漏检。
- 官网数据常见「截至某年某月」的口径漂移，模板要求把时点写进字段，但校验器只能检查字段非空。
