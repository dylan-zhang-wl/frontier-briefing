# -*- coding: utf-8 -*-
"""中文按词组换行（v3.1）：组装时在词组之间插入看不见的换行点 U+200B（零宽空格），
网页上配合 CSS 的 word-break: keep-all，一行只在这些点、空格和标点处断开，不会把“融资”拆成两行。

怎么切：
1. BudouX（Google 出的开源断行工具，Apache-2.0，用它的简体中文模型）先按“词组”切。
2. 它的中文模型偶尔会切进词里面（10-31 实测：“融资现寻求”切成 融｜资现，“数据中心”切成 数据｜中｜心，
   “开放权重”切成 开｜放权｜重），所以再用 jieba（开源中文分词，MIT）把关：只保留 jieba 也认为是词边界的切点。
3. 几条排版规矩：书名号《》里不切；10 个字以内的引号“…”里不切；括号开头后、标点前不切；英文单词和数字内部不切；
   空格旁不加（空格本来就能换行）；数字和后面的单位、日期的“月”和日子之间不断（那个空格换成不换行空格）。
4. 上标记号 [^s07] 和粗体记号 ** 原样保留，不往里面插。
5. 两个工具在同一处切错时的补漏（2026-11-21 加，环境变量 FD_ZH_WRAP_GLUE=off 关掉，和加以前逐字相同）：
   第 2 条只能拦住"一个切错、一个没切"的；两个工具都不认识的词，往往切在同一处，取交集也拦不住。11-16 视频
   "担任下｜一任 CEO"（BudouX 切 下｜一任，jieba 切 下/一任）、11-20 视频摘录卡"平头｜哥国产芯片"（两个都切 平头｜哥）、
   同期"下｜一｜财年"就是这样。只拿掉换行点、不加新的，也不往 jieba 里加词（加词会挪动旁边的词边界）：
   · 数量短语不断开：上、下、这、那、每、同、另、前、后紧跟"一"、再跟一个汉字时，这三个字中间不换行（下一任、下一财年、同一家）；
   · 名词后面跟一个单字名词不断开：jieba 词性标注（jieba.posseg）里前一个是两字以上的名词、后一个是单字名词（n、ng）时，
     两者之间不换行（平头哥、网页版、调用量）。这类单字多半是词尾，甩到下一行就是拆词。
6. 第二批补漏（2026-12-08 加，环境变量 FD_ZH_WRAP_GLUE2=off 关掉，和加以前逐字相同；同样只拿掉能换行的地方、不加）：
   · 一个数分两截写的不断开："约 2 万 4 千篇"（12-07 视频对比卡条尾折成"约 2 万｜4 千篇"）。断的不是换行点，是"万"和"4"之间那个
     普通空格：第 3 条只管"数字＋空格＋汉字"，管不到"万＋空格＋数字"。万后面跟 几千、几百，亿后面跟 几千、几百、几万的，
     中间的空格换成不换行空格，和后面的量词也不断；"2 万 3 万"这类两个数照旧能断；
     连着后面粘住的字超过 6 个字宽的不粘（"1 亿 2000 万美元"）：对比卡条尾一栏约 5.5 个字宽，粘死了会折成三行、"美元"单掉一行；
   · 动词和宾语中间插了"了、过、着"的不断开：三样都是单字，而且去掉中间那个字是 jieba 词典里的词（露了面→露面、受了损→受损。
     11-30 视频引语卡"露了｜面"）；
   · 单字动词＋"走"不断开（拷走，12-01 视频时间轴"拷｜走"）；"能走多远"的"能"这类助动词不算。
7. 正反问不断开（2027-01-02 加，环境变量 FD_ZH_WRAP_GLUE3=off 关掉，和加以前逐字相同；同样只拿掉换行点）：同一个字夹着"不"或"没"的
   三个字（能不能、会不会、有没有、要不要）中间不换行。01-01 网页今日一词"什么、能｜不能不寄，车主应该说了算"：两个工具都在"能"后面切。

依赖（只在组装时用，网页运行时不需要）：budoux、jieba，装在 ~/.venvs/frontier-daily：
    uv pip install --python ~/.venvs/frontier-daily/bin/python budoux jieba
"""
import logging
import os
import re

