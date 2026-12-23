# 规范病历书写 · 开发者文档

> 面向需要修改规则、调整模板或二次分发的技术人员。普通使用者请读 [README.md](README.md)。

**版本 26.12.2**　**许可 MIT-0**

按《诊断学》**人卫第 10 版**第六篇第二章「病历书写格式及内容」（印刷页 532–544）生成中文住院病历 / 入院记录的 Agent Skill。

> 派生自 [f123v/case-rewriter](https://github.com/f123v/case-rewriter)（MIT）。原版面向「按某校规范改写教学病例」，本版改为从病人材料直接生成十版格式病历，并加入六项硬性约束。

---

## 一、相对上游的改动

| # | 改动 | 落点 |
|---|---|---|
| 1 | 所有具体病名、药名、治疗方法/手术名用中文双引号 `“”`（上游仅要求入院诊断加引号） | `SKILL.md` 铁律 1；`references/quotation-rules.md`；`spec_lint.py:quote_terms` |
| 2 | 月经史改用月经式——**上下分式** | `SKILL.md` 铁律 2；模板；`spec_lint.py:menstrual_formula` |
| 3 | 材料未提及一律【待补充】，禁止编造与默认值填充 | `SKILL.md` 铁律 3；全模板；`spec_lint.py:placeholder_style/pending` |
| 4 | 先输出对话初稿，再询问导出格式 | `SKILL.md` 铁律 4 + Step 6–7 |
| 5 | 日期两档：能确定写 `yyyy.mm.dd`，记不清写「约 X 年前」 | `SKILL.md` 铁律 5；`spec_lint.py:date_format/relative_date` |
| 6 | 格式全面对齐人卫十版（上游按第八版） | `references/specs/dabingli.md`；模板；`spec_lint.py` 章节表 |

### 十版与第八版的关键差异

- 章节：**婚姻史 / 月经史 / 生育史 分列**，不再是「婚育史 / 月经生育史」。
- 生育史：`足月分娩数-早产数-流产或人流数-存活数` + 避孕措施。
- 系统回顾：**泌尿系统 / 血液系统 / 内分泌及代谢系统**。
- 诊断标题：**初步诊断**（另有修正诊断）。
- 生命体征：含身高、体重六项。
- 神经部分：**神经反射**；脑膜刺激征写「颈项强直」。
- **不设**「诊疗计划」——属首次病程记录。

---

## 二、目录结构

```
规范病历书写/
├── SKILL.md                        # 主入口：十一条铁律 + 七步工作流
├── LICENSE                         # MIT-0
├── THIRD-PARTY-NOTICES.md          # 上游 MIT 声明 + 教材引用说明
├── README.md                       # 面向医护 / 医学生
├── DEVELOPERS.md                   # 本文件
├── CHANGELOG.md
├── references/
│   ├── specs/dabingli.md           # 十版逐条规则 R01–R32（含页码出处，另有 R04a–R04e、R22a 等派生条目）
│   ├── templates/dabingli.md       # 住院病历填写骨架
│   ├── templates/admission.md      # 入院记录（简版）
│   ├── quotation-rules.md          # 引号规则、词表与判定法
│   ├── rewrite-matrix.md           # 可改/不可改矩阵
│   └── ethics.md                   # 使用边界
├── scripts/
│   ├── spec_lint.py                # 十版规范校验（核心）
│   ├── lint_case.py                # 通用一致性
│   ├── deid.py                     # 脱敏
│   ├── scaffold.py                 # 生成空骨架
│   └── _miniyaml.py                # 零依赖 YAML 子集
└── examples/output-dabingli.md     # 合格样例（0 error / 0 warn）
```

---

## 三、脚本用法

零依赖，Python 3.9+，仅标准库。

```bash
# 生成空骨架
python scripts/scaffold.py --format dabingli -o 病历.md
python scripts/scaffold.py --format admission -o 入院记录.md

# 初稿校验（【待补充】不算错）
python scripts/spec_lint.py 病历.md --draft

# 定稿校验（【待补充】残留会报错）
python scripts/spec_lint.py 病历.md

# 入院记录模式（免病历摘要，体格检查可简明）
python scripts/spec_lint.py 入院记录.md --format admission

# 机器可读输出
python scripts/spec_lint.py 病历.md --json
```

退出码：`0` 通过（可含 warn）、`1` 存在 error、`2` 文件或参数错误。

---

## 三·五、环境检测与无 Python 模式

### 决策流程

```
读 .runtime.json
  ├─ 有 mode → 直接采用（不检测、不问用户）
  └─ 无
      ├─ python/python3/py -3 ≥ 3.9 且 spec_lint.py 存在 → script
      └─ 未安装
          ├─ 评估设备/网络/权限
          ├─ 可装 → 询问用户
          │    ├─ 同意 → 安装 → 复验
          │    │    ├─ 成功 → script (installed)
          │    │    └─ 失败 → no_python (install_failed)
          │    └─ 拒绝 → no_python (user_declined)
          ├─ 不可装 → no_python (not_installable)
          └─ 说不准 → 询问用户（讲明不确定点）
```

**未安装 ≠ 不可安装。** 不要一检测失败就降级，先做三维评估。

### 可行性评估三维

| 维度 | 判据 |
|---|---|
| 设备 | Windows 10/11、macOS 11+、主流 Linux；剩余磁盘 ≥ 500 MB |
| 网络 | 能访问 python.org 或国内镜像（清华 TUNA / 阿里云 / 华为云 / 中科大） |
| 权限 | 能装到用户目录即可（winget `--scope user`、`brew`、官方安装包免管理员）；组策略/白名单禁止安装则不可行 |

### 安装方式优先级

1. `winget install -e --id Python.Python.3.12 --scope user`（Windows，免管理员）
2. `brew install python@3.12`（macOS）
3. `sudo apt install python3` / `dnf install python3`（Linux，需 sudo）
4. 国内镜像下载官方安装包（华为云 `mirrors.huaweicloud.com/python/`），USB 拷入亦可
5. 以上都不行 → `not_installable`

安装后**必须复验**版本 ≥ 3.9 且能跑 `spec_lint.py`，失败如实记录原因。

### `.runtime.json` 结构

```json
{
  "mode": "script",
  "python_ok": true,
  "python_cmd": "python",
  "version": "3.13.14",
  "reason": "already_installed",
  "env": {"os": "Windows 11", "arch": "AMD64"},
  "checked_at": "2026-12-04"
}
```

`mode`：`script` | `no_python`。
`reason`：`already_installed` | `installed` | `user_declined` | `install_failed` | `not_installable`。

只有三种情况重测：文件不存在、用户说换机/重装、用户主动要求。**记了 `no_python` 之后不再劝装。**

### 无 Python 模式

`SKILL.md` 第八节是**自包含**的：骨架 + 18 项自检清单 + 报告写法。只拷贝这一个文件也能出稿，`scripts/` 与 `references/` 属于增强项。

维护时要保证两边一致：**改动 `spec_lint.py` 的任一检查项，必须同步改 SKILL.md 第八节的清单表**，否则无 Python 环境会漏检。反过来也一样。

两边目前对应的检查项：

| spec_lint | 第八节清单 |
|---|---|
| `structure` / `order` | 1、2 |
| `chief_*` | 3 |
| `hpi_general` / `time_abbr` | 4 |
| `allergy` | 5 |
| `systems` | 6 |
| `quote_terms` | 7 |
| `menstrual_formula` / `menstrual_range` | 8 |
| `childbearing_format` | 9 |
| `date_format` / `relative_date` | 10 |
| `exam_vitals` / `exam_prose` / `exam_items` / `vitals` / `lymph_nodes` / `reflexes` / `cardiac_border` | 11 |
| `peds_history` / `structure`（儿科裁剪） | 17 |
| `obstetric_history` | 18 |
| `exam_omitted` / `exam_empty` / `exam_dependent` | 11 的裁剪规则 |
| `aux_format` | 13 |
| `summary_*` | 14 |
| `diagnosis` | 15 |
| `pending` / `placeholder_style` | 16 |

---

## 四、校验项

| 代号 | 检查内容 | 级别 |
|---|---|---|
| `structure` | 十版 16 个章节是否齐全（男性免月经史、生育史；无查体免查体相关章节） | error |
| `exam_omitted` | 无查体，已按无查体处理（不含体格检查、专科情况、病历摘要、初步诊断） | info |
| `exam_empty` | 体格检查章节存在但无实际内容 | error |
| `exam_dependent` | 无查体却保留了病历摘要/初步诊断 | error |
| `order` | 章节顺序是否递增 | error |
| `peds_history` | 儿科个人史四项；新生儿科仅出生史+喂养史；满 14 岁冶游史 | error/warn |
| `obstetric_history` | 产科现病史须含新生儿分娩方式/出生体重/Apgar/窒息抢救 | error |
| `exam_items` | 体格检查段落是否覆盖 20 个部位 | warn |
| `exam_vitals` | 首行是否为 `T: P: R: BP:` 格式 | error |
| `exam_prose` | 是否被拆成多个小标题（应为一段书面语） | error |
| `vitals` | 是否记录身高、体重 | info |
| `lymph_nodes` | 浅表淋巴结 11 组 | warn |
| `reflexes` | 神经反射是否写全 | error |
| `cardiac_border` | 心脏浊音界表须注明左锁骨中线距离；无表则须有「心界」描述 | error/warn |
| `systems` | 系统回顾 8 系统（十版名称） | error |
| `chief_length` / `chief_duration` / `chief_diagnosis` | 主诉 ≤20 字、含时长、不含诊断词 | warn |
| `hpi_general` / `time_abbr` | 现病史六要素；时间不用 1d/5h 缩写 | warn/error |
| `allergy` | 既往史须有过敏史表述 | error |
| `quote_terms` | 病名/药名/手术名未加中文双引号 | warn |
| `menstrual_formula` | 女性月经史是否为上下分式；育龄期须带 `LMP`，绝经须带「岁绝经」 | error |
| `menstrual_range` | 初潮 8–20 岁、经期 1–10 天、周期 15–60 天 | info |
| `childbearing_format` | 生育史是否为「足月-早产-流产-存活」 | warn |
| `date_format` | 日期非 `yyyy.mm.dd` 或月日未补零 | error |
| `relative_date` | 相对日期未带「约」等标记；或用了「昨日」等近期词 | error |
| `aux_format` | 辅助检查「检查名（日期，机构）示：结果」 | error |
| `summary` | 病历摘要 ≤300 字、含性别年龄 | warn |
| `diagnosis` | 初步诊断编号 + 病名加引号 | error |
| `placeholder_style` | 误用【待填写】 | error |
| `pending` | 统计【待补充】 | info |
| `tips` | 骨架的书写提示是否齐全 | info |

**`--draft` 只降级四项**：`allergy`、`reflexes`、`lymph_nodes`、`lymph_groups`——这四项受占位符直接影响。其余格式类错误在初稿阶段照样报，避免真错误被静默放过。

---

## 五、如何调整规则

**改章节 / 必写项**：改 `references/specs/dabingli.md`（规则文本）→ 同步 `references/templates/*.md`（骨架）→ 改 `scripts/spec_lint.py` 顶部的 `REQUIRED_ORDER` / `EXAM_ITEMS` / `SYSTEMS` / `REFLEXES` 常量。

**换学校或本院规范**：复制 `references/specs/dabingli.md` 另存为 `references/specs/本院.md`，按十版逐条对齐改写；`spec_lint.py` 的常量同步调整。**不要**只改模板不改校验，否则校验会与模板打架。

**改引号词表**：`references/quotation-rules.md` 是文档，实际词表在 `scripts/spec_lint.py` 的 `DISEASE_TERMS`。两边要一起改。

**改月经式版面**：`scripts/spec_lint.py:_parse_menstrual()` 按「分数线 + 上行分子 + 下行分母 + 左侧年龄 + 右侧日期/绝经年龄」解析；改版面必须同步改这个函数。

---

## 六、测试基线

```
examples/output-dabingli.md                → 0 error · 0 warn · 0 info
references/templates/dabingli.md --draft   → 0 error · N info
references/templates/admission.md --draft --format admission → 0 error
```

改动后至少保证这三条不回退。负向用例建议覆盖：横排月经史、散文月经史、未加引号病名、`2026-12-04`、`2026.12.4`、`10 天前`、`【待填写】`、男性缺月经史。

---

## 六·五、SkillHub 打包

发布到 SkillHub 的 zip **必须**把 `SKILL.md` 放在包根目录（不套外层文件夹）。以下文件**不得**进包：

| 排除项 | 原因 |
|---|---|
| `.git/` `.idea/` `.vscode/` `node_modules/` | 与技能无关 |
| `__pycache__/` `*.pyc` | 编译缓存 |
| `.runtime.json` | 本机 Python 检测缓存，进包会让别人跳过首次检测 |
| `.gitignore` | SkillHub 规范不允许出现 |
| `LICENSE` | SkillHub 规范不允许出现；LICENSE 只留在仓库里 |

> `LICENSE` 不进包不影响授权——MIT-0 本身不要求随分发附带；上游 MIT 的署名义务由 **`THIRD-PARTY-NOTICES.md`** 承担，该文件**必须留在包里**。

打完包用官方 CLI 校验一遍：

```bash
skillhub publish medical-record-writer-<版本>.zip --dry-run
# 期望输出：✓ Dry-run passed: medical-record-writer@<版本>
```

打包时建议用 `ZIP_DEFLATED`，并把文件权限统一写成 `0644`（`create_system=3`），避免 Windows 权限位带进包。

---

## 七、许可

MIT-0。可自由使用、修改、再分发，无需署名。完整条款见 `LICENSE`。
上游 MIT 声明与教材引用说明见 `THIRD-PARTY-NOTICES.md`——**再分发时请一并保留该文件**。
