# -*- coding: utf-8 -*-
"""
从判决书提取首部姓名清单 -> 生成词典文件(供 redact.py --dict 使用)
解决纯正则在正文直呼虚构姓名（如“被告虚构甲签署”）时的覆盖问题。

用法: python make_dict.py 判决书.pdf --out dict.txt
"""
import argparse
import re
from pathlib import Path

# 标签后的人名: 要求名字后跟顿号/逗号/括号/句号/换行, 排除公司名("深圳市...")
LABEL_PAT = re.compile(
    r"(?:原告|被告|第三人|上诉人|被上诉人|申请人|被申请人|法定代表人|"
    r"委托诉讼代理人|委托代理人|法定代理人|诉讼代理人|辩护人|"
    r"审判长|审判员|人民陪审员|书记员)(?:[：:]?\s*)"
    r"([一-龥·]{2,3})(?=[，,（(。\n])")

BAD_END = ("公司", "有限", "出庭", "认为", "辩称", "陈述", "对接", "机构",
           "人员", "名单", "主张", "请求", "提交", "提供", "判决", "裁定",
           "受理", "起诉", "上诉", "答辩", "送达", "执行", "受理费", "投资")


def extract_text(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    if suffix == ".txt":
        return Path(path).read_text(encoding="utf-8", errors="ignore")
    raise ValueError("仅支持 pdf/txt")


def main():
    ap = argparse.ArgumentParser(description="从判决书提取姓名清单")
    ap.add_argument("input", help="判决书 pdf/txt")
    ap.add_argument("--out", default="dict.txt", help="输出词典文件")
    args = ap.parse_args()

    text = extract_text(args.input)
    names, seen = [], set()
    for m in LABEL_PAT.finditer(text):
        n = m.group(1)
        if len(n) < 2 or n.endswith(BAD_END) or n in seen:
            continue
        seen.add(n)
        names.append(n)

    out = "\n".join(names) + "\n"
    Path(args.out).write_text(out, encoding="utf-8")
    print(f"[完成] 提取 {len(names)} 个姓名 -> {args.out}")
    print("----- 清单(供人工审查, 删除误报行) -----")
    print(out)


if __name__ == "__main__":
    main()