WJ = "\u2060"     # 连接符（word joiner）：看不见，表示“这里不许换行”
ZW = "\u200b"     # 零宽空格：看不见，只表示“这里可以换行”
NBSP = "\u00a0"   # 不换行空格：看起来是空格，但不在这里换行
TOKEN = re.compile(r"(\[\^s\d+\]|\*\*)")
CJK = re.compile(r"[\u3400-\u9fff]")
OPEN = "（「『“‘《〈【〔([{"
CLOSE = "）」』”’》〉】〕)]}，。、；：！？…—·%,.;:!?"
LATIN = re.compile(r"[A-Za-z0-9'’.\-_&+/]")   # 英文单词、数字和词里面的撇号、连字符、小数点
MONEY_UNIT = re.compile(r"(?:美|欧|日|港|人民)?元|英镑|美金")

_parser = None
_jieba = None
_NAMES = None   # 不许从中间断开的名字（v3.2）：来自《英文名表》《读音表》里的中文写法，如 IT之家、36氪、SK 海力士、Apple 智能


def _load_names():
    """读《英文名表》《读音表》里所有带中文的多字名字；含西文和中文混写的（IT之家、Apple 智能）也在内。"""
    global _NAMES
    if _NAMES is not None:
        return _NAMES
    names = set()
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        import yaml
        for fn in ("英文名表.yaml", "读音表.yaml"):
            p = os.path.join(root, "pipeline", "prompts", fn)
            if not os.path.isfile(p):
                continue

            def walk(x, key=""):
                if isinstance(x, dict):
                    for k, v in x.items():
                        walk(v, k)
                elif isinstance(x, list):
                    for v in x:
                        walk(v, key)
                elif isinstance(x, str) and key in ("zh", "写法", "也可写", "音译", "") and len(x) <= 16:
                    names.add(x.strip())
            walk(yaml.safe_load(open(p, encoding="utf-8")))
    except ImportError:
        pass
    # 只留：带中文、至少两个字、而且不是整句话的名字
    names = {n.strip("《》") for n in names if CJK.search(n) and len(n.strip("《》")) >= 2 and not re.search(r"[，。；：！？]", n)}
    _NAMES = sorted(names, key=len, reverse=True)
    return _NAMES
STATS = {"strings": 0, "budoux": 0, "kept": 0, "extra": 0, "glued": 0}
GLUE_ENV = "FD_ZH_WRAP_GLUE"   # 2026-11-21：两个工具同错时的补漏（文件头第 5 条）；写 off 关掉
_OFF = ("off", "0", "false", "no", "关", "关闭", "关掉")
DEM_ONE = re.compile(r"[上下这那每同另前后]一(?=[\u4e00-\u9fff])")   # 数量短语：下一任、同一家、前一天
GLUE2_ENV = "FD_ZH_WRAP_GLUE2"   # 2026-12-08：第二批补漏（文件头第 6 条）；写 off 关掉
GLUE3_ENV = "FD_ZH_WRAP_GLUE3"   # 2027-01-02：正反问（文件头第 7 条）；写 off 关掉
A_NOT_A = re.compile(r"([\u4e00-\u9fff])[不没]\1")
_GAP = "[ " + NBSP + ZW + "]*"
_NUM = r"[0-9][0-9.,]*" + _GAP
ONE_NUMBER = re.compile(r"(?<![A-Za-z0-9.,])" + _NUM + "(?:万" + _GAP + _NUM + "[千百]|亿" + _GAP + _NUM + "(?:[千百]万?|万))"
                        + "(?:" + ZW + "(?=[篇个人名家位条台块张片枚颗辆架套件种项次份字元美吨米]))?")
ONE_NUMBER_MAX = 6          # 一个数连着后面粘住的字，最多几个字宽才粘（_width 的算法）
AUX_V = "能会要想该可得敢肯愿"      # 助动词：后面的"走"是另一个动词（能｜走多远）
NOUN_L = ("vn", "j")          # 前一个词：词性以 n 开头（n、nr、ns、nt、nrt……）或 vn、j 的算名词；
NOT_L = ("nz",)               #   nz 不算（jieba 词典把"转载自"标成 nz，"转载自｜科创板日报"这类会被误粘）
NOUN_1 = ("n", "ng")          # 单字名词


