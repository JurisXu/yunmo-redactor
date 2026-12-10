# -*- coding: utf-8 -*-
"""
本地法律文书脱敏工具 v1.0
=================================================
三级流水线: 正则 -> 中文NER(UIE,可选) -> 本地LLM(Ollama,可选)

特点:
  - 全程本地运行, 零外传, 可断网作业
  - 一致性伪名: 同一实体全文统一替换, 跨文件可复用映射表
  - 纯正则模式零依赖可跑(不装 paddle/ollama 也能用)

用法:
  python redact.py 文件.docx                    # 默认伪名化, 输出 原名-脱敏.docx (保格式)
  python redact.py 文件.pdf --mode mask         # 掩码模式, 输出 原名-脱敏.docx
  python redact.py 文件.txt --out 文件-脱敏.txt # 纯文本输出
  python redact.py 文件.docx --map case_map.json # 跨文件保持一致伪名
  python redact.py --amount                      # 启用金额脱敏(默认关)
  python redact.py --check --report              # 残留扫描(防漏复核)+生成脱敏报告
  python redact.py 目录                          # 目录=批量处理全部docx/pdf/txt
  python redact.py 文件-脱敏.docx --deredact --map case_map.json  # 反脱敏: 伪名还原原名
  python redact.py --test                       # 内置自测
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / 'app'
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

__version__ = "1.5.0"

# =========================================================
# 一、正则规则库(结构化实体, 最快最准)
# =========================================================
EMAIL_PAT = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
CASE_PAT = r"[（(]\s*\d{4}\s*[）)][^。；，、\n]{1,40}?号"
ADDR_PAT = (r"(?:[一-龥]{2,6}?(?:省|自治区))?"
            r"(?:[一-龥]{2,10}?(?:市|自治州))?"
            r"(?:[一-龥]{0,12}?(?:区|县|市))?"
            r"[一-龥]{0,15}?(?:路|街|道|大道)[一-龥0-9A-Za-z\s]{0,30}")


def mask_str(s, head, tail):
    """通用掩码: 保留头head位、尾tail位, 中间打星号。"""
    if head + tail >= len(s):
        return "*" * len(s)
    return s[:head] + "*" * (len(s) - head - tail) + (s[-tail:] if tail else "")


def _mask_factory(head, tail):
    def f(m):
        return mask_str(m.group(), head, tail)
    return f


def mask_case(m):
    """案号泛化: （2026）虚0000民初99999号 -> (20XX)京XXXX民初XXXXX号 (容忍中间空格)"""
    s = m.group()
    years = re.search(r"\d{4}", s)
    prefix = "(" + (years.group()[:2] + "XX" if years else "XXXX") + ")"
    rest = re.sub(r"^[（(]\s*\d{4}\s*[）)]", "", s)
    return prefix + re.sub(r"[0-9A-Za-z]", "X", rest)


def mask_email(m):
    s = m.group()
    local, _, domain = s.partition("@")
    return mask_str(local, 1, 0) + "@" + domain


def mask_birth(m):
    """出生日期掩码: 数字X化, 保留年月日结构与'出生'。1985年8月1日出生 -> XXXX年XX月XX日出生"""
    return re.sub(r"[0-9]", "X", m.group())


def mask_addr(m):
    """住所地/户籍地址掩码: 保留标签前缀, 地址内容打星。容忍换行断连。
    掩码等长, w:br/w:tab 私有标记按原位置还原, 不破坏软换行。"""
    s = m.group()
    marks = [(i, ch) for i, ch in enumerate(s)
             if ch in (_MARK_BR, _MARK_TAB)]
    m2 = re.match(r"^(住所地|户籍住址|户籍所在地|住址|居住地|户籍地址)[：:]?", s)
    keep = m2.end() if m2 else 0
    masked = s[:keep] + "*" * max(len(s[keep:]), 1)
    for i, ch in marks:
        if i < len(masked):
            masked = masked[:i] + ch + masked[i + 1:]
    return masked


def mask_acct(m):
    """银行账号掩码: 保留标签和末尾4位, 中间数字X化。容忍空格。"""
    s = m.group()
    digits = re.findall(r"\d", s)
    if len(digits) <= 4:
        return s
    tag = re.match(r"[^\d]*", s)
    tag_len = tag.end() if tag else 0
    tag_part = s[:tag_len]
    nums = "".join(digits)
    masked = "X" * max(0, len(nums) - 4) + nums[-4:]
    return tag_part + masked


# (名称, 正则, 替换函数)
RULES = [
    ("住所地",          r"(?:住所地|户籍住址|户籍所在地|住址|居住地|户籍地址)[：:]?[\s\S]{4,80}?(?=[。；统一]|$)", mask_addr),
    ("律所名",          r"[一-龥（()）]{2,25}(?:律师事务所|事务所)", _mask_factory(0, 0)),
    ("身份证号",        r"(?<!\d)\d{17}[\dXx](?!\d)", _mask_factory(3, 4)),
    ("手机号",          r"(?<!\d)1[3-9]\d{9}(?!\d)", _mask_factory(3, 4)),
    ("银行卡号",        r"(?<!\d)\d{16,19}(?!\d)", _mask_factory(4, 4)),
    ("银行账号(上下文)", r"(?:帐\s*号|账\s*号|账\s*户|银\s*行\s*卡\s*号|收\s*款\s*账\s*户)\s*[：:]*\s*\d{12,25}", mask_acct),
    ("统一社会信用代码", r"(?<![0-9A-Za-z])[0-9A-HJ-NPQRTUWXY]{18}(?![0-9A-Za-z])", _mask_factory(4, 4)),
    ("案号",            CASE_PAT, mask_case),
    ("电子邮箱",        EMAIL_PAT, mask_email),
    ("固定电话",        r"(?<!\d)0\d{2,3}[- ]?\d{7,8}(?!\d)", _mask_factory(3, 4)),
    ("出生日期",        r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*出生|出生(?:于)?\s*\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日", mask_birth),
]

# ---- 金额规则(默认关闭, --amount 启用; 业务上金额脱敏按用途决定) ----
def mask_amount(m):
    """金额掩码: 数字X化, 保留单位(元/万/亿)可读。'壹佰万元整'->'XXX万元整'。"""
    s = m.group()
    s = re.sub(r"[0-9]", "X", s)
    s = re.sub(r"[壹贰叁肆伍陆柒捌玖拾佰仟兆零]", "X", s)
    return s


AMOUNT_ARABIC_PAT = r"(?:[¥￥]\s*)?[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:万元|亿元|万|亿|元|圆|角|分)"
AMOUNT_CN_PAT = r"[壹贰叁肆伍陆柒捌玖拾佰仟兆零]{1,20}(?:万?[圆元]|万元?)(?:整)?"
AMOUNT_RULES = [
    ("金额", AMOUNT_ARABIC_PAT, mask_amount),
    ("金额(大写)", AMOUNT_CN_PAT, mask_amount),
]


# 角色词保护列表(诉讼结构词, 永不脱敏)
ROLE_WORDS = {
    "原告", "被告", "上诉人", "被上诉人", "申请人", "被申请人", "第三人",
    "申诉人", "被申诉人", "再审申请人", "被执行人", "申请执行人",
    "本院", "法院", "审判长", "审判员", "人民陪审员", "书记员", "法官",
    "律师", "代理人", "法定代表人", "委托代理人", "辩护人", "证人",
    "委托诉讼代理人",
}

SENTENCE_SPLIT = re.compile(r"[。！？；\n]")

# ---- 判决书/法律文书结构化增强规则(纯正则, 无需NER) ----
# 公司名匹配前的"阻挡词": 临时占位保护, 防止公司名正则向左吞并角色词/连词
ROLE_BLOCKERS = {
    "原告", "被告", "上诉人", "被上诉人", "申请人", "被申请人", "第三人",
    "本院", "再审申请人", "被执行人", "申请执行人", "申诉人", "被申诉人",
    "利害关系人", "法定代理人",
    "控告人", "被控告人", "报案人", "犯罪嫌疑人", "被告人", "自诉人", "被害人",
    "附带民事诉讼原告人", "附带民事诉讼被告人",
}
# 企业类型后缀: 有限公司/股份公司 + 非公司制企业(有限合伙/普通合伙/个人独资等)
COMPANY_SUFFIX = (r"(?:有限责任公司|股份有限公司|集团有限公司|有限公司|"
                  r"特殊普通合伙(?:企业)?|有限合伙(?:企业)?|普通合伙(?:企业)?|合伙(?:企业)?|"
                  r"个人独资企业|股份合作公司|农民专业合作社)")
# 合伙企业常见"XX合伙企业（有限合伙）"括号式, 类型括号一并吞入
PARTNERSHIP_PAREN = r"(?:[（(](?:有限|普通|特殊普通)合伙[）)])?"
# 公司全称: 后缀前为连续中文(前面非汉字), 合伙企业可带类型括号
# 公司全称 + 可选分支/部门名(分公司/项目部/物业服务中心/办事处/营业部/分行/支行)
COMPANY_PAT = rf"(?<![一-龥])[一-龥]{{2,30}}{COMPANY_SUFFIX}{PARTNERSHIP_PAREN}(?:[一-龥]{{2,20}}(?:分公司|项目部|物业服务中心|办事处|营业部|分行|支行|营业所))?"
# 结构化姓名: 固定标签后的人名(要求冒号或空白分隔, 避免误抓"审判员认为"之类动词)
_NAME_TAGS = (r"附带民事诉讼原告人|附带民事诉讼被告人|委托诉讼代理人|委托代理人|诉讼代理人|"
              r"法定代表人|辩护人|犯罪嫌疑人|被告人|控告人|被控告人|报案人|自诉人|被害人|"
              r"审判长|审判员|人民陪审员|书记员|执行员|助理审判员|代理审判员|"
              r"被告|原告|第三人|上诉人|被上诉人|申请人|被申请人|被执行人|"
              r"申请执行人|申诉人|被申诉人|案外人")
# 标签后可选编号(如"被控告人一：虚构甲"), 再要求冒号/空白分隔
NAME_LABEL_PAT = rf"({_NAME_TAGS})(?:[一二三四五六七八九十]|[1-9])?(?:[：:]\s*|\s+)([一-龥·]{{2,3}})"
# 无分隔列表版: 标签后直接跟姓名, 且姓名后是顿号/逗号/句号/行尾(庭审到庭名单等)
NAME_LIST_PAT = rf"({_NAME_TAGS})([一-龥·]{{2,3}})(?=[、，。；]|$)"
# 刑事/身份标签无分隔直呼: 姓名(非贪婪, 防吞后续字)后跟高频动词短语
# 如"犯罪嫌疑人赵六已到案""被告人张三涉嫌诈骗"(停用词集合兜底防"认为/陈述"误抓)
_CRIM_FOLLOW = (r"已到案|到案|被逮捕|被抓获|被刑事拘留|归案|在逃|在押|涉案|"
                r"于|因|涉嫌|对|向|伙同|指使|系|与|和|等|先后|多次|"
                r"纠集|安排|组织|注册|担任|负责|经营|供述|交代|认罪|案发后")
NAME_CRIM_PAT = rf"({_NAME_TAGS})([一-龥·]{{2,3}}?)(?={_CRIM_FOLLOW})"
# 标签后常见动词/连接词(如"审判员认为,"), 防止无分隔名单误抓
_NAME_STOPWORDS = {
    "认为", "称", "辩称", "主张", "陈述", "表示", "坚持", "拒不",
    "到庭", "未到庭", "提交", "提供", "如实", "确认", "同意",
    "予以", "无法", "可以", "涉嫌", "构成",
}


def _protect_blockers(text):
    """将阻挡词临时替换为占位符(非汉字), 处理完公司名后恢复。"""
    ph_map = {}
    for i, w in enumerate(sorted(ROLE_BLOCKERS, key=len, reverse=True)):
        ph = f"\x01B{i}\x02"
        ph_map[ph] = w
        text = text.replace(w, ph)
    return text, ph_map


def _restore_blockers(text, ph_map):
    for ph, w in ph_map.items():
        text = text.replace(ph, w)
    return text


def redact_judgment_entities(text, pmap, mode):
    """判决书结构化实体: 公司全称 + 标签后的人名。返回 (新文本, 统计)。"""
    stats = {"公司名": 0, "姓名": 0}

    text, ph_map = _protect_blockers(text)

    def comp_repl(m):
        stats["公司名"] += 1
        return pmap.get(m.group(), "company", mode)

    text = re.sub(COMPANY_PAT, comp_repl, text)
    text = _restore_blockers(text, ph_map)

    def name_repl(m):
        tag, name = m.group(1), m.group(2)
        # 过滤: 公司已先伪名化为"X公司", 不得再当人名处理; 动词/连接词不替换
        if name.endswith(("公司", "有限", "企业")) or name in _NAME_STOPWORDS:
            return m.group(0)
        stats["姓名"] += 1
        sep = m.group(0)[len(tag):-len(name)]
        pseudo = pmap.get(name, "person", mode)
        pmap.force.add(name)   # 登记强制名单: 正文直呼姓名也统一替换
        return tag + sep + pseudo

    text = re.sub(NAME_LABEL_PAT, name_repl, text)
    # 无分隔名单版(如"原告虚构甲,"): 标签后紧跟姓名+顿号/逗号/句号
    text = re.sub(NAME_LIST_PAT, name_repl, text)
    # 刑事直呼版(如"犯罪嫌疑人赵六已到案"): 姓名后跟动词短语
    text = re.sub(NAME_CRIM_PAT, name_repl, text)
    # ④ 当事人强制全文替换: 覆盖正文无标签直呼(如"依法对虚构甲立案""均由虚构甲控制")
    if pmap.force:
        for n in sorted(pmap.force, key=len, reverse=True):
            if n in text:
                cnt = text.count(n)
                text = text.replace(n, pmap.get(n, "person", mode))
                stats["姓名"] += cnt
    return text, stats


# ---- 全称↔简称一致性: "虚构测试有限公司(以下简称"虚构公司")" -> 同一伪名 ----
ALIAS_DECL_PAT = re.compile(
    rf"([一-龥]{{2,30}}{COMPANY_SUFFIX}{PARTNERSHIP_PAREN})"
    r"[（(]\s*(?:以下简称|下称|简称)\s*[“\"']?([一-龥A-Za-z0-9]{1,10})[”\"']?\s*[）)]")


def redact_aliases_declare(text, pmap, mode):
    """① 识别'以下简称'声明: 登记简称→与全称同一伪名, 声明处整体替换。
    必须在公司全称替换前执行(此时全称仍在文本中)。"""
    n = [0]
    # 先保护角色词(与公司实体阶段一致), 防止"原告XX合伙企业"前缀被吞进全称
    text, ph_map = _protect_blockers(text)
    def repl(m, ph_map=ph_map):
        full, short = m.group(1), m.group(2)
        for ph, w in ph_map.items():
            full = full.replace(ph, w)
            short = short.replace(ph, w)
        pseudo = pmap.get(full, "company", mode)
        pmap.map[short] = pseudo
        pmap.kind[short] = "company"
        pmap.alias_shorts.add(short)
        n[0] += 1
        return f'{pseudo}（以下简称"{pseudo}"）'
    text = ALIAS_DECL_PAT.sub(repl, text)
    text = _restore_blockers(text, ph_map)
    return text, {"简称声明": n[0]}


def redact_aliases_apply(text, pmap):
    """② 正文简称强制替换(此时全称已伪名化, 简称不会误伤全称)。
    长到短, 容空格; 后接'有限/股份/集团'则视为更长公司名的一部分而跳过。"""
    cnt = 0
    for s in sorted(pmap.alias_shorts, key=len, reverse=True):
        if len(s) < 2 or s in ROLE_WORDS:
            continue
        pseudo = pmap.map.get(s)
        if not pseudo:
            continue
        pattern = "".join(f"{re.escape(ch)}[ \t\r\n]?" for ch in s)
        def sub(m, pseudo=pseudo, text=text):
            if text[m.end():m.end() + 4].startswith(("有限", "股份", "集团")):
                return m.group(0)
            return pseudo
        text, c = re.subn(pattern, sub, text)
        cnt += c
    return text, {"简称替换": cnt}


# =========================================================
# 二、一致性伪名映射(可跨文件复用)
# =========================================================
class PseudonymMap:
    SURNAMES = "王李张刘陈杨赵黄周吴徐孙马朱胡郭何高林罗郑"
    COMPANIES = "甲乙丙丁戊己庚辛壬癸"

    def __init__(self, path=None, custom=None):
        self.path = Path(path) if path else None
        self.map = {}
        self.kind = {}  # 真名 -> person | company
        self.custom = custom or {}  # 自定义假名: {真名: 指定伪名}
        self.alias_shorts = set()  # 全称简称关联登记的简称集合
        self.force = set()  # 已识别当事人强制名单: 正文直呼姓名也全文替换
        self._n = {"person": 0, "company": 0}
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.map = data.get("map", {})
            self.kind = data.get("kind", {})
            self._n["person"] = data.get("person_n", 0)
            self._n["company"] = data.get("company_n", 0)

    def get(self, name, kind="person", mode="pseudonym"):
        if mode == "mask":
            return mask_str(name, 1, 0) if kind == "person" else "*公司"
        if name in self.custom:
            return self.custom[name]
        if name in self.map and self.map[name] != name:
            return self.map[name]
        used = set(self.map.values())
        while True:
            if kind == "person":
                s = self.SURNAMES[self._n["person"] % len(self.SURNAMES)]
                cycle = self._n["person"] // len(self.SURNAMES)
                pseudo = f"{s}某" + (str(cycle + 1) if cycle else '')
            else:
                c = self.COMPANIES[self._n["company"] % len(self.COMPANIES)]
                cycle = self._n["company"] // len(self.COMPANIES)
                pseudo = f"{c}公司" + (str(cycle + 1) if cycle else '')
            self._n[kind] += 1
            # 防撞车: 伪名不得与原名相同(如真实姓名"王某"/公司缩写"甲公司")
            if pseudo not in used and pseudo != name:
                break
        self.map[name] = pseudo
        self.kind[name] = kind
        return pseudo

    def save(self):
        if self.path:
            data = {
                "map": self.map, "kind": self.kind,
                "person_n": self._n["person"], "company_n": self._n["company"],
            }
            self.path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# =========================================================
# 三、三级流水线
# =========================================================
_NER_INSTANCE = None  # 模型单例: 首次加载~15s, 之后复用, 避免逐句重新加载
def redact_rules(text, enable_addr=False, pmap=None, mode="pseudonym",
                 enable_amount=False):
    """第一级: 正则 + 判决书规则 + 简称关联。返回 (新文本, 统计)。"""
    stats = {}
    rules = list(RULES)
    if enable_addr:
        rules.append(("地址(强模式)", ADDR_PAT, _mask_factory(0, 0)))
    if enable_amount:
        rules.extend(AMOUNT_RULES)

    for name, pat, func in rules:
        def repl(m, name=name, func=func):
            stats[name] = stats.get(name, 0) + 1
            return func(m)
        text = re.sub(pat, repl, text)

    if pmap:
        # ① 简称声明(全称仍在文本中时先登记)
        text, s_alias = redact_aliases_declare(text, pmap, mode)
        stats.update(s_alias)
        # ② 判决书实体(公司全称/标签人名)
        text, s1 = redact_judgment_entities(text, pmap, mode)
        stats.update(s1)
        # ③ 正文简称强制替换(此时全称已伪名化)
        text, s_apply = redact_aliases_apply(text, pmap)
        stats.update(s_apply)
    return text, stats


def redact_ner(text, pmap, mode):
    """第二级: PaddleNLP UIE 抽取人名/公司名/地址。未安装则自动跳过。
    模型为模块级单例, 首次调用加载~15s; 批量推理一次前向处理全部句子, 大幅提速。"""
    global _NER_INSTANCE
    try:
        from paddlenlp import Taskflow
    except ImportError:
        return text, {"ner": "skipped(未安装paddlenlp)"}
    if _NER_INSTANCE is None:
        try:
            _NER_INSTANCE = Taskflow("information_extraction",
                                     schema=["人名", "公司名", "地址"], model="uie-base")
        except Exception:
            return text, {"ner": "error(模型初始化失败)"}
    ie = _NER_INSTANCE

    stats = {"人名": 0, "公司名": 0, "地址": 0}
    sents = [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]
    if not sents:
        return text, stats
    try:
        results = ie(sents)   # 批量推理: 一次调用处理全部句子
    except Exception:
        return text, {"ner": "error(批量推理失败)"}
    out = []
    for sent, res in zip(sents, results):
        # 批量返回: list[dict] 每句一个 dict(键=实体类型); 兼容旧版 list[list[dict]]
        ents = {}
        if isinstance(res, dict):
            for k, v in res.items():
                ents.setdefault(k, []).extend(v)
        else:
            for r in res:
                for k, v in r.items():
                    ents.setdefault(k, []).extend(v)
        for kind, names in ents.items():
            for item in names:
                # UIE 返回 {'text': ..., 'start': ..., 'end': ..., 'probability': ...}
                n = item["text"] if isinstance(item, dict) else item
                if len(n) < 2 or n in ROLE_WORDS:
                    continue
                if kind == "人名":
                    sent = sent.replace(n, pmap.get(n, "person", mode))
                    stats["人名"] += 1
                elif kind == "公司名":
                    sent = sent.replace(n, pmap.get(n, "company", mode))
                    stats["公司名"] += 1
                elif kind == "地址":
                    sent = sent.replace(n, "某地")
                    stats["地址"] += 1
        out.append(sent)
    return "\n".join(out), stats


def redact_llm(text, pmap, mode, model="qwen2.5:7b"):
    """第三级: 本地Ollama LLM 兜底(处理复杂实体)。未装Ollama则跳过。"""
    try:
        import requests
    except ImportError:
        return text, {"llm": "skipped(未安装requests)"}
    prompt = (
        "你是法律文书脱敏助手。找出文本中所有指向具体个人的敏感信息: "
        "姓名、身份证号、手机号、银行账号、具体地址(到街道门牌)、公司全称。\n"
        "规则: 1. 保留'原告/被告/本院/第三人'等诉讼角色词, 不要替换; "
        "2. 每个实体只输出一次; 3. 只输出JSON列表, 每项为"
        "{\"type\":\"person|company|address\",\"text\":\"原文\"}, 不要其他文字。\n"
        "文本:\n" + text[:1500]
    )
    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": model, "prompt": prompt, "stream": False,
                  "options": {"temperature": 0}},
            timeout=120)
        content = r.json().get("response", "")
        m = re.search(r"\[.*\]", content, re.S)
        if not m:
            return text, {"llm": "no-json(模型输出异常)"}
        for item in json.loads(m.group()):
            t = item.get("text", "")
            if not t or len(t) < 2 or t in ROLE_WORDS:
                continue
            kind = "company" if item.get("type") == "company" else "person"
            text = text.replace(t, pmap.get(t, kind, mode))
    except Exception:
        return text, {"llm": "error(检查Ollama是否启动)"}
    return text, {"llm": "ok"}


def redact_dict(text, pmap, mode, dict_path):
    """词典强制替换: 名单里的姓名在全文任意位置替换为一致伪名。
    按长度降序处理, 减少子串误伤。用于覆盖正文直呼姓名的场景(如"被告虚构甲签署")。
    dict_path 可为 .txt 文件路径, 或内联名单(list[str], 界面「指定脱敏名单」)。"""
    if not dict_path:
        return text
    if isinstance(dict_path, (list, tuple)):
        names = [str(n).strip() for n in dict_path
                 if len(str(n).strip()) >= 2]
    else:
        p = Path(dict_path)
        if not p.exists():
            print(f"[提示] 词典文件不存在: {dict_path}")
            return text
        names = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines()
                 if len(ln.strip()) >= 2]
    if not names:
        return text
    names.sort(key=len, reverse=True)
    for n in names:
        kind = "company" if n.endswith("公司") else "person"
        pseudo = pmap.get(n, kind, mode)
        # 容忍PDF断行/空格: 词内每个字符间允许夹空白(含换行), 如"示例公\n司"
        pattern = "".join(f"{re.escape(ch)}[ \t\r\n]?" for ch in n)
        text = re.sub(pattern, pseudo, text)
    return text


def redact(text, cfg, pmap, dict_path=None):
    """主流程: 正则 -> 判决书规则 -> NER -> LLM -> 词典强制替换。返回 (新文本, 统计)。"""
    text, stats = redact_rules(
        text, cfg.get("enable_addr", False), pmap,
        cfg.get("mode", "pseudonym"), cfg.get("enable_amount", False))

    if cfg.get("enable_ner", False):
        text, s2 = redact_ner(text, pmap, cfg.get("mode", "pseudonym"))
        stats.update(s2)

    if cfg.get("enable_llm", False):
        text, s3 = redact_llm(text, pmap, cfg.get("mode", "pseudonym"),
                              cfg.get("ollama_model", "qwen2.5:7b"))
        stats.update(s3)

    text = redact_dict(text, pmap, cfg.get("mode", "pseudonym"), dict_path)
    return text, stats


# =========================================================
# 四、文件读写
# =========================================================
def _check_docx_format(path):
    """docx 打开前预检真实格式(zip 包), 识别伪 .docx 并给出清晰提示。
    返回 None 表示正常; 返回 str 为错误信息。"""
    p = Path(path)
    if not p.is_file():
        return f"文件不存在: {p}"
    with open(p, "rb") as f:
        head = f.read(8)
    if head[:2] == b"PK":
        return None  # zip 包(真 .docx), 交给 python-docx
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return ("该文件实际是 Word 97-2003 (.doc) 二进制格式, 仅扩展名为 .docx。\n"
                "请在 Word/WPS 中打开后「另存为」真正的 .docx, 再重新脱敏。")
    if head[:5] == b"{\\rtf":
        return "该文件实际是 RTF 格式, 仅扩展名为 .docx。请另存为 .docx 后再试。"
    return "该文件不是有效的 docx(zip 包), 文件头: %s" % head[:4].hex().upper()


def read_file(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".txt":
        return Path(path).read_text(encoding="utf-8", errors="ignore")
    if suffix == ".docx":
        err = _check_docx_format(path)
        if err:
            raise ValueError(err)
        from docx_text import read_docx_text
        return read_docx_text(path)
    if suffix == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    raise ValueError(f"不支持的格式: {suffix} (支持 txt/docx/pdf; 扫描件请先经 /ocr 转文本)")


# w:br(软换行)/w:tab(制表符)的私有占位标记: 段落拼接时保留, 回写时还原。
# 选用PUA区字符, 避开所有正则字符类与 \x01 系占位符(角色词保护用)。
_MARK_BR = ""
_MARK_TAB = ""


def _run_flat_text(run):
    """run 内完整文本: w:t 内容 + w:br/w:tab 转私有标记(run.text 会丢失它们)。"""
    from docx.oxml.ns import qn
    parts = []
    for child in run._r:
        tag = child.tag
        if tag == qn("w:t"):
            parts.append(child.text or "")
        elif tag == qn("w:br"):
            parts.append(_MARK_BR)
        elif tag == qn("w:tab"):
            parts.append(_MARK_TAB)
    return "".join(parts)


def _set_run_text_keep_marks(run, text):
    """清空 run 内容(保留 rPr), 按标记写回: 标记->w:br/w:tab, 其余->单个w:t。
    不重建 rPr/其他结构, 最大程度保留原格式。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    r = run._r
    for child in list(r):
        if child.tag != qn("w:rPr"):
            r.remove(child)
    pieces = re.split("(%s|%s)" % (_MARK_BR, _MARK_TAB), text)
    for piece in pieces:
        if not piece:
            continue
        if piece == _MARK_BR:
            r.append(OxmlElement("w:br"))
        elif piece == _MARK_TAB:
            r.append(OxmlElement("w:tab"))
        else:
            t = OxmlElement("w:t")
            t.text = piece
            t.set(qn("xml:space"), "preserve")  # 保留前导/尾部空格
            r.append(t)


