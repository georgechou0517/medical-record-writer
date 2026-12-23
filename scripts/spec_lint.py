#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规范病历书写 :: spec_lint.py —— 人卫十版住院病历规范校验（零依赖）

对照 `references/specs/dabingli.md` 检查可机检条目。

用法
----
    python spec_lint.py 病历.md --draft      # 初稿：待补充不算错
    python spec_lint.py 病历.md              # 定稿
    python spec_lint.py 病历.md --json
    python spec_lint.py 病历.md --strict     # warn 也算失败

退出码
------
    0  通过（可含警告）
    1  存在 error
    2  文件或参数错误
"""
from __future__ import annotations

import argparse
import json
import re
import sys

PENDING = "【待补充】"

# ---------------------------------------------------------------- 规范常量

# 十版章节顺序（R03）：位置必须递增；月经史/生育史按性别判定
REQUIRED_ORDER = [
    ("一般项目", ["一般项目"]),
    ("主诉", ["主诉"]),
    ("现病史", ["现病史"]),
    ("既往史", ["既往史"]),
    ("系统回顾", ["系统回顾"]),
    ("个人史", ["个人史"]),
    ("婚姻史", ["婚姻史"]),
    ("月经史", ["月经史"]),
    ("生育史", ["生育史"]),
    ("家族史", ["家族史"]),
    ("体格检查", ["体格检查"]),
    ("专科情况", ["专科情况"]),
    ("辅助检查", ["辅助检查"]),
    ("病历摘要", ["病历摘要", "病例摘要", "病史摘要"]),
    ("初步诊断", ["初步诊断", "入院诊断"]),
    ("医师签名", ["医师签名", "签名"]),
]

FEMALE_ONLY = {"月经史", "生育史"}
# 儿科病例不需要婚姻史、生育史
PEDS_SKIP = {"婚姻史", "生育史"}
# 新生儿科/NICU 不写系统回顾
NEONATAL_SKIP = {"系统回顾"}
# 儿科个人史四项
PEDS_HISTORY_ITEMS = ["出生史", "喂养史", "生长发育史", "预防接种史"]
# 新生儿科 / NICU：个人史只留出生史（主）与喂养史（辅）
NEONATAL_HISTORY_ITEMS = ["出生史", "喂养史"]
NEONATAL_HINTS = ("新生儿", "NICU", "早产儿", "日龄", "生后")
RE_NEONATAL_AGE = re.compile(r"年\s*龄\s*[:：]?\s*\d+\s*(?:小时|时|天|日|周)")
# 新生儿出生史须含要素
NEONATAL_BIRTH_ITEMS = {
    "胎龄/孕周": r"胎龄|孕\s*\d+\s*[+\-]?\s*\d*\s*周|早产",
    "出生体重": r"出生体重|\d{3,4}\s*(?:g|克|kg|千克)",
    "Apgar 评分": r"Apgar|阿普加",
}
RE_AGE = re.compile(r"年\s*龄\s*[:：]?\s*(\d{1,2})\s*岁?")
# 产科病例判定
OBSTETRIC_HINTS = ("产妇", "产科", "孕产妇", "待产", "临产", "产房")
RE_OBSTETRIC_CHIEF = re.compile(r"停经|妊娠|孕\s*\d|G\d+\s*P\d+|孕产")
# 产科现病史须含的新生儿信息
OBSTETRIC_ITEMS = {
    "分娩方式": r"顺产|剖宫产|阴道分娩|自然分娩|产钳|胎头吸引|剖宫",
    "出生体重": r"出生体重|\d{3,4}\s*(?:g|克|kg|千克)",
    "Apgar 评分": r"Apgar|阿普加",
    "窒息/抢救情况": r"窒息|抢救|复苏",
}
RE_AGE_ANY = re.compile(r"(\d{1,2})\s*岁")

ALIASES = dict(REQUIRED_ORDER)

# 无体格检查时连带删除的章节
EXAM_DEPENDENT = {"体格检查", "专科情况", "病历摘要", "初步诊断"}

# 体格检查必写项（R03/R04）
# 体格检查必写项：按「自然语言段落」识别内容关键词，不再依赖小标题
EXAM_ITEMS = [
    ("一般状况", r"发育|营养|神志|体位|查体合作"),
    ("皮肤、黏膜", r"皮肤"),
    ("淋巴结", r"淋巴结"),
    ("头颅", r"头颅"),
    ("眼", r"眼睑|结膜|巩膜|瞳孔"),
    ("耳", r"耳廓|外耳道|乳突|听力"),
    ("鼻", r"鼻"),
    ("口腔", r"口唇|口腔|扁桃体|腭垂|牙龈"),
    ("颈部", r"颈部|颈软|气管|甲状腺"),
    ("胸部", r"胸廓"),
    ("肺", r"肺"),
    ("心脏", r"心前区|心尖搏动|心率|心律|心音"),
    ("桡动脉", r"桡动脉|脉搏"),
    ("周围血管征", r"毛细血管搏动|枪击音|水冲脉"),
    ("腹部", r"腹部|腹软|腹平"),
    ("肛门、直肠", r"肛门|直肠"),
    ("外生殖器", r"外生殖器"),
    ("脊柱", r"脊柱"),
    ("四肢", r"四肢"),
    ("神经反射", r"生理反射|病理反射|脑膜刺激征|反射"),
]

# 生命体征首行：T: P: R: BP:
RE_VITALS = re.compile(r"T\s*[:：].*P\s*[:：].*R\s*[:：].*BP\s*[:：]", re.I)

# 体格检查里出现的小标题（出现 2 个以上说明还在分项罗列）
EXAM_HEAD_WORDS = (
    "一般状况", "皮肤、黏膜", "皮肤黏膜", "淋巴结", "头部及其器官",
    "颈部", "胸部", "肺", "心脏", "桡动脉", "周围血管征", "腹部",
    "肛门、直肠", "肛门直肠", "外生殖器", "脊柱", "四肢", "神经反射",
)

# R28 淋巴结
LYMPH_NODES = ["耳前", "耳后", "枕部", "颌下", "颈前", "颈后", "锁骨上", "腋窝", "滑车上", "腹股沟", "腘窝"]
LYMPH_SUBGROUPS = ["尖群", "中央群", "胸肌群", "肩胛下群", "外侧群", "上群", "下群"]

# R29 神经反射（十版：颈项强直）
REFLEXES = [
    "角膜反射", "腹壁反射", "提睾反射",
    "肱二头肌", "肱三头肌", "膝腱", "跟腱",
    "Babinski", "Oppenheim", "Gordon", "Chaddock", "Hoffmann",
    "颈项强直", "Kernig", "Brudzinski",
]

# R18 系统回顾（十版名称）
SYSTEMS = [
    "呼吸系统", "循环系统", "消化系统", "泌尿系统",
    "血液系统", "内分泌及代谢系统", "神经精神系统", "肌肉骨骼系统",
]

HPI_KEYWORDS = ["精神", "睡眠", "食欲", "大便", "小便", "体重", "体力"]

DIAGNOSIS_WORDS = ["炎", "癌", "瘤", "梗死", "综合征", "溃疡", "结石", "梗阻", "衰竭", "感染"]

# 必须逐段紧邻的病史区块（R03 段间不留空行，仅作 info 提示）
BLOCK_LABELS = ["个人史", "婚姻史", "月经史", "生育史", "家族史"]

# 引号检查用病名词表（只收具体病名，不收症状）
DISEASE_TERMS = [
    "高血压", "糖尿病", "冠心病", "脑卒中", "脑梗死", "脑出血", "心肌梗死", "心力衰竭",
    "慢性阻塞性肺疾病", "支气管哮喘", "哮喘", "肺炎", "肺结核", "结核", "病毒性肝炎",
    "乙型肝炎", "乙肝", "丙型肝炎", "肝硬化", "胃炎", "消化性溃疡", "胃溃疡", "十二指肠溃疡",
    "阑尾炎", "胆囊炎", "胆石症", "胰腺炎", "肾炎", "肾病综合征", "慢性肾脏病", "尿路感染",
    "贫血", "白血病", "淋巴瘤", "甲状腺功能亢进", "甲状腺功能减退", "痛风", "类风湿关节炎",
    "系统性红斑狼疮", "癫痫", "帕金森病", "阿尔茨海默病", "精神分裂症", "抑郁症",
    "肺癌", "胃癌", "肝癌", "结直肠癌", "乳腺癌", "宫颈癌", "前列腺癌", "骨折",
    "白内障", "青光眼", "血友病", "白化病", "唐氏综合征", "性病",
]

# 引号检查白名单（含这些后缀但不是药名/手术名的词）
QUOTE_WHITELIST = ["胸片", "平片", "X线片", "X 线片", "照片", "胶片", "卡片", "切片", "图片",
                   "术前", "术后", "术中", "手术史", "手术", "骨折"]

# 易被更长的普通词包含、需看后一字的病名（避免「急性病容」误判为「性病」）
CONTEXT_EXCLUDE = {
    "性病": {"容"},   # 急性病容 / 慢性病容
    "结核": set(),
    "贫血": {"貌"},
    "乙肝": {"疫"},   # 乙肝疫苗
}

RE_AUX = re.compile(
    r"（\s*(?:\d{4}\.\d{2}\.\d{2}|约\s*\d{4}\s*年(?:\s*\d{1,2}\s*月)?)\s*[，,]\s*[^）]+?）\s*示\s*[:：]"
)
RE_TIME_ABBR = re.compile(r"(?<![A-Za-z])\d+\s*(?:d|h|w|mo|y)(?![A-Za-z])")
# 错误日期写法
RE_DATE_DASH = re.compile(r"\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}")
RE_DATE_CN = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
# 未补零：2026.12.4
RE_DATE_UNPADDED = re.compile(r"(?<!\d)(\d{4})\.(\d{1,2})\.(\d{1,2})(?!\d)")
# 相对日期（允许带不确定标记的大致日期）
RE_RELATIVE_NUM = re.compile(r"(?<![\d.])(?:\d+\s*余?|半|几|数)\s*(?:分钟|小时|天|日|周|个?月|年)\s*前")
# 近期相对词：无论是否加「约」都不合格（1–2 天内完全可以说清）
RE_RELATIVE_HARD = re.compile(r"昨日|昨天|前日|前天|今晨|今晚|昨晚")
# 较远相对词：加「约」可接受
RE_RELATIVE_SOFT = re.compile(r"上周|上个月|上月|去年|今年")
# 不确定标记
UNCERTAIN_MARKERS = ("约", "大约", "近", "将近", "左右", "前后", "余")
RE_SYS_NUM = re.compile(r"^\s*(?:[（(]?\d+[.、)）]|[①②③④⑤⑥⑦⑧⑨⑩])")
RE_PLACEHOLDER_OLD = re.compile(r"【待填写")
RE_PENDING = re.compile(r"【待补充[^】]*】")
RE_GENDER = re.compile(r"性\s*别\s*[:：]?\s*(男|女)")
# 月经式：上下分式（分数线 + 上方分子 + 下方分母）
RE_FRAC_BAR = re.compile(r"[—–─\-_=]{3,}")
RE_FRAC_LATEX = re.compile(
    r"\\frac\s*\{\s*(\d{1,2}(?:\s*[~～]\s*\d{1,2})?)\s*\}"
    r"\s*\{\s*(\d{1,2}(?:\s*[~～]\s*\d{1,2})?)\s*\}"
)
RE_MEN_LMP = re.compile(r"LMP\s*(\d{4}\.\d{2}\.\d{2})", re.I)
RE_MEN_MENO = re.compile(r"(\d{1,2})\s*岁绝经")
RE_MEN_NUM = re.compile(r"(\d{1,2})(?:\s*[~～]\s*(\d{1,2}))?")
RE_CHILDBEARING = re.compile(r"(\d+)\s*[-－—–]\s*(\d+)\s*[-－—–]\s*(\d+)\s*[-－—–]\s*(\d+)")
RE_OP_SUFFIX = re.compile(r"[\u4e00-\u9fa5]{2,10}(?:切除术|根治术|吻合术|置换术|成形术|引流术|造瘘术|修补术|固定术|植入术|剖宫产术)")
RE_DRUG_SUFFIX = re.compile(r"[\u4e00-\u9fa5A-Za-z0-9]{2,12}(?:缓释片|控释片|注射液|口服液|胶囊|颗粒|软膏|滴眼液|气雾剂|栓剂|片)")
QUOTE_OPEN = "“「‘"
QUOTE_CLOSE = "”」’"

TIP_RULES = [
    ("R05", "病名/药名/手术名加中文双引号", ["双引号"]),
    ("R22", "月经史用月经式", ["月经式"]),
    ("R27", "生命体征含身高体重", ["身高"]),
    ("R30", "心脏浊音界须注明左锁骨中线", ["左锁骨中线"]),
    ("R31", "专科情况不重复前文", ["专科"]),
]

DRAFT_SOFT_CODES = {
    "allergy", "reflexes", "lymph_nodes", "lymph_groups", "exam_empty", "peds_history", "obstetric_history",
}


# ---------------------------------------------------------------- 工具

def _heading_lines(text: str):
    """返回 [(字符偏移, 去装饰后的行文本)]，跳过引用块与空行。"""
    out = []
    off = 0
    for line in text.splitlines(True):
        s = line.strip()
        if s and not s.startswith(">"):
            t = re.sub(r"^#{1,6}\s*", "", s).strip("*").strip()
            out.append((off, t))
        off += len(line)
    return out


def _match_heading(t: str, aliases):
    for a in aliases:
        if t == a or t.startswith(a + "：") or t.startswith(a + ":") or t.startswith(a + " "):
            return True
    return False


def find_label(text: str, aliases):
    """按标题行定位章节，避免正文里的「体格检查：」等字样误判。"""
    for off, t in _heading_lines(text):
        if _match_heading(t, aliases):
            return off
    return -1


def slice_between(text: str, start_aliases, end_aliases):
    """按标题行截取章节正文，避免把标题行切半。"""
    s = find_label(text, start_aliases)
    if s == -1:
        return ""
    e = len(text)
    for off, t in _heading_lines(text):
        if off <= s:
            continue
        if _match_heading(t, end_aliases):
            e = off
            break
    return text[s:e]


def _num_range(s: str):
    """解析「3」或「3~5」，返回 (下限, 上限) 或 None。"""
    m = RE_MEN_NUM.search(s)
    if not m:
        return None
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    return (min(a, b), max(a, b))


def _menstrual_right(right: str):
    """返回右侧类型：lmp / meno / missing_lmp / missing_meno / none。"""
    if RE_MEN_MENO.search(right):
        return "meno"
    if RE_MEN_LMP.search(right):
        return "lmp"
    has_date = bool(re.search(r"\d{4}\.\d{2}\.\d{2}", right))
    has_num = bool(re.search(r"\d{1,2}", right))
    if has_date:
        return "missing_lmp"
    if has_num:
        return "missing_meno"
    return "none"


def _parse_menstrual(section: str):
    """解析月经式。返回 dict(ok, status, age, period, cycle)。

    期望版面：
            行经期天数（可用 3~5 表示波动）
    初潮年龄 —————————— LMP 2026.11.20   或   50岁绝经
            月经周期天数（可用 28~30）
    """
    m = RE_FRAC_LATEX.search(section)
    if m:
        p, c = _num_range(m.group(1)), _num_range(m.group(2))
        return {"ok": bool(p and c), "status": "latex", "age": None, "period": p, "cycle": c}

    lines = [l.rstrip() for l in section.splitlines()]
    for i, line in enumerate(lines):
        bar = RE_FRAC_BAR.search(line)
        if not bar:
            continue
        left, right = line[:bar.start()], line[bar.end():]
        above = next((l for l in reversed(lines[:i]) if l.strip()), "")
        below = next((l for l in lines[i + 1:] if l.strip()), "")
        period, cycle, age = _num_range(above), _num_range(below), _num_range(left)
        if not (period and cycle and age):
            continue
        kind = _menstrual_right(right)
        if kind in ("lmp", "meno"):
            return {"ok": True, "status": kind, "age": age, "period": period, "cycle": cycle}
        return {"ok": False, "status": kind, "age": age, "period": period, "cycle": cycle}
    return {"ok": False, "status": "no_bar", "age": None, "period": None, "cycle": None}


def _char_count(text: str) -> int:
    body = re.sub(r"^#{1,6}\s+.*$", "", text, flags=re.M)
    body = re.sub(r"^>.*$", "", body, flags=re.M)
    body = body.replace(PENDING, "")
    body = re.sub(r"[#*`|>\s\-—–]", "", body)
    return len(body)


def _strip_tips(text: str) -> str:
    return re.sub(r"^>.*$", "", text, flags=re.M)


RE_AGE_TEXT = re.compile(r"年\s*龄\s*[:：]?\s*([0-9０-９]+\s*(?:岁|个月|月|天|日|小时|时|周))")


def _age_text(text: str):
    m = RE_AGE_TEXT.search(text)
    return m.group(1).replace(" ", "") if m else ""


def _age(text: str):
    m = RE_AGE.search(text)
    if not m:
        m = RE_AGE_ANY.search(text)
    return int(m.group(1)) if m else None


def _gender(text: str):
    m = RE_GENDER.search(text)
    return m.group(1) if m else ""


def _in_placeholder(text: str, idx: int) -> bool:
    """判断 idx 是否落在某个【…】占位符里。"""
    left = text.rfind("【", 0, idx)
    if left == -1:
        return False
    right = text.find("】", left)
    return right != -1 and idx < right


def _quoted_spans(text: str):
    """返回所有中文引号区间 [(open_idx, close_idx), ...]。"""
    spans = []
    stack = []
    for i, ch in enumerate(text):
        if ch in QUOTE_OPEN:
            stack.append(i)
        elif ch in QUOTE_CLOSE and stack:
            a = stack.pop()
            spans.append((a, i))
    return spans


def _is_quoted(text: str, start: int, end: int, spans) -> bool:
    """词是否完整落在某个引号区间内。"""
    return any(a < start and end <= b for a, b in spans)


def find_unquoted_terms(text: str):
    hits = []
    seen = set()
    spans = _quoted_spans(text)
    for term in DISEASE_TERMS:
        start = 0
        while True:
            i = text.find(term, start)
            if i == -1:
                break
            start = i + len(term)
            if term in QUOTE_WHITELIST or _is_quoted(text, i, i + len(term), spans) or _in_placeholder(text, i):
                continue
            nxt = text[i + len(term)] if i + len(term) < len(text) else ""
            if nxt in CONTEXT_EXCLUDE.get(term, set()):
                continue
            key = (i, term)
            if key in seen:
                continue
            seen.add(key)
            hits.append(term)
    for rx in (RE_OP_SUFFIX, RE_DRUG_SUFFIX):
        for m in rx.finditer(text):
            term = m.group(0)
            if any(w in term for w in QUOTE_WHITELIST):
                continue
            nxt = text[m.end():m.end() + 1]
            if nxt in ("状", "影", "层", "子"):   # 片状影 / 片子
                continue
            if _is_quoted(text, m.start(), m.end(), spans) or _in_placeholder(text, m.start()):
                continue
            hits.append(term)
    out = []
    for h in hits:
        if h not in out and not any(h != o and h in o for o in hits):
            out.append(h)
    return out[:8]


# ---------------------------------------------------------------- 检查

def lint(text: str, draft: bool = False, fmt: str = "dabingli", age_mode: str = "auto"):
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "message": message})

    raw = text
    body = _strip_tips(text)
    gender = _gender(body)
    is_admission = fmt == "admission"

    chief_text = slice_between(body, ["主诉"], ["现病史"])
    is_obstetric = any(h in body for h in OBSTETRIC_HINTS) or bool(
        RE_OBSTETRIC_CHIEF.search(chief_text))

    demo = slice_between(body, ["一般项目"], ["主诉"])
    age = _age(demo) if demo else None
    if age is None:
        age = _age(body)
    age_text = _age_text(demo) if demo else _age_text(body)
    is_neonatal = any(h in body for h in NEONATAL_HINTS) or bool(
        RE_NEONATAL_AGE.search(demo or ""))
    if age_mode == "peds":
        is_peds = True
    elif age_mode == "adult":
        is_peds = False
    else:
        is_peds = (age is not None and age <= 14) or ("患儿" in body) or is_neonatal
    if age_mode == "adult":
        is_neonatal = False

    # 占位符风格
    if RE_PLACEHOLDER_OLD.search(body):
        add("error", "placeholder_style", "出现【待填写】，本技能统一用【待补充】")
    pendings = RE_PENDING.findall(body)
    if pendings:
        add("info", "pending", f"仍有 {len(pendings)} 处【待补充】，交付时须列清单交使用者回填")
    elif not draft:
        pass

    # 日期格式：一律 yyyy.mm.dd
    dash = RE_DATE_DASH.findall(body)
    cn = RE_DATE_CN.findall(body)
    if dash or cn:
        samples = (dash + cn)[:3]
        add("error", "date_format",
            f"日期格式错误，必须写成 yyyy.mm.dd（如 2026.12.04）：{'、'.join(samples)}")
    unpadded = [m.group(0) for m in RE_DATE_UNPADDED.finditer(body)
                if len(m.group(2)) != 2 or len(m.group(3)) != 2]
    if unpadded:
        add("error", "date_format",
            f"日期月/日未补零：{'、'.join(unpadded[:3])}，应写 2026.12.04 这种两位格式")

    # 相对日期：必须带「约」等不确定标记，否则应写绝对日期
    def _has_marker(text, start, token):
        if "余" in token:
            return True
        window = text[max(0, start - 5):start]
        return any(mk in window for mk in UNCERTAIN_MARKERS)

    hpi_text = slice_between(body, ["现病史"], ["既往史"])
    day_hits = []
    bad_rel = []
    for m in RE_RELATIVE_NUM.finditer(body):
        tok = m.group(0)
        if _has_marker(body, m.start(), tok):
            continue
        # 现病史里的「X 天前」是病程，应写「第X天」
        if re.search(r"(?:天|日)\s*前$", tok) and tok in hpi_text:
            day_hits.append(tok)
        else:
            bad_rel.append(tok)
    if day_hits:
        uniq = []
        for r in day_hits:
            if r not in uniq:
                uniq.append(r)
        add("error", "day_index",
            f"现病史病程不用「{'、'.join(uniq[:3])}」，改用「第X天」："
            f"如「患者咳嗽、咳痰第 3 天」；具体日期用 yyyy.mm.dd")
    bad_rel += RE_RELATIVE_HARD.findall(body)
    for m in RE_RELATIVE_SOFT.finditer(body):
        if not _has_marker(body, m.start(), m.group(0)):
            bad_rel.append(m.group(0))
    if bad_rel:
        uniq = []
        for r in bad_rel:
            if r not in uniq:
                uniq.append(r)
        add("error", "relative_date",
            f"相对日期「{'、'.join(uniq[:5])}」未带不确定标记。能确定具体日期就写 yyyy.mm.dd；"
            f"确实记不清或年代久远，写「约 X 年前」「约 X 周前」")

    # 主诉按天计病程时，现病史宜出现「第X天」
    _chief = slice_between(body, ["主诉"], ["现病史"])
    m_day = re.search(r"(\d+)\s*天", _chief)
    if m_day and hpi_text and PENDING not in hpi_text and not is_neonatal:
        if not re.search(r"第\s*\d+\s*天", hpi_text):
            add("info", "day_index",
                f"主诉以「{m_day.group(0)}」计病程，现病史未见「第X天」表述，建议写成「…第 {m_day.group(1)} 天」")

    # 体格检查有无：仅有标题、全是【待补充】的，视同没有
    exam_present = find_label(body, ["体格检查"]) != -1
    exam_text = slice_between(body, ["体格检查"], ["专科情况", "辅助检查"])
    exam_body = re.sub(r"^#{1,6}.*$", "", exam_text, flags=re.M)
    exam_body = re.sub(r"【待补充[^】]*】", "", exam_body)
    exam_body = "\n".join(l for l in exam_body.splitlines() if not RE_VITALS.search(l))
    exam_filled = exam_present and len(re.sub(r"\s", "", exam_body)) > 20
    has_exam = exam_filled

    # 章节齐全 + 顺序（入院记录免病历摘要；无查体免查体相关章节）
    required = [(n, a) for n, a in REQUIRED_ORDER if not (gender == "男" and n in FEMALE_ONLY)]
    if is_admission:
        required = [(n, a) for n, a in required if n != "病历摘要"]
    if is_peds:
        required = [(n, a) for n, a in required if n not in PEDS_SKIP]
    if is_neonatal:
        required = [(n, a) for n, a in required if n not in NEONATAL_SKIP]
    if not has_exam:
        required = [(n, a) for n, a in required if n not in EXAM_DEPENDENT]
    missing = [name for name, aliases in required if find_label(body, aliases) == -1]
    if missing:
        add("error", "structure", f"缺少章节：{'、'.join(missing)}")
    positions = [(name, find_label(body, aliases)) for name, aliases in required]
    positions = [(n, p) for n, p in positions if p != -1]
    for (n1, p1), (n2, p2) in zip(positions, positions[1:]):
        if p2 < p1:
            add("error", "order", f"章节顺序错误：「{n2}」出现在「{n1}」之前")
            break

    # 无查体：连带章节必须一并删除
    if not has_exam:
        _END = {
            "病历摘要": ["病历摘要", "病例摘要", "病史摘要"],
            "初步诊断": ["初步诊断", "入院诊断"],
        }
        _NEXT = {
            "病历摘要": ["初步诊断", "入院诊断", "医师签名", "签名"],
            "初步诊断": ["医师签名", "签名"],
        }

        def _real_content(name):
            if find_label(body, _END[name]) == -1:
                return False
            seg = slice_between(body, _END[name], _NEXT[name])
            seg = re.sub(r"^#{1,6}.*$", "", seg, flags=re.M)
            seg = re.sub(r"【待补充[^】]*】", "", seg)
            return len(re.sub(r"[\s\W]", "", seg)) > 5

        stray = [name for name in ("病历摘要", "初步诊断") if _real_content(name)]
        if exam_present:
            add("error", "exam_empty",
                "体格检查章节存在但没有实际内容。材料无查体就整节删除，不要留【待补充】占位")
        if stray:
            add("error", "exam_dependent",
                f"未提供体格检查，却保留了依赖它的章节：{'、'.join(stray)}。"
                f"应连「体格检查」一起删除")
        if not exam_present and not stray:
            add("info", "exam_omitted",
                "未提供体格检查，已按无查体处理：病历不含体格检查、专科情况、病历摘要、初步诊断")

    # 产科现病史：新生儿出生史与喂养史
    if is_obstetric:
        hpi = slice_between(body, ["现病史"], ["既往史"])
        miss = [k for k, pat in OBSTETRIC_ITEMS.items() if not re.search(pat, hpi, re.I)]
        if miss:
            add("error", "obstetric_history",
                f"产科现病史缺新生儿信息：{'、'.join(miss)}。"
                f"须写明分娩方式、出生体重、Apgar 评分、有无窒息抢救")
        if hpi and "喂养" not in hpi:
            add("info", "obstetric_history", "可补充新生儿喂养方式（母乳/人工/混合）")

    # 儿科个人史
    if is_peds:
        hist = slice_between(body, ["个人史"], ["婚姻史", "家族史"])
        items = NEONATAL_HISTORY_ITEMS if is_neonatal else PEDS_HISTORY_ITEMS
        miss = [k for k in items if k not in hist]
        if miss:
            if is_neonatal:
                add("error", "peds_history",
                    f"新生儿个人史缺：{'、'.join(miss)}。新生儿科/NICU 个人史只写出生史（为主）"
                    f"与喂养史（为辅）两项")
            else:
                add("error", "peds_history",
                    f"儿科个人史缺：{'、'.join(miss)}。儿科须写出生史（围产期）、喂养史、"
                    f"生长发育史、预防接种史四项")
        if is_neonatal:
            miss2 = [k for k, pat in NEONATAL_BIRTH_ITEMS.items()
                     if not re.search(pat, hist, re.I)]
            if miss2:
                add("info", "peds_history", f"新生儿出生史建议写明：{'、'.join(miss2)}")
        if age is not None and age >= 14 and "冶游" not in hist:
            add("warn", "peds_history", "患儿已满 14 岁，个人史应询问并记录冶游史")

    # 体格检查必写项（住院病历适用；入院记录可简明）
    # 体格检查：首行生命体征 + 一整段书面语
    if has_exam and exam_text:
        lines = [l.strip() for l in exam_text.splitlines() if l.strip()]
        body_lines = lines[1:]  # 去掉「## 体格检查」标题行，保留其后的内容与原小标题
        first = body_lines[0] if body_lines else ""
        if not RE_VITALS.search(first):
            add("error", "exam_vitals",
                "体格检查首行应为生命体征「T:… P:… R:… BP:…」，"
                "如 T:36.5℃ P:92次/分 R:20次/分 BP:118/76mmHg")
        if "身高" not in exam_text or "体重" not in exam_text:
            add("info", "vitals", "未写身高、体重（十版建议记录，可附在生命体征行末）")

        heads = 0
        for l in body_lines[1:]:
            t = re.sub(r"^#{2,6}\s*", "", l).strip("*").strip()
            if re.match(r"^#{2,6}\s", l) or t in EXAM_HEAD_WORDS:
                heads += 1
        if heads >= 2:
            add("error", "exam_prose",
                "体格检查被拆成了「一般状况／皮肤黏膜／淋巴结…」多个小标题。"
                "应合并成一段连续的书面语，首行只留生命体征")

        if "未引出" in exam_text:
            add("info", "reflex_phrasing", "神经反射写「未引出」，建议改为「阴性」表述")

        if not is_admission:
            miss = [name for name, pat in EXAM_ITEMS if not re.search(pat, exam_text)]
            if miss:
                add("warn", "exam_items", f"体格检查未见以下内容：{'、'.join(miss)}")

    # 淋巴结
    if has_exam and "淋巴结" in exam_text and not is_admission and not is_neonatal:
        lymph = exam_text[exam_text.find("淋巴结"):][:600]
        miss = [n for n in LYMPH_NODES if n not in lymph]
        if miss:
            add("warn", "lymph_nodes", f"淋巴结漏写：{'、'.join(miss)}")
        miss_sub = [n for n in LYMPH_SUBGROUPS if n not in lymph]
        if miss_sub:
            add("info", "lymph_groups", f"腋窝/腹股沟分组未写全：{'、'.join(miss_sub)}")

    # 神经反射
    if has_exam and ("神经反射" in exam_text or "神经系统" in exam_text) and not is_admission:
        anchor = "神经反射" if "神经反射" in exam_text else "神经系统"
        neuro = exam_text[exam_text.find(anchor):]
        miss = [r for r in REFLEXES if r not in neuro]
        if miss:
            add("error", "reflexes", f"神经反射漏写：{'、'.join(miss)}")
        if "未引出" in neuro:
            add("info", "reflex_phrasing", "神经反射写「未引出」，建议改「阴性」表述更规范")

    # 心脏浊音界：可用表格，也可用文字（「心界不大」+ 左锁骨中线距离）
    if not is_admission and exam_filled:
        has_border_table = any("肋间" in l and "|" in l for l in body.splitlines())
        if has_border_table and "左锁骨中线" not in body:
            add("error", "cardiac_border", "心脏浊音界表未注明「左锁骨中线距前正中线」距离")
        elif not has_border_table and "心界" not in body:
            add("warn", "cardiac_border",
                "未描述心脏浊音界。可写「心界不大」并注明左锁骨中线距前正中线距离，或画表")

    # 系统回顾
    sys_text = slice_between(body, ["系统回顾"], ["个人史"])
    if sys_text and not is_admission:
        miss = [s for s in SYSTEMS if s not in sys_text]
        # 检测旧版名称
        legacy = [s for s in ["泌尿生殖系统", "造血系统", "内分泌系统及代谢"] if s in sys_text]
        if miss:
            add("error", "systems", f"系统回顾缺系统：{'、'.join(miss)}")
        if legacy:
            add("warn", "systems", f"使用了第八版系统名：{'、'.join(legacy)}，十版为「泌尿系统、血液系统、内分泌及代谢系统」")
        for line in sys_text.splitlines():
            if line.strip().startswith(("#", ">")):
                continue
            if RE_SYS_NUM.match(line):
                add("error", "systems_numbering",
                    f"系统回顾出现数字编号：「{line.strip()[:16]}」，各系统前不可标数字")
                break

    # 主诉
    chief = slice_between(body, ["主诉"], ["现病史"])
    if chief:
        b = re.sub(r"^#+\s*主诉\s*$", "", chief, flags=re.M)
        b = re.sub(r"[#\s]", "", b)
        n = _char_count(b)
        if n > 20 and PENDING not in b:
            add("warn", "chief_length", f"主诉 {n} 字，超过 20 字")
        if PENDING not in b and not re.search(r"\d+(?:余)?\s*(分钟|小时|天|周|个月|月|年)", b):
            add("warn", "chief_duration", "主诉未写持续时间")
        hit = [w for w in DIAGNOSIS_WORDS if w in b and PENDING not in b]
        if hit:
            add("warn", "chief_diagnosis", f"主诉疑似含诊断词（{'、'.join(hit)}），主诉只写症状与时间")

    # 现病史
    hpi = slice_between(body, ["现病史"], ["既往史"])
    if hpi and PENDING not in hpi and not is_neonatal:
        miss = [k for k in HPI_KEYWORDS if k not in hpi]
        if len(miss) >= 3:
            add("warn", "hpi_general", f"现病史一般情况缺项：{'、'.join(miss)}")
        m = RE_TIME_ABBR.search(hpi)
        if m:
            add("error", "time_abbr", f"现病史出现时间英文缩写「{m.group(0)}」，须写「1 天」「5 小时」")

    # 过敏史
    if "过敏" not in body:
        add("error", "allergy", "未写过敏史（既往史须含食物或药物过敏史；未提供写【待补充】）")

    # 月经史（上下分式）
    men = slice_between(body, ["月经史"], ["生育史"])
    if gender == "女":
        if not men:
            add("error", "menstrual_formula", "女性病历缺月经史")
        elif PENDING in men:
            add("info", "menstrual_formula", "月经史为【待补充】，须回填月经式")
        else:
            r = _parse_menstrual(men)
            if not r["ok"]:
                st = r["status"]
                if st == "missing_lmp":
                    msg = "育龄期女性末次月经前须加「LMP」，写成「LMP 2026.11.20」，三个字母不能省"
                elif st == "missing_meno":
                    msg = "绝经后须写成「50岁绝经」，不能只写年龄数字"
                elif st == "no_bar":
                    msg = ("月经史不是月经式。须写成上下分式：上方行经期天数、下方月经周期天数，"
                           "左侧初潮年龄；右侧育龄期写「LMP 2026.11.20」，绝经后写「50岁绝经」")
                else:
                    msg = "月经式右侧须为「LMP 2026.11.20」（育龄期）或「50岁绝经」（绝经后）"
                add("error", "menstrual_formula", msg)
            else:
                bad = []
                if r["age"]:
                    a0, a1 = r["age"]
                    if not (8 <= a0 and a1 <= 20):
                        bad.append(f"初潮 {a0}岁" if a0 == a1 else f"初潮 {a0}~{a1} 岁")
                p0, p1 = r["period"]
                if not (1 <= p0 and p1 <= 10):
                    bad.append(f"经期 {p0}天" if p0 == p1 else f"经期 {p0}~{p1} 天")
                c0, c1 = r["cycle"]
                if not (15 <= c0 and c1 <= 60):
                    bad.append(f"周期 {c0}天" if c0 == c1 else f"周期 {c0}~{c1} 天")
                if bad:
                    add("info", "menstrual_range", f"月经式数值异常：{'、'.join(bad)}，请核对")

    # 生育史
    cb = slice_between(body, ["生育史"], ["家族史"])
    if gender == "女" and cb and PENDING not in cb:
        if not RE_CHILDBEARING.search(cb):
            add("warn", "childbearing_format",
                "生育史应为「足月分娩数-早产数-流产或人流数-存活数」，如 1-0-1-1")

    # 辅助检查
    aux = slice_between(body, ["辅助检查"],
                        ["病历摘要", "病例摘要", "病史摘要", "初步诊断", "入院诊断", "医师签名", "签名"])
    if aux:
        lines = [l.strip() for l in aux.splitlines()
                 if l.strip() and not l.strip().startswith(("#", ">", "|", "-", "【"))]
        bad = [l for l in lines if not RE_AUX.search(l) and PENDING not in l]
        if bad:
            add("error", "aux_format",
                f"辅助检查 {len(bad)} 行不符合「检查名（YYYY.MM.DD，机构）示：结果」，首行：{bad[0][:28]}")

    # 病历摘要
    summary = slice_between(body, ["病历摘要", "病例摘要", "病史摘要"], ["初步诊断", "入院诊断"])
    if summary and PENDING not in summary and not is_admission:
        n = _char_count(summary)
        if n > 300:
            add("error", "summary_length", f"病历摘要 {n} 字，超过 300 字")
        if not re.search(r"[男女]", summary):
            add("warn", "summary_format", "病历摘要未写性别")
        if not re.search(r"\d+\s*(?:岁|个月|小时|天|日)", summary):
            add("warn", "summary_format", "病历摘要未写年龄")

    # 初步诊断
    diag = slice_between(body, ["初步诊断", "入院诊断"], ["医师签名", "签名"])
    if diag:
        rows = [l for l in diag.splitlines() if re.match(r"^\s*\d+\s*[.、．]", l.strip())]
        if not rows:
            add("error", "diagnosis", "初步诊断未按 1. 2. 编号")
        noquote = [r for r in rows if not any(q in r for q in QUOTE_OPEN + QUOTE_CLOSE) and PENDING not in r]
        if noquote:
            add("error", "diagnosis",
                f"初步诊断病名未加中文双引号：{noquote[0].strip()[:24]}")

    # 引号规则
    scan = "\n".join(
        l for l in body.splitlines()
        if l.strip() and not l.strip().startswith(("#", ">", "|"))
    )
    unq = find_unquoted_terms(scan)
    if unq:
        add("warn", "quote_terms",
            f"疑似未加中文双引号的病名/药名/手术名：{'、'.join(unq)}（示例，可能更多）")

    # 抄写提示（仅对骨架/模板检查，成品病历不要求）
    if PENDING in body or "书写提示" in body:
        tip_lines = [l for l in raw.splitlines() if l.strip().startswith(">")]
        missing_tips = [
            (code, desc) for code, desc, keys in TIP_RULES
            if not any(all(k in l for k in keys) for l in tip_lines)
        ]
        if missing_tips:
            detail = "；".join(f"{c} {d}" for c, d in missing_tips)
            add("info", "tips", f"缺少 {len(missing_tips)} 条书写提示：{detail}")

    if draft:
        for it in issues:
            if it["code"] in DRAFT_SOFT_CODES and it["level"] in ("error", "warn"):
                it["level"] = "info"
                it["message"] = "[初稿模式降级] " + it["message"]

    return {
        "issues": issues,
        "gender": gender or "未识别",
        "age": age,
        "peds": is_peds,
        "neonatal": is_neonatal,
        "age_text": age_text,
        "obstetric": is_obstetric,
        "summary": {
            "error": sum(1 for i in issues if i["level"] == "error"),
            "warn": sum(1 for i in issues if i["level"] == "warn"),
            "info": sum(1 for i in issues if i["level"] == "info"),
        },
    }


LEVEL_TAG = {"error": "[ERROR]", "warn": "[WARN ]", "info": "[INFO ]"}


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="spec_lint.py",
        description="人卫十版住院病历规范校验（对照 references/specs/dabingli.md）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：python spec_lint.py examples/output-dabingli.md --draft",
    )
    ap.add_argument("file", help="待校验病历文件（UTF-8）")
    ap.add_argument("--draft", action="store_true", help="初稿模式：待补充与占位不报 error")
    ap.add_argument("--format", choices=["dabingli", "admission"], default="dabingli",
                    help="dabingli=住院病历（默认）；admission=入院记录（免病历摘要、体格检查可简明）")
    ap.add_argument("--age-mode", choices=["auto", "peds", "adult"], default="auto",
                    help="auto=按年龄≤14或出现「患儿」判定；peds/adult 强制指定")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    ap.add_argument("--strict", action="store_true", help="把 warn 也视为失败")
    args = ap.parse_args(argv)

    try:
        with open(args.file, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"错误：无法读取 {args.file}（{e}）", file=sys.stderr)
        return 2

    result = lint(text, draft=args.draft, fmt=args.format, age_mode=args.age_mode)

    if args.json:
        print(json.dumps({"file": args.file, **result}, ensure_ascii=False, indent=2))
    else:
        s = result["summary"]
        print(f"规范病历书写 spec_lint（人卫十版）· {args.file}")
        who = f"性别识别：{result['gender']}"
        if result.get("age_text"):
            who += f"　年龄：{result['age_text']}"
        elif result["age"] is not None:
            who += f"　年龄：{result['age']} 岁"
        if result.get("neonatal"):
            mode = "新生儿"
        elif result["peds"]:
            mode = "儿科"
        elif result.get("obstetric"):
            mode = "产科"
        else:
            mode = "成人"
        who += "　模式：" + mode
        print(who)
        print("-" * 64)
        if not result["issues"]:
            print("规范校验通过，未发现问题。")
        for i in result["issues"]:
            print(f"{LEVEL_TAG[i['level']]} {i['code']:<20} {i['message']}")
        print("-" * 64)
        print(f"结果：{s['error']} error · {s['warn']} warn · {s['info']} info")

    if result["summary"]["error"]:
        return 1
    if args.strict and result["summary"]["warn"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