def glue_on():
    """补漏开着没有：环境变量 FD_ZH_WRAP_GLUE 写 off／0／关…… 就关，其余（包括没设）都开。"""
    return str(os.environ.get(GLUE_ENV) or "").strip().lower() not in _OFF


def glue2_on():
    """第二批补漏开着没有：规则同 glue_on，环境变量是 FD_ZH_WRAP_GLUE2。"""
    return str(os.environ.get(GLUE2_ENV) or "").strip().lower() not in _OFF


def glue3_on():
    """正反问那一条开着没有：规则同 glue_on，环境变量是 FD_ZH_WRAP_GLUE3。"""
    return str(os.environ.get(GLUE3_ENV) or "").strip().lower() not in _OFF


def _glue2_positions(seg):
    """第二批补漏里看词的两条（文件头第 6 条后两点）：返回不许换行的位置，写法同 _glue_positions。"""
    no = set()
    if not re.search("[了过着走]", seg):
        return no
    try:
        import jieba.posseg as pseg
        toks = [(w, f) for w, f in pseg.cut(seg)]
        known = _jieba.dt.FREQ
    except Exception:  # noqa: BLE001  词性标注出错就不补，不挡组装
        return no
    if "".join(w for w, _ in toks) != seg:
        return no
    pos = 0
    for k, (w, _f) in enumerate(toks):
        if k and len(w) == 1 and CJK.match(w):
            a, fa = toks[k - 1]
            if w == "走" and len(a) == 1 and fa in ("v", "vg") and a not in AUX_V:
                no.add(pos)
            if k >= 2 and a in ("了", "过", "着") and len(toks[k - 2][0]) == 1 and known.get(toks[k - 2][0] + w):
                no.update((pos - 1, pos))
        pos += len(w)
    return no


def _one_number(s):
    """一个数分两截写的（2 万 4 千篇）中间不换行：去掉里面的换行点，空格换成不换行空格。s 是加好换行点的整段。"""
    def one(m):
        t, j = m.group(0).replace(ZW, "").replace(" ", NBSP), m.end()
        while j < len(s) and s[j] not in ZW + " *[" + CLOSE + OPEN:      # 后面到下一个能换行的地方为止，都和这个数连在一起
            j += 1
        return t if _width(t + s[m.end():j]) <= ONE_NUMBER_MAX else m.group(0)
    return ONE_NUMBER.sub(one, s)


def _glue_positions(seg):
    """补漏（文件头第 5 条）：返回这一段里不许换行的位置（位置 i 指 seg[i-1] 和 seg[i] 之间）。只会拿掉换行点。"""
    no = set()
    for m in DEM_ONE.finditer(seg):
        no.update((m.start() + 1, m.start() + 2))
    try:
        import jieba.posseg as pseg
        toks = [(w, f) for w, f in pseg.cut(seg)]
    except Exception:  # noqa: BLE001  词性标注出错就只用上面那条，不挡组装
        return no
    if "".join(w for w, _ in toks) != seg:
        return no
    pos, prev = 0, None
    for w, f in toks:
        if prev and len(w) == 1 and CJK.match(w) and f in NOUN_1 and len(prev[0]) >= 2 and CJK.match(prev[0][-1]) \
                and ((prev[1][:1] == "n" and prev[1] not in NOT_L) or prev[1] in NOUN_L):
            no.add(pos)
        pos += len(w)
        prev = (w, f)
    return no


def load(extra_words=()):
    """第一次用时载入 BudouX 和 jieba；extra_words 是要整体保留的词（如今日一词、事件卡里的术语）。"""
    global _parser, _jieba
    if _parser is None:
        try:
            import budoux
            import jieba
        except ImportError:
            raise SystemExit("缺少断行工具：请运行 uv pip install --python ~/.venvs/frontier-daily/bin/python budoux jieba")
        _parser = budoux.load_default_simplified_chinese_parser()
        jieba.setLogLevel(logging.WARNING)
        cache = os.path.expanduser("~/.cache/frontier-daily/jieba")   # jieba 的词典缓存放在 iCloud 之外
        os.makedirs(cache, exist_ok=True)
        jieba.dt.tmp_dir = cache
        _jieba = jieba
    for w in extra_words:
        w = (w or "").strip()
        if len(w) >= 2 and CJK.search(w) and not re.search(r"\s", w):
            _jieba.add_word(w, freq=200000)