def _set_para_text_preserve(para, new_text):
    """按原 run 长度分配新文本: run 数量与各自格式不变, 长度增减由末 run 吸收。
    段落的 w:br/w:tab 在拼接时已转为标记, 回写时还原, 不产生无缘由的回车。"""
    runs = para.runs
    if not runs:
        para.add_run(new_text)
        return
    sizes = [len(_run_flat_text(r)) for r in runs]
    idx = 0
    for i, r in enumerate(runs):
        if i == len(runs) - 1:
            _set_run_text_keep_marks(r, new_text[idx:])
        else:
            _set_run_text_keep_marks(r, new_text[idx:idx + sizes[i]])
            idx += sizes[i]


def _merge_stats(total, stats):
    for k, v in stats.items():
        if isinstance(v, str):
            total[k] = v
        else:
            total[k] = total.get(k, 0) + v


def redact_docx(input_path, cfg, pmap, dict_path, out_path):
    """打开原docx, 逐段(含表格内段落)脱敏, 保留原格式(含w:br/w:tab/run格式), 另存; 不覆盖原件。
    跨run实体也能识别: 先拼接全段(标记保护软换行/制表符)再脱敏, 按run长度切分回写。"""
    err = _check_docx_format(input_path)
    if err:
        raise ValueError(err)
    from docx_text import transform_docx
    total = {}
    def transform(text):
        new, stats = redact(text, cfg, pmap, dict_path)
        _merge_stats(total, stats)
        return new
    transform_docx(input_path, out_path, transform)
    return total


