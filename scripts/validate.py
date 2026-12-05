#!/usr/bin/env python3
"""校验「标杆研究备忘录」规范包是否满足 AC1-AC4。

用法::

    python scripts/validate.py                  # 全量校验（含链接可打开性）
    python scripts/validate.py --no-links       # 离线校验，跳过网络
    python scripts/validate.py --root <目录>    # 指定规范包根目录
    python scripts/validate.py --json out.json  # 另存机器可读结果

退出码：0 全部通过，1 存在未通过项，2 用法错误。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

CHAPTER_MARKS = {
    "①": "对象",
    "②": "做法",
    "③": "可借鉴点",
    "④": "不适用点",
    "⑤": "公开来源链接",
}

MODULE_PREFIX_RE = re.compile(r"^M\d+\s*")

MODULES = [
    "会员数据中台与 CRM",
    "知识库与 SOP 工作台",
    "资源对接与商机流转",
    "招商业务员工作台",
    "微信小程序会员端",
    "官网",
    "管理驾驶舱",
    "AI 辅助工具",
]

PHASES = ["会员获取", "入会审核", "服务交付", "资源对接", "续约留存", "数字化工具"]
DIFFICULTIES = {"高", "中", "低"}
REASONS = {"规模", "资本投入", "监管", "商业模式", "文化差异"}
GRADES = {"A", "B", "C"}
REGISTER_HEADER = [
    "编号",
    "标题",
    "发布方",
    "发布日期",
    "访问日期",
    "来源类型",
    "来源等级",
    "链接",
]

CITE_RE = re.compile(r"\[S(\d+)\]")
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
URL_RE = re.compile(r"^https?://[^\s]+$")
SEP_RE = re.compile(r"^:?-{2,}:?$")
UA = "research-memo-validator/1.0 (+template pack check)"

TEMPLATE_REL = "templates/research-memo-template.md"
REGISTER_REL = "templates/source-register.csv"
DOCS_REL = "docs/source-grading-and-citation.md"
EXAMPLE_REL = "examples/memo-coworking-brand.md"


class Check:
    """一条断言的结果。"""

    def __init__(self, code, ok, message):
        self.code = code
        self.ok = bool(ok)
        self.message = message

    def as_dict(self):
        return {"code": self.code, "ok": self.ok, "message": self.message}

    def line(self):
        return "%s %-18s %s" % ("PASS" if self.ok else "FAIL", self.code, self.message)


def read_text(path):
    return path.read_text(encoding="utf-8")


def headings(text):
    out = []
    for line in text.splitlines():
        m = HEADING_RE.match(line.strip())
        if m:
            out.append((len(m.group(1)), m.group(2)))
    return out


def chapters_of(text):
    found = {}
    for level, title in headings(text):
        if level > 2:
            continue
        for mark, name in CHAPTER_MARKS.items():
            if title.startswith(mark) and name in title and mark not in found:
                found[mark] = title
    return found


def phases_of(text):
    found = []
    for level, title in headings(text):
        if level != 3:
            continue
        for name in PHASES:
            if name in title and name not in found:
                found.append(name)
    return found


def section_slices(text):
    lines = text.splitlines()
    marks = {}
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line.strip())
        if not m or len(m.group(1)) > 2:
            continue
        title = m.group(2)
        for mark in CHAPTER_MARKS:
            if title.startswith(mark) and mark not in marks:
                marks[mark] = i
    order = sorted(marks.items(), key=lambda kv: kv[1])
    out = {}
    for idx, (mark, start) in enumerate(order):
        end = order[idx + 1][1] if idx + 1 < len(order) else len(lines)
        out[mark] = lines[start:end]
    return out


def table_rows(lines):
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not cells or all(SEP_RE.match(c) for c in cells if c):
            continue
        rows.append(cells)
    return rows


def body_lines(lines):
    out = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("|") or s.startswith(">") or s.startswith("#"):
            continue
        out.append(s)
    return out


def cite_ids(text):
    return [int(x) for x in CITE_RE.findall(text)]


def load_register(path):
    raw = path.read_text(encoding="utf-8-sig")
    rows = list(csv.reader(raw.splitlines()))
    header = rows[0] if rows else []
    body = [r for r in rows[1:] if any(c.strip() for c in r)]
    return header, body


def word_count(text):
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?", text))
    return cjk + latin, cjk


def check_link(url, timeout=20):
    headers = {"User-Agent": UA}
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.getcode()
                if code in (200, 301, 302, 403):
                    return True, "HTTP %s" % code
                return False, "HTTP %s" % code
        except urllib.error.HTTPError as exc:
            if exc.code in (200, 301, 302, 403):
                return True, "HTTP %s" % exc.code
            if method == "HEAD":
                continue
            return False, "HTTP %s" % exc.code
        except Exception as exc:  # noqa: BLE001 - 网络异常统一如实上报
            if method == "HEAD":
                continue
            return False, "%s: %s" % (type(exc).__name__, exc)
    return False, "unreachable"


def check_template(root):
    """AC1：模板五章节 + 做法六环节。"""
    checks = []
    path = root / TEMPLATE_REL
    if not path.is_file():
        checks.append(Check("AC1.0", False, "缺少 %s" % TEMPLATE_REL))
        return checks, None
    text = read_text(path)
    found = chapters_of(text)
    missing = [m for m in CHAPTER_MARKS if m not in found]
    checks.append(
        Check(
            "AC1.1",
            not missing,
            "模板一级章节 5 个齐全" if not missing else "模板缺少一级章节: %s" % "".join(missing),
        )
    )
    order = []
    for level, title in headings(text):
        if level > 2:
            continue
        for mark in CHAPTER_MARKS:
            if title.startswith(mark) and mark not in order:
                order.append(mark)
    checks.append(
        Check("AC1.2", order == list(CHAPTER_MARKS), "一级章节顺序 ①②③④⑤：%s" % "".join(order))
    )
    phases = phases_of(text)
    lack = [p for p in PHASES if p not in phases]
    checks.append(
        Check(
            "AC1.3",
            not lack,
            "做法下 6 个固定环节小节齐全" if not lack else "做法缺少环节小节: %s" % "、".join(lack),
        )
    )
    sub = section_slices(text).get("②", [])
    checks.append(
        Check("AC1.4", bool(sub), "「做法」章节可定位（%d 行）" % len(sub))
    )
    return checks, text


def check_register(root):
    """AC2：登记表 8 列与取值合法性。"""
    checks = []
    path = root / REGISTER_REL
    if not path.is_file():
        checks.append(Check("AC2.0", False, "缺少 %s" % REGISTER_REL))
        return checks, []
    header, body = load_register(path)
    checks.append(
        Check(
            "AC2.1",
            header == REGISTER_HEADER,
            "表头 8 列且顺序精确：%s" % ",".join(header),
        )
    )
    bad_width = [r[0] for r in body if len(r) != len(REGISTER_HEADER)]
    checks.append(
        Check(
            "AC2.2",
            bool(body) and not bad_width,
            "登记表 %d 行数据，列宽全部为 8" % len(body)
            if not bad_width
            else "列数不为 8 的行: %s" % ",".join(bad_width),
        )
    )
    ids = [r[0].strip() for r in body if r and r[0].strip()]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    checks.append(
        Check("AC2.3", not dup, "来源编号唯一（%d 条）" % len(ids) if not dup else "重复编号: %s" % ",".join(dup))
    )

    def col(r, idx):
        return r[idx].strip() if len(r) > idx else ""

    bad_grade = [col(r, 6) for r in body if col(r, 6) not in GRADES]
    checks.append(
        Check(
            "AC2.4",
            not bad_grade,
            "来源等级取值全部在 A/B/C 内" if not bad_grade else "非法等级: %s" % ",".join(bad_grade),
        )
    )
    bad_link = [col(r, 7) for r in body if not URL_RE.match(col(r, 7))]
    checks.append(
        Check(
            "AC2.5",
            not bad_link,
            "链接全部为 http(s) 绝对地址" if not bad_link else "非 http(s) 链接: %s" % ",".join(bad_link),
        )
    )
    bad_date = [
        col(r, 3)
        for r in body
        if col(r, 3) not in ("未标注", "") and not DATE_RE.match(col(r, 3))
    ]
    checks.append(
        Check(
            "AC2.6",
            not bad_date,
            "发布日期为 YYYY-MM-DD 或「未标注」" if not bad_date else "日期格式错误: %s" % ",".join(bad_date),
        )
    )
    visit_bad = [col(r, 4) for r in body if not DATE_RE.match(col(r, 4))]
    checks.append(
        Check(
            "AC2.7",
            not visit_bad,
            "访问日期全部为 YYYY-MM-DD" if not visit_bad else "访问日期错误: %s" % ",".join(visit_bad),
        )
    )
    ab = sum(1 for r in body if col(r, 6) in ("A", "B"))
    checks.append(Check("AC2.8", ab >= 5, "A+B 级来源 %d 条（要求 >= 5）" % ab))
    return checks, body


def check_docs(root):
    """AC3：模块清单与三级判定标准。"""
    checks = []
    path = root / DOCS_REL
    if not path.is_file():
        checks.append(Check("AC3.0", False, "缺少 %s" % DOCS_REL))
        return checks, None
    text = read_text(path)
    lack = [m for m in MODULES if m not in text]
    checks.append(
        Check(
            "AC3.1",
            not lack,
            "8 个平台模块名称齐全" if not lack else "缺少模块: %s" % "、".join(lack),
        )
    )
    grades = []
    for g in ("A", "B", "C"):
        if re.search(r"%s\s*级" % g, text):
            grades.append(g)
    checks.append(
        Check("AC3.2", len(grades) == 3, "A/B/C 三级判定标准均出现：%s" % "".join(grades))
    )
    has_in_out = "什么算" in text and "什么不算" in text
    checks.append(
        Check("AC3.3", has_in_out, "每级给出「什么算 / 什么不算」边界" if has_in_out else "缺少「什么算 / 什么不算」边界说明")
    )
    checks.append(
        Check("AC3.4", "[S3]" in text, "引用格式示例 [S3] 已给出" if "[S3]" in text else "未给出 [S3] 引用格式示例")
    )
    bans = ["客户名称", "付费内容", "个人信息", "计费结构"]
    missing_ban = [b for b in bans if b not in text]
    checks.append(
        Check(
            "AC3.5",
            not missing_ban,
            "禁止事项覆盖客户名称/付费全文/个人信息/价格口径" if not missing_ban else "禁止事项缺少: %s" % "、".join(missing_ban),
        )
    )
    return checks, text


def check_example(root, register_body):
    """AC4：示范备忘录完整、字数、引用、映射与分级。"""
    checks = []
    path = root / EXAMPLE_REL
    if not path.is_file():
        checks.append(Check("AC4.0", False, "缺少 %s" % EXAMPLE_REL))
        return checks
    text = read_text(path)
    found = chapters_of(text)
    missing = [m for m in CHAPTER_MARKS if m not in found]
    checks.append(
        Check("AC4.1", not missing, "示范备忘录五章节齐全" if not missing else "示范备忘录缺章节: %s" % "".join(missing))
    )
    phases = phases_of(text)
    lack = [p for p in PHASES if p not in phases]
    checks.append(
        Check("AC4.2", not lack, "示范备忘录六环节齐全" if not lack else "示范备忘录缺环节: %s" % "、".join(lack))
    )

    count, cjk = word_count(text)
    checks.append(
        Check(
            "AC4.3",
            800 <= count <= 1200,
            "示范备忘录字数 %d（中文 %d，要求 800-1200）" % (count, cjk),
        )
    )

    slices = section_slices(text)
    b_rows = table_rows(slices.get("③", []))
    if b_rows:
        b_header, b_body = b_rows[0], b_rows[1:]
    else:
        b_header, b_body = [], []
    checks.append(Check("AC4.4", bool(b_body), "可借鉴点 %d 条" % len(b_body)))
    bad_mod = []
    bad_diff = []
    unb_cite = []
    for row in b_body:
        module = MODULE_PREFIX_RE.sub("", row[2]) if len(row) > 2 else ""
        diff = row[3] if len(row) > 3 else ""
        tail = " ".join(row[4:]) if len(row) > 4 else ""
        if module not in MODULES:
            bad_mod.append(module)
        if diff not in DIFFICULTIES:
            bad_diff.append(diff)
        if not CITE_RE.search(tail):
            unb_cite.append(row[0] if row else "")
    checks.append(
        Check(
            "AC4.5",
            not bad_mod,
            "借鉴点映射模块全部命中 8 项清单" if not bad_mod else "不在清单的模块: %s" % "、".join(bad_mod),
        )
    )
    checks.append(
        Check(
            "AC4.6",
            not bad_diff,
            "落地难度全部为 高/中/低" if not bad_diff else "非法难度: %s" % "、".join(bad_diff),
        )
    )
    checks.append(
        Check(
            "AC4.7",
            not unb_cite,
            "每条借鉴点均带来源编号" if not unb_cite else "缺来源编号的借鉴点: %s" % "、".join(unb_cite),
        )
    )

    n_rows = table_rows(slices.get("④", []))
    n_body = n_rows[1:] if n_rows else []
    bad_reason = [r[2] for r in n_body if len(r) > 2 and r[2] not in REASONS]
    checks.append(Check("AC4.8", bool(n_body), "不适用点 %d 条" % len(n_body)))
    checks.append(
        Check(
            "AC4.9",
            not bad_reason,
            "不适用点原因类别全部合法" if not bad_reason else "非法原因类别: %s" % "、".join(bad_reason),
        )
    )

    registered = {}
    for row in register_body:
        if len(row) >= 8:
            registered[row[0].strip()] = row[6].strip()
    cited = sorted(set(cite_ids(text)))
    unknown = ["S%d" % i for i in cited if "S%d" % i not in registered]
    checks.append(
        Check(
            "AC4.10",
            not unknown,
            "正文引用的 %d 个编号全部在登记表中" % len(cited) if not unknown else "引用了不存在的编号: %s" % "、".join(unknown),
        )
    )
    ab = sorted({i for i in cited if registered.get("S%d" % i) in ("A", "B")})
    checks.append(
        Check("AC4.11", len(ab) >= 5, "示范备忘录 A+B 级引用 %d 条（要求 >= 5）" % len(ab))
    )

    # C 级不得是任何结论的唯一依据：逐句检查带引用的句子
    sentences = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(">"):
            continue
        for frag in re.split(r"[。；]", s):
            if CITE_RE.search(frag):
                sentences.append(frag)
    sole_c = []
    for frag in sentences:
        grades = {registered.get("S%d" % i) for i in cite_ids(frag)}
        grades.discard(None)
        if grades == {"C"}:
            sole_c.append(frag[:28])
    checks.append(
        Check(
            "AC4.12",
            not sole_c,
            "无「仅 C 级支撑」的结论" if not sole_c else "仅 C 级支撑的结论 %d 处，首处: %s" % (len(sole_c), sole_c[0]),
        )
    )
    return checks


def check_links(register_body, timeout=20, limit=None):
    """AC4 附：登记表链接可打开性实测。"""
    rows = register_body if limit is None else register_body[:limit]
    results = []
    checks = []
    for row in rows:
        if len(row) < 8:
            continue
        sid, url = row[0].strip(), row[7].strip()
        ok, detail = check_link(url, timeout=timeout)
        results.append({"id": sid, "url": url, "ok": ok, "detail": detail})
        checks.append(Check("LINK.%s" % sid, ok, "%s %s" % (url, detail)))
    return checks, results


def run(root, do_links=True, timeout=20):
    root = Path(root)
    all_checks = []
    tpl_checks, _ = check_template(root)
    reg_checks, reg_body = check_register(root)
    doc_checks, _ = check_docs(root)
    ex_checks = check_example(root, reg_body) if reg_body else [Check("AC4.0", False, "登记表为空，无法校验示范备忘录引用")]
    all_checks.extend(tpl_checks)
    all_checks.extend(reg_checks)
    all_checks.extend(doc_checks)
    all_checks.extend(ex_checks)
    link_results = []
    if do_links and reg_body:
        link_checks, link_results = check_links(reg_body, timeout=timeout)
        all_checks.extend(link_checks)
    return all_checks, link_results


def main(argv=None):
    parser = argparse.ArgumentParser(description="校验标杆研究备忘录规范包（AC1-AC4）")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--no-links", action="store_true", help="跳过链接可打开性检查")
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--json", dest="json_path", default=None)
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):  # 非常规 stdout（被重定向为管道）时忽略
        pass

    checks, link_results = run(args.root, do_links=not args.no_links, timeout=args.timeout)

    for c in checks:
        print(c.line())
    if link_results:
        print("")
        print("链接实测：")
        for r in link_results:
            print("  %-4s %-6s %s" % (r["id"], "OK" if r["ok"] else "FAIL", r["url"]))

    failed = [c for c in checks if not c.ok]
    print("")
    print("合计 %d 项，通过 %d 项，失败 %d 项" % (len(checks), len(checks) - len(failed), len(failed)))
    if args.json_path:
        payload = {
            "root": str(args.root),
            "checks": [c.as_dict() for c in checks],
            "links": link_results,
            "failed": len(failed),
            "result": "PASS" if not failed else "FAIL",
        }
        Path(args.json_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESULT: %s" % ("PASS" if not failed else "FAIL"))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