def _cuts(chunks):
    out, pos = set(), 0
    for c in chunks[:-1]:
        pos += len(c)
        out.add(pos)
    return out


def _protected(seg):
    """不许切的位置：书名号里、短引号里。"""
    no = set()
    for m in re.finditer(r"《[^《》]*》", seg):
        no.update(range(m.start() + 1, m.end()))
    for m in re.finditer(r"[“「‘]([^“”「」‘’]{1,10})[”」’]", seg):
        no.update(range(m.start() + 1, m.end()))
    for m in re.finditer(r"第[〇一二三四五六七八九十百千0-9]+[大小多高低]?", seg):   # 第二大、第三
        no.update(range(m.start() + 1, m.end()))
    # v3.2：名字中间不切——表里的名字（IT之家、36氪、SK 海力士……），以及西文紧贴中文、中间没空格的短名（IT之家这一类）
    for n in _load_names():
        k = n.replace(" ", NBSP)
        for m in re.finditer(re.escape(k), seg):
            no.update(range(m.start() + 1, m.end()))
    for m in re.finditer(r"(?<![A-Za-z0-9])[A-Za-z0-9]{1,4}[\u4e00-\u9fff]{1,2}(?=[^\u4e00-\u9fff]|$)", seg):
        no.update(range(m.start() + 1, m.end()))
    return no


def _alnum(c):
    return c.isascii() and c.isalnum()


def _digit(c):
    return c.isascii() and c.isdigit()


def _keep_token():
    """D:5 这类整体不拆（2026-11-21 加）：环境变量 FD_KEEP_TOKEN 写 off／0／关 就关，没设按开。"""
    return str(os.environ.get("FD_KEEP_TOKEN") or "").strip().lower() not in ("off", "0", "false", "no", "关")


def _ok(seg, i, no):
    a, b = seg[i - 1], seg[i]
    if i in no or a.isspace() or b.isspace() or a in OPEN or b in CLOSE:
        return False
    if LATIN.match(a) and LATIN.match(b):   # 英文单词、数字内部（Tom's、GLM-5.3、1.25）不切
        return False
    if a == WJ or b == WJ:   # 连接符两边都不切
        return False
    if a == "," and b.isdigit() and i >= 2 and seg[i - 2].isdigit():   # v3.2：千分位 1,000 不在逗号后折行
        return False
    # 2026-11-21：字母数字中间的半角冒号（D:5 国家组、10:30、1:1 复刻）、数字中间的全角冒号（3：2）是一个整体，不在冒号后折行
    # （11-17 网页、视频都切成"D:｜5"）。全角冒号接英文的（"千问 4：Max"、"MIT：GPT-6"）是在列举、引出处，照旧可以折。
    # 环境变量 FD_KEEP_TOKEN 写 off 关掉，和以前逐字相同；字幕不切成两条那一半在 video_align.py，同一个开关
    if i >= 2 and ((a == ":" and _alnum(seg[i - 2]) and _alnum(b)) or (a == "：" and _digit(seg[i - 2]) and _digit(b))) and _keep_token():
        return False
    if b in "后前时" and CJK.match(a):   # v3.2：“上市后”“发布前”这类不把“后/前/时”单独甩到下一行
        return False
    if a in "万亿千百" and MONEY_UNIT.match(seg, i):
        return False
    return True


LONG = 7   # 一个词组超过 7 个字宽时，组内的词边界也可以换行（窄的小卡片、手机上放得下；词本身仍不拆）


def _width(t):
    return sum(1 if CJK.match(c) or "\u3000" <= c <= "\u303f" or "\uff00" <= c <= "\uffef" or c in "“”‘’" else 0.5
               for c in t)