def write_docx_from_text(text, out_path):
    """将脱敏文本写入docx(正文: 仿宋/黑色/1.5倍行距/A4), 供 txt/pdf 输入使用。"""
    from docx import Document
    from docx.enum.text import WD_LINE_SPACING
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(3.17)
    style = doc.styles["Normal"]
    style.font.name = "仿宋_GB2312"
    style.font.size = Pt(12)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "仿宋_GB2312")
    for line in text.splitlines():
        p = doc.add_paragraph(line)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    doc.save(out_path)


def deredact(text, pmap):
    """反脱敏: 伪名 -> 原名(逆映射)。仅用于本工具伪名化产物且保有映射文件的文档。
    伪名按长度降序替换, 防止"王某某"被"王某某"的部分前缀先命中。"""
    rev = {}
    for name, pseudo in pmap.map.items():
        if pseudo and name != pseudo and pseudo not in rev:
            rev[pseudo] = name
    if not rev:
        return text, 0
    pattern = re.compile('|'.join(re.escape(pseudo) for pseudo in sorted(rev, key=len, reverse=True)))
    return pattern.subn(lambda match: rev[match.group(0)], text)


def deredact_docx(input_path, map_path, out_path):
    """docx 反脱敏: 逐段(含表格)将伪名替换回原名, 保留原格式(同脱敏的回写机制)。"""
    err = _check_docx_format(input_path)
    if err:
        raise ValueError(err)
    from docx_text import transform_docx
    pmap = PseudonymMap(map_path)
    if not pmap.map:
        raise ValueError(f"映射文件为空或无有效映射: {map_path}")
    total = 0
    def transform(text):
        nonlocal total
        new, n = deredact(text, pmap)
        total += n
        return new
    transform_docx(input_path, out_path, transform)
    return total


