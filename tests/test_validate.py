"""validate.py 的正例与负例测试。

每条负例都先复制一份完好的规范包，再只破坏一处，证明校验器会变红。
运行：python -m pytest tests -q
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PACK_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = PACK_ROOT / "scripts" / "validate.py"

TEMPLATE = "templates/research-memo-template.md"
REGISTER = "templates/source-register.csv"
DOCS = "docs/source-grading-and-citation.md"
EXAMPLE = "examples/memo-coworking-brand.md"


def load_validator():
    spec = importlib.util.spec_from_file_location("validate_under_test", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v = load_validator()


@pytest.fixture()
def pack(tmp_path):
    """复制一份完好的规范包到临时目录，供负例逐处破坏。"""
    for rel in (TEMPLATE, REGISTER, DOCS, EXAMPLE):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACK_ROOT / rel, dst)
    return tmp_path


def failures(root):
    checks, _ = v.run(root, do_links=False)
    return {c.code: c.message for c in checks if not c.ok}


def rewrite(root, rel, transform):
    path = root / rel
    text = path.read_text(encoding="utf-8")
    path.write_text(transform(text), encoding="utf-8")


def assert_only_expected(failed, code):
    assert code in failed, "期望 %s 判红，实际失败项：%s" % (code, sorted(failed))


def test_intact_pack_passes_offline(pack):
    """正例：完好规范包在离线模式下 0 失败。"""
    checks, _ = v.run(pack, do_links=False)
    failed = [c.line() for c in checks if not c.ok]
    assert failed == [], "完好的包不应有失败项"
    assert len(checks) >= 29


def test_missing_chapter_fails(pack):
    """负例：模板缺少「③ 可借鉴点」章节。"""
    rewrite(pack, TEMPLATE, lambda t: t.replace("## ③ 可借鉴点\n", ""))
    assert_only_expected(failures(pack), "AC1.1")


def test_chapter_order_fails(pack):
    """负例：把「① 对象」的编号换成「⑥」，章节序号断裂。"""
    def break_order(text):
        return text.replace("## ① 对象", "## ⑥ 对象", 1)

    rewrite(pack, TEMPLATE, break_order)
    failed = failures(pack)
    assert "AC1.1" in failed and "AC1.2" in failed


def test_missing_phase_fails(pack):
    """负例：模板「② 做法」下删除「2.4 资源对接」小节。"""
    rewrite(pack, TEMPLATE, lambda t: t.replace("### 2.4 资源对接", "### 2.4 其他"))
    assert_only_expected(failures(pack), "AC1.3")


def test_csv_missing_column_fails(pack):
    """负例：登记表少一列（去掉「链接」）。"""
    def drop_link(text):
        lines = text.splitlines()
        out = []
        for line in lines:
            cells = line.split(",")
            out.append(",".join(cells[:-1]) if len(cells) == 8 else line)
        return "\n".join(out) + "\n"

    rewrite(pack, REGISTER, drop_link)
    assert_only_expected(failures(pack), "AC2.1")


def test_csv_header_order_fails(pack):
    """负例：表头顺序被改动（编号与标题对调）。"""
    rewrite(pack, REGISTER, lambda t: t.replace("编号,标题", "标题,编号", 1))
    assert_only_expected(failures(pack), "AC2.1")


def test_invalid_grade_fails(pack):
    """负例：来源等级写成 D。"""
    rewrite(pack, REGISTER, lambda t: t.replace(",A,https://www.krspace.com/about", ",D,https://www.krspace.com/about"))
    assert "AC2.4" in failures(pack)


def test_ab_below_five_fails(pack):
    """负例：把 S1-S4 四条的等级改成 C，A+B 只剩 4 条。"""
    def downgrade(text):
        lines = text.splitlines()
        out = [lines[0]]
        for line in lines[1:]:
            cells = line.split(",")
            if len(cells) == 8 and cells[0] in ("S1", "S2", "S3", "S4"):
                cells[6] = "C"
            out.append(",".join(cells))
        return "\n".join(out) + "\n"

    rewrite(pack, REGISTER, downgrade)
    failed = failures(pack)
    assert "AC2.8" in failed


def test_docs_missing_module_fails(pack):
    """负例：规则说明漏掉「管理驾驶舱」模块。"""
    rewrite(pack, DOCS, lambda t: t.replace("管理驾驶舱", "驾驶舱"))
    assert_only_expected(failures(pack), "AC3.1")


def test_docs_missing_grade_standard_fails(pack):
    """负例：规则说明删掉 C 级判定标准整段标题。"""
    rewrite(pack, DOCS, lambda t: t.replace("C 级", "第三档"))
    assert "AC3.2" in failures(pack)


def test_memo_missing_chapter_fails(pack):
    """负例：示范备忘录缺少「④ 不适用点」整章。"""
    def cut(text):
        start = text.index("## ④ 不适用点")
        end = text.index("## ⑤ 公开来源链接")
        return text[:start] + text[end:]

    rewrite(pack, EXAMPLE, cut)
    failed = failures(pack)
    assert "AC4.1" in failed


def test_memo_missing_phase_fails(pack):
    """负例：示范备忘录缺「2.5 续约留存」环节。"""
    rewrite(pack, EXAMPLE, lambda t: t.replace("### 2.5 续约留存", "### 2.5 其他"))
    assert_only_expected(failures(pack), "AC4.2")


SHORT_MEMO = "\n".join(
    [
        "# 示范备忘录：极简样例",
        "",
        "## ① 对象",
        "",
        "| 字段 | 内容 |",
        "| --- | --- |",
        "| 名称 | 样例品牌 [S1] |",
        "| 类型 | 联合办公 [S1] |",
        "",
        "## ② 做法",
        "",
        "### 2.1 会员获取",
        "官网获客 [S1]。",
        "### 2.2 入会审核",
        "企业签约 [S1]。",
        "### 2.3 服务交付",
        "精装交付 [S1]。",
        "### 2.4 资源对接",
        "社区活动 [S1]。",
        "### 2.5 续约留存",
        "短租降低刚性 [S1]。",
        "### 2.6 数字化工具",
        "官网承接预订 [S1]。",
        "",
        "## ③ 可借鉴点",
        "",
        "| 编号 | 借鉴什么 | 映射模块 | 落地难度 | 依据来源 |",
        "| --- | --- | --- | --- | --- |",
        "| B1 | 官网预约入口 | 官网 | 低 | [S1] |",
        "",
        "## ④ 不适用点",
        "",
        "| 编号 | 不适用做法 | 原因类别 | 说明 | 依据来源 |",
        "| --- | --- | --- | --- | --- |",
        "| N1 | 重资产扩张 | 资本投入 | 不持有物业 | [S2] |",
        "",
        "## ⑤ 公开来源链接",
        "",
        "| 编号 | 标题 | 发布方 | 来源等级 | 链接 |",
        "| --- | --- | --- | --- | --- |",
        "| S1 | 关于我们 | 样例 | A | https://example.com/about |",
        "| S2 | 破产报道 | 样例 | B | https://example.com/news |",
        "",
    ]
)


def test_memo_too_short_fails(pack):
    """负例：示范备忘录只有约 200 字，低于 800 字下限。"""
    rewrite(pack, EXAMPLE, lambda t: SHORT_MEMO)
    failed = failures(pack)
    assert "AC4.3" in failed


def test_unknown_citation_fails(pack):
    """负例：正文引用登记表里不存在的 [S9]。"""
    rewrite(pack, REGISTER, lambda t: "\n".join(l for l in t.splitlines() if not l.startswith("S9,")) + "\n")
    rewrite(pack, EXAMPLE, lambda t: t.replace("以「随用随订」降低续约刚性，用长短租组合平滑空置 [S2]。", "以「随用随订」降低续约刚性 [S9]。"))
    failed = failures(pack)
    assert "AC4.10" in failed


def test_c_level_sole_evidence_fails(pack):
    """负例：某条结论只挂 C 级来源 [S9]。"""
    rewrite(pack, EXAMPLE, lambda t: t.replace("以社区为单位组织活动与会务，路演与峰会可对外预约场地 [S2]。", "以社区为单位组织活动与会务，路演与峰会可对外预约场地 [S9]。"))
    assert_only_expected(failures(pack), "AC4.12")


def test_module_not_in_list_fails(pack):
    """负例：借鉴点映射到清单外的模块。"""
    rewrite(pack, EXAMPLE, lambda t: t.replace("| M8 AI 辅助工具 |", "| M9 智能客服中台 |"))
    assert_only_expected(failures(pack), "AC4.5")


def test_reason_category_invalid_fails(pack):
    """负例：不适用点原因类别写成「预算不足」，不在五类内。"""
    rewrite(pack, EXAMPLE, lambda t: t.replace("| 资本投入 |", "| 预算不足 |"))
    assert "AC4.9" in failures(pack)


def test_difficulty_invalid_fails(pack):
    """负例：落地难度写成「中等」。"""
    rewrite(pack, EXAMPLE, lambda t: t.replace("| 中 | [S2] |", "| 中等 | [S2] |", 1))
    assert "AC4.6" in failures(pack)


def test_cli_exit_zero_on_pass(pack):
    """正例：CLI 全绿时退出码 0 且打印 RESULT: PASS。"""
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--root", str(pack), "--no-links"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert "RESULT: PASS" in proc.stdout


def test_cli_exit_one_on_fail(pack):
    """负例：CLI 有失败项时退出码 1 且打印 RESULT: FAIL。"""
    rewrite(pack, TEMPLATE, lambda t: t.replace("## ⑤ 公开来源链接\n", ""))
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--root", str(pack), "--no-links"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 1
    assert "RESULT: FAIL" in proc.stdout
    assert "AC1.1" in proc.stdout


def test_json_report_written(pack, tmp_path):
    """正例：--json 落盘，字段 failed 为 0。"""
    out = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--root", str(pack), "--no-links", "--json", str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["result"] == "PASS"
    assert payload["failed"] == 0
    assert {c["code"] for c in payload["checks"]} >= {"AC1.1", "AC2.1", "AC3.1", "AC4.1"}


def test_word_count_boundaries():
    """单元：字数统计把中文按字、拉丁按词计，且不吃 Markdown 标记。"""
    count, cjk = v.word_count("### 标题\n中文五个字\n")
    assert cjk == 7  # 标题 + 中文五个字
    assert count == cjk


def test_no_links_mode_skips_network(pack):
    """正例：--no-links 不产生 LINK.* 结果，适合离线环境。"""
    checks, link_results = v.run(pack, do_links=False)
    assert link_results == []
    assert not [c for c in checks if c.code.startswith("LINK.")]