def _segment(seg):
    if not CJK.search(seg):
        return seg
    bud = _cuts(_parser.parse(seg))
    words = _cuts(list(_jieba.cut(seg, HMM=True)))
    no = _protected(seg)
    keep = sorted(i for i in bud & words if _ok(seg, i, no))
    kept0 = len(keep)
    # 太长的词组（如“（对比数据中心全天候运行）”）里再按词边界补换行点
    edges, extra = [0] + keep + [len(seg)], []
    for a, b in zip(edges, edges[1:]):
        if _width(seg[a:b]) > LONG:
            extra += [i for i in words if a < i < b and _ok(seg, i, no)]
    keep = sorted(set(keep) | set(extra))
    STATS["budoux"] += len(bud)
    STATS["kept"] += kept0
    STATS["extra"] += len(keep) - kept0
    if glue_on():   # 2026-11-21：两个工具同错时的补漏（文件头第 5 条）。算完以后才拿掉，所以结果只比原来少换行点、不会多
        g = _glue_positions(seg)
        n0 = len(keep)
        keep = [i for i in keep if i not in g]
        STATS["glued"] += n0 - len(keep)
    if glue2_on():  # 2026-12-08：第二批补漏（文件头第 6 条），也是算完以后才拿掉
        g = _glue2_positions(seg)
        n0 = len(keep)
        keep = [i for i in keep if i not in g]
        STATS["glued"] += n0 - len(keep)
    if glue3_on():  # 2027-01-02：正反问（文件头第 7 条），也是算完以后才拿掉
        g = {m.start() + k for m in A_NOT_A.finditer(seg) for k in (1, 2)}
        n0 = len(keep)
        keep = [i for i in keep if i not in g]
        STATS["glued"] += n0 - len(keep)
    out, last = [], 0
    for i in keep:
        out.append(seg[last:i])
        last = i
    out.append(seg[last:])
    return ZW.join(out)


def glue(s):
    """数字和单位、日期之间的空格换成不换行空格：200 亿、11 小时、10 月 31 日、iOS 27.3 不会被拆到两行。"""
    s = re.sub(r"(?<![A-Za-z0-9.,])([0-9][0-9.,]*%?)[ ](?=[\u4e00-\u9fff])", lambda m: m.group(1) + NBSP, s)   # 200 亿美元、5% 的（Kimi K3 这类型号不算）
    s = re.sub(r"(?<=[第年月])[ ](?=[0-9])", NBSP, s)                    # 第 3、10 月 31 日
    s = re.sub(r"(?<=[A-Za-z])[ ](?=[0-9][0-9.]*(?![0-9.]*\s*[年月日号]))", NBSP, s)   # iOS 27.3、Large 4（日期不算）
    # 两个词的英文名（Claude Code、Sam Altman、The Verge）不拆到两行；三个词以上的长名照常在空格处换行，免得一整串放不下
    s = re.sub(r"(?<![A-Za-z0-9] )(?<![A-Za-z0-9])([A-Z][A-Za-z0-9'’.\-]*) ([A-Z][A-Za-z0-9'’.\-]*)(?![A-Za-z0-9'’.\-])(?![ \u00a0][A-Z])",
               lambda m: m.group(1) + NBSP + m.group(2), s)
    for n in _load_names():   # 表里带空格的名字（SK 海力士、广东 7-ELEVEN）整体不拆
        if " " in n and n in s:
            s = s.replace(n, n.replace(" ", NBSP))
    s = re.sub(r"(?<=[A-Za-z0-9])-(?=[A-Za-z0-9])", "-" + WJ, s)
    s = re.sub(r"(?<![A-Za-z0-9])([A-Z]{1,3}) (?=[类级型档轮])", lambda m: m.group(1) + NBSP, s)   # v3.2：F 类、BB 级不拆开
    s = re.sub(r"(?<=[\u4e00-\u9fff])(?=“[^“”]{1,8}”)", WJ, s)   # v3.2：短引号前不折行，免得一行以“开头、引号悬在行首   # GLM-5.3、Qwen4-27B：连字符后不折行（WJ 看不见，只表示“这里不许断”）
    return s


def phrase_breaks(s):
    """给一段中文加上词组换行点。没有中文的字符串原样返回。"""
    if not isinstance(s, str) or not CJK.search(s):
        return s
    if _parser is None:
        load()
    STATS["strings"] += 1
    parts = TOKEN.split(s.replace(ZW, ""))
    out = "".join(p if (TOKEN.fullmatch(p) or not p) else _segment(glue(p)) for p in parts)
    if glue2_on():
        out = _one_number(out)
    return re.sub(ZW + r"(?=\[\^s\d+\])", "", out)   # 上标前面不留换行点（上标要和前一个字粘在一起）