def _process_one_deredact(input_path, args):
    """反脱敏单文件: docx 保格式还原; txt/pdf 输出 txt。输出 原名-还原.后缀。"""
    p = Path(input_path)
    suffix = p.suffix.lower()
    if not args.map:
        raise ValueError("反脱敏必须提供 --map 映射文件(json)")
    if suffix == ".docx":
        out_path = _out_path(p, args, "-还原.docx")
        n = deredact_docx(input_path, args.map, out_path)
        print(f"[还原] {p.name} → {out_path} (替换 {n} 处)")
    elif suffix in (".txt", ".pdf"):
        text = read_file(input_path)
        pmap = PseudonymMap(args.map)
        new, n = deredact(text, pmap)
        if not pmap.map:
            raise ValueError(f"映射文件为空或无有效映射: {args.map}")
        out_path = _out_path(p, args, "-还原.txt")
        Path(out_path).write_text(new, encoding="utf-8")
        print(f"[还原] {p.name} → {out_path} (替换 {n} 处)")
    else:
        raise ValueError(f"不支持的格式: {suffix} (反脱敏支持 docx/txt/pdf)")


def load_config(path):
    """读取 config.yaml; 失败则返回默认。enable_ner 的 auto 在此解析。"""
    cfg = {"mode": "pseudonym", "enable_ner": "auto",
           "enable_llm": False, "enable_addr": False,
           "enable_amount": False, "custom_pseudonyms": {},
           "ollama_model": "qwen2.5:7b"}
    if Path(path).exists():
        try:
            import yaml
            cfg.update(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
        except Exception:
            pass
    ner = cfg.get("enable_ner", "auto")
    if ner == "auto":
        try:
            import paddlenlp  # noqa
            cfg["enable_ner"] = True
        except ImportError:
            cfg["enable_ner"] = False
    return cfg


# =========================================================
# 五、自测
# =========================================================
# All names, organisations, identifiers and addresses below are fabricated
# test values. The ID uses an invalid district code; the email is reserved.
SAMPLE = (
    "虚构戊，身份证号11000020000101999X，电话13800000000，"
    "住址：示例市虚构区测试路零号。原告虚构甲测试有限公司与被告"
    "虚构乙测试有限公司签订合同，案号为（2026）虚0000民初99999号。"
    "法定代表人：虚构甲，委托诉讼代理人：虚构乙，其邮箱synthetic@example.invalid。"
    "示例市虚构测试律师事务所律师出庭。审判长 虚构丙。"
    "被告：虚构丁，男，2000年1月1日出生。被告认为，原告主张成立。被告陈述，请求驳回。"
)


def self_test():
    cfg = {"mode": "pseudonym", "enable_ner": False,
           "enable_llm": False, "enable_addr": True}
    pmap = PseudonymMap()
    out, stats = redact(SAMPLE, cfg, pmap)
    print("=== 自测样例输出 ===")
    print(out)
    print("\n=== 替换统计 ===")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    checks = [
        ("身份证号已掩码", "11000020000101999X" not in out),
        ("手机号已掩码", "13800000000" not in out),
        ("案号已泛化(含空格容错)", "99999" not in out and "0000民初" not in out),
        ("邮箱已掩码", "synthetic@" not in out),
        ("公司名已伪名化", "虚构甲测试有限公司" not in out and "虚构乙测试有限公司" not in out),
        ("标签人名已伪名化", "虚构甲" not in out and "虚构乙" not in out and "虚构丙" not in out),
        ("自然人被告已伪名化", "虚构丁" not in out),
        ("角色词保留", "原告" in out and "被告" in out),
        ("律所名已掩码", "虚构测试律师事务所" not in out),
        ("动词不误报(认为/陈述保留)", "认为" in out and "陈述" in out),
    ]
    print("\n=== 校验 ===")
    ok = True
    for name, passed in checks:
        print(f"  [{'通过' if passed else '失败'}] {name}")
        ok = ok and passed
    print("\n全部通过" if ok else "\n有失败项, 请检查")
    return 0 if ok else 1


# =========================================================
# 六、防漏复核 + 脱敏报告
# =========================================================
RESIDUAL_PATS = [
    ("身份证号", r"(?<!\d)\d{17}[\dXx](?!\d)"),
    ("手机号",   r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    ("银行卡号", r"(?<!\d)\d{16,19}(?!\d)"),
    ("电子邮箱", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
]


def check_residual(text, context=16):
    """防漏复核: 扫描输出文本, 找残留的完整敏感明文。返回 [(类型, 明文, 上下文)]。"""
    findings = []
    for name, pat in RESIDUAL_PATS:
        for m in re.finditer(pat, text):
            s = max(0, m.start() - context)
            ctx = text[s:m.end() + context].replace("\n", " ")
            findings.append((name, m.group(), ctx))
    return findings


def write_report(out_path, stats, residual, report_path):
    """生成脱敏报告(合规留痕): 时间/文件/替换统计/防漏复核结果。"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "本地脱敏工具 · 脱敏报告",
        f"时间: {now}",
        f"输出文件: {out_path}",
        "",
        "【替换统计】",
    ]
    for k, v in stats.items():
        lines.append(f"  {k}: {v}")
    lines += ["", "【防漏复核】"]
    if residual:
        lines.append(f"  发现残留 {len(residual)} 处(需人工处理):")
        for kind, val, ctx in residual:
            lines.append(f"  - {kind}: {val} | …{ctx}…")
    else:
        lines.append("  未发现完整身份证/手机/银行卡/邮箱明文")
    Path(report_path).write_text("\n".join(lines), encoding="utf-8")


def read_output_text(out_path):
    """回读输出文件文本(docx含表格), 供残留扫描。"""
    if str(out_path).lower().endswith(".docx"):
        from docx_text import read_docx_text
        return read_docx_text(out_path)
    return Path(out_path).read_text(encoding="utf-8", errors="ignore")


# =========================================================
# 七、CLI 入口
# =========================================================
def main():
    ap = argparse.ArgumentParser(description="本地法律文书脱敏工具 v" + __version__)
    ap.add_argument("input", nargs="?", help="输入文件/目录(txt/docx/pdf; 目录=批量处理全部支持文件)")
    ap.add_argument("--mode", choices=["pseudonym", "mask"], default="pseudonym",
                    help="伪名化(王某/甲公司) 或 掩码(张*/138****)")
    ap.add_argument("--map", default=None, help="伪名映射文件(json), 跨文件保持一致")
    ap.add_argument("--out", default=None, help="输出路径(默认: 原名.脱敏.docx; 若以.txt结尾则输出纯文本)")
    ap.add_argument("--config", default="config.yaml", help="配置文件路径")
    ap.add_argument("--addr", action="store_true", help="启用地址强模式正则(可能误报)")
    ap.add_argument("--amount", action="store_true", help="启用金额脱敏(数字+大写金额, 默认关)")
    ap.add_argument("--dict", default=None, help="姓名词典文件(每行一个, 全文强制替换)")
    ap.add_argument("--check", action="store_true", help="脱敏后残留扫描(防漏复核)")
    ap.add_argument("--report", default=None, nargs="?", const="_auto",
                    help="生成脱敏报告(默认: 输出文件同级 .报告.txt; 可指定路径)")
    ap.add_argument("--deredact", action="store_true",
                    help="反脱敏模式: 用映射文件将伪名还原为原名(需 --map)")
    ap.add_argument("--test", action="store_true", help="运行内置自测")
    args = ap.parse_args()

    if args.test:
        sys.exit(self_test())
    if not args.input:
        ap.print_help()
        sys.exit(1)

    if args.deredact and not args.map:
        ap.error("反脱敏(--deredact)必须指定 --map 映射文件")

    cfg = load_config(args.config)
    cfg["mode"] = args.mode
    if args.addr:
        cfg["enable_addr"] = True
    if args.amount:
        cfg["enable_amount"] = True
    pmap = PseudonymMap(args.map, cfg.get("custom_pseudonyms", {}))
    input_path = Path(args.input)

    if input_path.is_dir():
        files = sorted(p for p in input_path.iterdir()
                       if p.suffix.lower() in (".docx", ".pdf", ".txt"))
        if not files:
            print(f"[提示] 目录内无 docx/pdf/txt 文件: {input_path}")
            sys.exit(0)
        print(f"[批量] 共 {len(files)} 个文件, 共用同一伪名映射")
        for f in files:
            _process_one(str(f), args, cfg, pmap)
    else:
        _process_one(args.input, args, cfg, pmap)

    if pmap.path:
        pmap.save()


def _out_path(p, args, suffix):
    """输出路径计算: args.out 完整路径优先; 其次 args.out_dir 指定输出目录;
    否则默认输出到原文件旁(原名-脱敏/原名-还原)。"""
    if args.out:
        return args.out
    if getattr(args, "out_dir", None):
        return str(Path(args.out_dir) / (p.stem + suffix))
    return str(p.with_suffix("")) + suffix


def _process_one(input_path, args, cfg, pmap):
    """处理单个文件: 脱敏+输出; 可选残留扫描(--check)与脱敏报告(--report)。
    args.deredact 为真时走反脱敏分支。"""
    if getattr(args, "deredact", False):
        return _process_one_deredact(input_path, args)
    p = Path(input_path)
    want_docx = not (args.out and args.out.lower().endswith(".txt"))
    if want_docx and p.suffix.lower() == ".docx":
        out_path = _out_path(p, args, "-脱敏.docx")
        stats = redact_docx(input_path, cfg, pmap, args.dict, out_path)
    elif want_docx:
        out_path = _out_path(p, args, "-脱敏.docx")
        text = read_file(input_path)
        out, stats = redact(text, cfg, pmap, args.dict)
        write_docx_from_text(out, out_path)
    else:
        out_path = _out_path(p, args, "-脱敏.txt")
        text = read_file(input_path)
        out, stats = redact(text, cfg, pmap, args.dict)
        Path(out_path).write_text(out, encoding="utf-8")

    print(f"[完成] {p.name} → {out_path}")
    if str(out_path).lower().endswith('.docx'):
        from docx_text import privacy_warnings
        warnings = privacy_warnings(out_path)
        if warnings:
            print('[待人工复核] 以下内容未自动清理，对外发送前请检查：' + '、'.join(warnings))
    print("[统计] " + " | ".join(f"{k}={v}" for k, v in stats.items()
                                  if not isinstance(v, str)))
    notes = [v for v in stats.values() if isinstance(v, str)]
    for n in notes:
        print(f"[提示] {n}")

    residual = []
    if args.check:
        residual = check_residual(read_output_text(out_path))
        if residual:
            print(f"[!] 残留 {len(residual)} 处:")
            for kind, val, ctx in residual[:10]:
                print(f"    - {kind}: {val} | …{ctx}…")
            if len(residual) > 10:
                print(f"    …其余 {len(residual) - 10} 处见报告")
        else:
            print("[OK] 残留扫描: 无完整身份证/手机/银行卡/邮箱明文")

    if args.report:
        rp = args.report if args.report != "_auto" else str(out_path) + ".报告.txt"
        write_report(out_path, stats, residual, rp)
        print(f"[报告] {rp}")


if __name__ == "__main__":
    main()
