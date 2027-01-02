#!/usr/bin/env python3
"""导演写的视频旁白再过一遍事实关（2027-01-02 加，经验库 8.16、第 131 件；开关 fd_开关.json"导演旁白查事实"、环境变量 FD_NARR_FACTS）。

为什么有它：独立审读在第 8 步，导演在第 14 步重写旁白，他写的不再审读。12 月至少错了七次：多出原文摘录里没有的地点和机构（12-04、12-10），
开场把本期日期接到前一天的事上（12-08、12-09、12-17），丢了限定词（12-11），审读补进稿子的关键判断又丢了（12-24）。

这里只有纯函数（给文字、给卡，返回要说的话），不读写文件、不联网；video3_director.py 读好材料再调（facts_report 是总入口）。四项检查：
  places_orgs    地名、机构名：只认卡里的原文摘录（quote）。中文概括里有、摘录里没有的，就是要说的那一种
  opening_date   开场"M 月 D 日，"后面直接连着一件事，而那件事的摘录里写的是别的日子
  lost_qualifier 旁白照搬了卡里的一句，紧挨着这一句的"可能"没了
  lost_judgement 审读"必须改"里补的判断，旁白讲了那件事、却没有这层意思
另有给导演看的两样：unsupported（能画出来的事实.md 里哪些地名、机构名摘录里没有）、judgements（审读补的判断.md）。

分两档。"请改"：交回导演改一次，改坏了、没时间就用改之前那一版，**从不让旁白退回第 6 步的旧稿**（误报的代价比漏报大得多）；"提醒"：只写进报告，给审片看。
2027-01-02 拿 11-10 到 01-01 有导演旁白的 43 期真实旁白回放：
  请改：opening_date 响 4 处（12-01、12-08、12-09、12-17），都对；places_orgs 里"名字核实.md 也写明摘录里没有"的那一种响 1 处（12-10），对
  提醒：places_orgs 其余的响 4 处，1 处对（12-04），3 处事实没错、只是摘录没收（例：12-20"斯坦福"）；
        lost_qualifier 响 1 处，对（12-11）；拿同期播客稿再试响 3 处、2 处不对，所以不升；
        lost_judgement 响 2 处，1 处对（12-24 METR），1 处审读本来只要播客和网页补
判不准的一律不说（表里没有的地名、没有通行英文名的机构都跳过），所以没响不等于没错。
"""
import re
from datetime import timedelta
from difflib import SequenceMatcher

# ---------------------------------------------------------------- 地名、机构名的中英对照（只收认得准的；没收的不查，不猜）
# 一行：中文（| 分开几种写法）= 英文（正则，按整词找）< 上级（摘录里写了伦敦，就算写了英国；写了泰国，就算写了东南亚）
_PLACES = r"""
美国 = US|U\.S\.?|USA|United States|America|American|Americans|Washington|White House|Congress|Senate|Senator|federal|Pentagon|Capitol|Trump|FTC|SEC|FBI|NSA|CISA
中国 = China|Chinese|Beijing|PRC
英国 = UK|U\.K\.?|Britain|British|United Kingdom|England|English court < 欧洲
法国 = France|French < 欧洲
德国 = Germany|German < 欧洲
日本 = Japan|Japanese
韩国|南韩 = Korea|Korean|South Korean
朝鲜 = North Korea|North Korean|DPRK
印度 = India|Indian
俄罗斯 = Russia|Russian|Moscow|Kremlin
乌克兰 = Ukraine|Ukrainian < 欧洲
巴西 = Brazil|Brazilian < 拉丁美洲
加拿大 = Canada|Canadian
墨西哥 = Mexico|Mexican < 拉丁美洲
澳大利亚|澳洲 = Australia|Australian
新西兰 = New Zealand
荷兰 = Netherlands|Dutch|Holland < 欧洲
比利时 = Belgium|Belgian < 欧洲
瑞士 = Switzerland|Swiss < 欧洲
瑞典 = Sweden|Swedish < 欧洲
挪威 = Norway|Norwegian < 欧洲
丹麦 = Denmark|Danish < 欧洲
芬兰 = Finland|Finnish < 欧洲
冰岛 = Iceland|Icelandic < 欧洲
爱尔兰 = Ireland|Irish < 欧洲
意大利 = Italy|Italian < 欧洲
西班牙 = Spain|Spanish < 欧洲
葡萄牙 = Portugal|Portuguese < 欧洲
希腊 = Greece|Greek < 欧洲
波兰 = Poland|Polish < 欧洲
捷克 = Czech|Czechia < 欧洲
奥地利 = Austria|Austrian < 欧洲
匈牙利 = Hungary|Hungarian < 欧洲
罗马尼亚 = Romania|Romanian < 欧洲
土耳其 = Turkey|Turkish|Türkiye
以色列 = Israel|Israeli < 中东
伊朗 = Iran|Iranian < 中东
伊拉克 = Iraq|Iraqi < 中东
沙特阿拉伯|沙特 = Saudi < 中东
阿联酋 = UAE|U\.A\.E\.?|Emirates|Emirati|Abu Dhabi|Dubai < 中东
卡塔尔 = Qatar|Qatari < 中东
科威特 = Kuwait|Kuwaiti < 中东
埃及 = Egypt|Egyptian < 中东
南非 = South Africa|South African < 非洲
肯尼亚 = Kenya|Kenyan < 非洲
尼日利亚 = Nigeria|Nigerian < 非洲
摩洛哥 = Morocco|Moroccan < 非洲
新加坡 = Singapore|Singaporean < 东南亚
马来西亚 = Malaysia|Malaysian < 东南亚
泰国 = Thailand|Thai < 东南亚
越南 = Vietnam|Vietnamese < 东南亚
印度尼西亚|印尼 = Indonesia|Indonesian < 东南亚
菲律宾 = Philippines|Philippine|Filipino < 东南亚
巴基斯坦 = Pakistan|Pakistani
孟加拉国 = Bangladesh|Bangladeshi
哈萨克斯坦 = Kazakhstan|Kazakh
智利 = Chile|Chilean < 拉丁美洲
阿根廷 = Argentina|Argentine|Argentinian < 拉丁美洲
哥伦比亚 = Colombia|Colombian < 拉丁美洲
秘鲁 = Peru|Peruvian < 拉丁美洲
东南亚 = Southeast Asia|Southeast Asian|South-East Asia
中东 = Middle East|Middle Eastern|Gulf
欧洲 = Europe|European|EU|E\.U\.?
欧盟 = EU|E\.U\.?|European Union|European Commission|Brussels|bloc < 欧洲
非洲 = Africa|African
拉丁美洲|拉美 = Latin America|Latin American
台湾|中国台湾 = Taiwan|Taiwanese
香港|中国香港 = Hong Kong
澳门|中国澳门 = Macau|Macao
华盛顿 = Washington|D\.C\.?
纽约 = New York|NYC|Manhattan|Brooklyn
洛杉矶 = Los Angeles
旧金山 = San Francisco
硅谷 = Silicon Valley|Bay Area
西雅图 = Seattle
波士顿 = Boston
芝加哥 = Chicago
休斯敦|休斯顿 = Houston
达拉斯 = Dallas
奥斯汀 = Austin
亚特兰大 = Atlanta
加利福尼亚州|加利福尼亚|加州 = California|Californian|Calif\.?
得克萨斯州|德克萨斯州|得州|德州 = Texas|Texan
佛罗里达州|佛州 = Florida|Fla\.?
弗吉尼亚州 = Virginia|Va\.?
西弗吉尼亚州 = West Virginia|W\. ?Va\.?
俄亥俄州 = Ohio
密歇根州 = Michigan|Mich\.?
明尼苏达州 = Minnesota|Minn\.?
威斯康星州 = Wisconsin|Wis\.?
印第安纳州 = Indiana|Ind\.?
伊利诺伊州 = Illinois|Ill\.?
宾夕法尼亚州|宾州 = Pennsylvania|Pa\.?
佐治亚州 = Georgia|Ga\.?
北卡罗来纳州 = North Carolina|N\.C\.?
南卡罗来纳州 = South Carolina|S\.C\.?
田纳西州 = Tennessee|Tenn\.?|Memphis
密西西比州 = Mississippi|Miss\.
路易斯安那州 = Louisiana|La\.
亚利桑那州 = Arizona|Ariz\.?
内华达州 = Nevada|Nev\.?
犹他州 = Utah
科罗拉多州 = Colorado|Colo\.?
新墨西哥州|新墨西哥 = New Mexico|N\.M\.?
怀俄明州 = Wyoming|Wyo\.?
蒙大拿州 = Montana|Mont\.
北达科他州 = North Dakota|N\.D\.?
南达科他州 = South Dakota|S\.D\.?
内布拉斯加州 = Nebraska|Neb\.?
堪萨斯州 = Kansas|Kan\.
密苏里州 = Missouri|Mo\.
俄克拉何马州|俄克拉荷马州 = Oklahoma|Okla\.?
阿肯色州 = Arkansas|Ark\.
艾奥瓦州|爱荷华州 = Iowa
肯塔基州 = Kentucky|Ky\.?
亚拉巴马州|阿拉巴马州 = Alabama|Ala\.
俄勒冈州 = Oregon|Ore\.
华盛顿州 = Washington state|Washington State|Wash\.
爱达荷州 = Idaho
阿拉斯加州|阿拉斯加 = Alaska
夏威夷州|夏威夷 = Hawaii
新泽西州 = New Jersey|N\.J\.?
康涅狄格州 = Connecticut|Conn\.
马萨诸塞州|麻省 = Massachusetts|Mass\.
马里兰州 = Maryland|Md\.?
特拉华州 = Delaware|Del\.
缅因州 = Maine
佛蒙特州 = Vermont|Vt\.?
新罕布什尔州 = New Hampshire|N\.H\.?
罗得岛州 = Rhode Island|R\.I\.?
纽约州 = New York|N\.Y\.?
英格兰 = England < 英国
威尔士 = Wales|Welsh < 英国
苏格兰 = Scotland|Scottish < 英国
北爱尔兰 = Northern Ireland < 英国
伦敦 = London < 英国
剑桥 = Cambridge
牛津 = Oxford < 英国
曼彻斯特 = Manchester < 英国
巴黎 = Paris|Parisian < 法国
柏林 = Berlin < 德国
慕尼黑 = Munich < 德国
法兰克福 = Frankfurt < 德国
布鲁塞尔 = Brussels < 比利时
阿姆斯特丹 = Amsterdam < 荷兰
海牙 = The Hague < 荷兰
日内瓦 = Geneva < 瑞士
苏黎世 = Zurich|Zürich < 瑞士
达沃斯 = Davos < 瑞士
东京 = Tokyo < 日本
大阪 = Osaka < 日本
首尔 = Seoul < 韩国
釜山 = Busan < 韩国
新德里 = New Delhi|Delhi < 印度
孟买 = Mumbai < 印度
班加罗尔 = Bangalore|Bengaluru < 印度
多伦多 = Toronto < 加拿大
温哥华 = Vancouver < 加拿大
渥太华 = Ottawa < 加拿大
悉尼 = Sydney < 澳大利亚
特拉维夫 = Tel Aviv < 以色列
利雅得 = Riyadh < 沙特阿拉伯
迪拜 = Dubai < 阿联酋
阿布扎比 = Abu Dhabi < 阿联酋
吉隆坡 = Kuala Lumpur < 马来西亚
柔佛 = Johor < 马来西亚
曼谷 = Bangkok < 泰国
雅加达 = Jakarta < 印度尼西亚
巴淡岛 = Batam < 印度尼西亚
圣保罗 = S[aã]o Paulo < 巴西
北京 = Beijing
上海 = Shanghai
深圳 = Shenzhen
广州 = Guangzhou
杭州 = Hangzhou
南京 = Nanjing
苏州 = Suzhou
合肥 = Hefei
武汉 = Wuhan
成都 = Chengdu
重庆 = Chongqing
西安 = Xi['’]?an
天津 = Tianjin
青岛 = Qingdao
厦门 = Xiamen
贵阳 = Guiyang
广东 = Guangdong
浙江 = Zhejiang
江苏 = Jiangsu
四川 = Sichuan
贵州 = Guizhou
内蒙古 = Inner Mongolia
新疆 = Xinjiang
"""
# 机构：只收有通行中文名、英文也认得准的。机构名先认、先抠掉，里面的地名（"美国能源部"的"美国"）不再单独查
_ORGS = r"""
白宫 = White House
美国国会|国会 = Congress|Congressional|Capitol|lawmakers?|House|Senate|Senator|Rep\.
参议院|美国参议院 = Senate|Senators?|Sen\.
众议院|美国众议院 = House|Representatives?|Rep\.
美国司法部|司法部 = Justice Department|Department of Justice|DOJ|prosecutors?
美国商务部|商务部 = Commerce|MOFCOM
美国财政部|财政部 = Treasury
美国国防部|国防部 = Defense Department|Department of Defense|DoD|Pentagon|War Department|Department of War
美国国务院 = State Department|Department of State
美国能源部|能源部 = Energy Department|Department of Energy|DOE
美国国土安全部|国土安全部 = Homeland Security|DHS
美国教育部 = Education Department|Department of Education
美国劳工部 = Labor Department|Department of Labor
美国工业与安全局|工业与安全局 = Industry and Security|BIS
美国联邦贸易委员会|联邦贸易委员会 = FTC|Federal Trade Commission
美国证券交易委员会|美国证监会|美国证交会|证交会 = SEC|Securities and Exchange Commission|securities regulators?
美国联邦通信委员会|联邦通信委员会 = FCC|Federal Communications Commission
美国食品药品监督管理局|美国食药监局 = FDA|Food and Drug Administration
美国联邦航空管理局|联邦航空管理局 = FAA|Federal Aviation Administration
美国联邦调查局|联邦调查局 = FBI|Federal Bureau of Investigation
美国中央情报局|中央情报局 = CIA|Central Intelligence Agency
美国国家安全局|美国国安局|国家安全局 = NSA|National Security Agency
美国网络安全和基础设施安全局|美国网络安全与基础设施安全局 = CISA|Cybersecurity and Infrastructure Security Agency
美国国家标准与技术研究院 = NIST|National Institute of Standards and Technology
美国国家航空航天局|美国宇航局 = NASA
美联储 = Federal Reserve|Fed
美国最高法院|最高法院 = Supreme Court
欧盟委员会 = European Commission|Commission
欧洲议会 = European Parliament
欧洲央行 = ECB|European Central Bank
联合国 = UN|U\.N\.?|United Nations
世界卫生组织 = WHO|World Health Organization
国际货币基金组织 = IMF|International Monetary Fund
世界贸易组织 = WTO|World Trade Organization
英国 AI 安全研究所|英国人工智能安全研究所|AI 安全研究所 = AI Security Institute|AI Safety Institute
英国金融行为监管局 = FCA|Financial Conduct Authority
英国央行 = Bank of England
香港金管局|金管局|香港金融管理局 = HKMA|Hong Kong Monetary Authority
中国外交部|外交部 = Foreign Ministry|Ministry of Foreign Affairs|foreign ministry
中国海关总署|海关总署 = Customs
工信部|工业和信息化部 = MIIT|Ministry of Industry and Information Technology
国家网信办|网信办 = CAC|Cyberspace Administration
中国证监会 = CSRC|China Securities Regulatory Commission
国家发改委|发改委 = NDRC|National Development and Reform Commission
纳斯达克 = Nasdaq
纽约证券交易所|纽交所 = NYSE|New York Stock Exchange
港交所|香港交易所 = HKEX|Hong Kong Exchanges?|Hong Kong Stock Exchange
标普 = S&P|Standard (?:&|and) Poor['’]?s
穆迪 = Moody['’]?s
惠誉 = Fitch
兰德公司 = RAND
哈佛大学|哈佛 = Harvard
斯坦福大学|斯坦福 = Stanford
麻省理工学院 = MIT|Massachusetts Institute of Technology
普林斯顿大学 = Princeton
耶鲁大学 = Yale
哥伦比亚大学 = Columbia University|Columbia
加州大学伯克利分校|伯克利 = Berkeley
卡内基梅隆大学 = Carnegie Mellon|CMU
康奈尔大学 = Cornell
剑桥大学 = University of Cambridge|Cambridge University|Cambridge
牛津大学 = Oxford
帝国理工学院 = Imperial College
伦敦大学学院 = UCL|University College London
洛桑联邦理工学院 = EPFL
苏黎世联邦理工学院 = ETH
多伦多大学 = University of Toronto
清华大学|清华 = Tsinghua
北京大学|北大 = Peking University|PKU
复旦大学 = Fudan
浙江大学 = Zhejiang University
上海交通大学|上海交大 = Shanghai Jiao ?Tong|SJTU
西湖大学 = Westlake University
香港大学 = University of Hong Kong|HKU
香港中文大学 = Chinese University of Hong Kong|CUHK
香港科技大学 = HKUST|Hong Kong University of Science and Technology
"""
# 名字里带地名、机构名，但说的是媒体、公司、指数的：先抠掉，不当地名机构查
_MASK = ("哥伦比亚特区", "不列颠哥伦比亚", "北京时间", "纽约州立大学", "巴黎综合理工学院", "华盛顿邮报", "纽约时报", "纽约客", "纽约杂志", "华尔街日报", "华尔街见闻", "南华早报", "日经亚洲", "金融时报", "洛杉矶时报", "波士顿环球报",
         "今日美国", "美国银行", "美国在线", "德州仪器", "德意志银行", "中国移动", "中国电信", "中国联通", "中国银行", "中国日报", "环球时报", "北京商报",
         "上海证券报", "新京报", "法国巴黎银行", "英国广播公司", "美国广播公司", "美联社", "法新社", "剑桥分析", "西班牙语", "葡萄牙语", "中国电子", "中国商飞")
# 这两个地名原文常省（新华社、IT之家写国内公司不说"中国"，英文写 Congress、the Fed 不说 US），摘录里没有也说明不了问题：只当别的地名的上级用，不查
SKIP = ("美国", "中国", "剑桥", "华盛顿", "纽约")


def _rows(txt):
    out = []
    for ln in txt.strip().splitlines():
        zh, en = ln.split(" = ", 1)
        en, _, parent = en.partition(" < ")
        out.append((zh.split("|"), re.compile(r"(?<![A-Za-z])(?:%s)(?![A-Za-z])" % en), parent.strip()))
    return out


def _sq(s):
    """去掉空白和常见标点，英文小写；两边都这样处理再比。"""
    return re.sub(r"[\s“”\"'‘’《》〈〉「」·・,，。、；;：:！!？?（）()\[\]【】…—–-]+", "", str(s or "")).lower()


PLACES, ORGS = _rows(_PLACES), _rows(_ORGS)
_FORMS = sorted([(z, "机构", r) for r in ORGS for z in r[0]] + [(z, "地名", r) for r in PLACES for z in r[0]] + [(z, "", None) for z in _MASK],
                key=lambda x: -len(x[0]))


def card_quotes(cards):
    """卡里的原文摘录（facts、numbers、who_said 里的 quote）→ 一整串。来源名、网址、标题、中文概括都不算原文。"""
    out = []
    for c in cards or []:
        for k in ("facts", "numbers", "who_said"):
            out += [str(x.get("quote") or "") for x in c.get(k) or [] if isinstance(x, dict)]
    return "\n".join(x for x in out if x)


def card_text(c):
    """一张卡里除了原文摘录、网址以外的字（中文概括、英文概括、来源名……）。"""
    out = []

    def walk(o, key=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, str) and key not in ("quote", "url"):
            out.append(o)
    walk(c)
    return "\n".join(out)


def _cuts(text, cut):
    """词的边界（字的位置）。没有分词器就返回 None。"""
    if cut is None:
        return None
    pos, out = 0, {0}
    for w in cut(text):
        pos += len(w)
        out.add(pos)
    return out


def find_names(text, cut=None):
    """一段中文里认得出的地名、机构名 → [(名字, "地名"/"机构", 表里那一行, 起, 止)]，长的先认，认过的字不再认第二遍。
    cut：分词函数（jieba.lcut）。给了就要求名字从一个词的开头开始，"今日本期"里的"日本"、"参加州里"里的"加州"不算。"""
    used, out, cuts = [False] * len(text), [], _cuts(text, cut)
    for z, kind, row in _FORMS:
        i = text.find(z)
        while i != -1:
            j = i + len(z)
            if not any(used[i:j]) and (cuts is None or i in cuts or not kind):
                used[i:j] = [True] * len(z)
                if kind:
                    out.append((z, kind, row, i, j))
            i = text.find(z, i + 1)
    return sorted(out, key=lambda x: x[3])


def in_quotes(row, quotes):
    """这个名字在原文摘录里有没有：中文任一写法、英文任一写法、或它下面的地方（写了 London 就算写了英国）。"""
    if any(z in quotes for z in row[0]) or row[1].search(quotes):
        return True
    return any(p[2] and p[2] in row[0] and in_quotes(p, quotes) for p in PLACES)


def unsupported(text, cards, notes="", cut=None):
    """一段中文里，原文摘录找不到的地名、机构名 → [(名字, 类, 哪些卡的中文概括里有)]。
    notes：03_事件卡/名字核实.md，里面查实过的（写着核过、对得上，或没有"没查到""不写"这类字）算找得到。"""
    quotes, out, seen = card_quotes(cards), [], set()
    ok_notes = "\n".join(x for x in str(notes or "").splitlines() if re.search(r"核过|对得上|不再待核", x) or not re.search(
        r"没查|没有查到|没找到|不写|不用|只写|只说|待核|(?:原文|摘录)[^。；]{0,8}没有", x))
    for z, kind, row, _i, _j in find_names(text, cut):
        if (kind, row[0][0]) in seen or row[0][0] in SKIP or in_quotes(row, quotes) or any(x in ok_notes for x in row[0]):
            continue
        seen.add((kind, row[0][0]))                  # 一个地方的几种写法只说一次
        out.append((z, kind, [c.get("event_id") for c in cards or [] if any(x in card_text(c) for x in row[0])]))
    return out


def banned(z, kind, events, notes):
    """名字核实.md 里有没有一行写明：这张卡的原文摘录里没有这个名字。只认两种写法，别的一律不算（那份文件是人话，猜宽了会冤枉核实过的名字）：
      "E175：原文摘录里没有巴西，稿子不写地点"；
      "E024：事件卡写“英国 AI 安全研究所（AISI）”，原文摘录里只有缩写 AISI……稿子只写 AISI"。"""
    row = next(r for a, k, r in _FORMS if a == z and k == kind)
    for ln in str(notes or "").splitlines():
        if events and not set(_REF.findall(ln)) & set(events):
            continue
        short = re.search(r"(?:原文|摘录)(?:里|中)?(?:只有|只写|没有)", ln) and re.search(r"稿子里?(?:只写|不写|不点|不用|不加)", ln)
        for x in map(re.escape, row[0]):
            if re.search(r"(?:原文|摘录)(?:里|中)?也?没有[“\"「]?" + x, ln) or (short and re.search(r"卡里?写[“\"「][^”\"」]*" + x, ln)):
                return ln.strip().lstrip("-| ")
    return ""


def places_orgs(text, cards, notes="", cut=None):
    """旁白里原文摘录找不到的地名、机构名 → (请改, 提醒)。名字核实.md 也写明摘录里没有的才算"请改"。"""
    ask, warn = [], []
    for z, kind, evs in unsupported(text, cards, notes, cut):
        where = "只在 %s 的中文概括、来源名里有" % "、".join(evs[:3]) if evs else "卡里别处也没有"
        ln = banned(z, kind, evs, notes)
        if ln:
            ask.append("%s“%s”：事件卡的原文摘录里没有（%s），名字核实.md 写明了：%s" % (kind, z, where, ln[:90]))
        else:
            warn.append("%s“%s”：事件卡的原文摘录里找不到（%s）" % (kind, z, where))
    return ask, warn


_REF = re.compile(r"(?<![A-Za-z0-9])([ED]\d{1,3}[A-Z]?)(?![A-Za-z0-9])")        # 事件号：E024、E008B、D1


# ---------------------------------------------------------------- 找一句旁白说的是哪张卡、哪一条
_STOP = set("一个 一家 一种 一次 两个 两家 我们 他们 它们 自己 这个 那个 这些 那些 这家 这样 已经 现在 今天 昨天 公司 表示 报道 据报 可以 能够 没有 不是 但是 "
            "不过 因为 所以 如果 以及 其中 之后 之前 以来 开始 进行 成为 认为 包括 通过 目前 同时 还有 就是 只有 更多 第一 可能 预计 计划 将会".split())


def words(s, cut=None):
    """一句话里有分量的词：两个字以上的中文词、英文词、数字。没有分词器就用两字一组凑。"""
    s = re.sub(r"(?<=\d)[,，](?=\d)", "", str(s or ""))
    out = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9.+-]*[A-Za-z0-9]|\d+(?:\.\d+)?", s)}
    for run in re.findall(r"[\u4e00-\u9fff]+", s):
        out |= {w for w in (cut(run) if cut else [run[i:i + 2] for i in range(len(run) - 1)]) if len(w) >= 2 and w not in _STOP}
    return out


def card_rows(cards):
    """卡里的每一条 → [{event, field, index, zh, quote}]。"""
    out = []
    for c in cards or []:
        for k, zh in (("facts", "text_zh"), ("who_said", "said_zh"), ("numbers", "meaning_zh")):
            out += [{"event": c.get("event_id"), "field": k, "index": i, "zh": str(x.get(zh) or ""), "quote": str(x.get("quote") or "")}
                    for i, x in enumerate(c.get(k) or []) if isinstance(x, dict)]
    return out


def event_of(sentence, cards, cut=None):
    """这句话说的是哪张卡：和每张卡（标题＋各条中文）共有的词，越少见的词越算数。返回 (卡号, 分, 第二名的分)；一个词都对不上返回 (None, 0, 0)。"""
    ws = words(sentence, cut)
    bags = {c.get("event_id"): words("%s\n%s" % (c.get("title_zh") or "", "\n".join(r["zh"] for r in card_rows([c]))), cut) for c in cards or []}
    score = {e: sum(1.0 / sum(w in x for x in bags.values()) for w in ws if w in b) for e, b in bags.items()}
    top = sorted(score.items(), key=lambda x: -x[1]) + [(None, 0), (None, 0)]
    return (top[0][0], top[0][1], top[1][1]) if top[0][1] else (None, 0, 0)


# ---------------------------------------------------------------- 开场日期
_EN_DAY = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_EN_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# 日期只当报头用的几种说法（"今天先讲""回看这一周""最受关注的是""有两条消息"）：不是说那天发生了什么
OPEN_META = re.compile(r"(?:今天|先|回看|原本|最受关注|这一?周|[^，。]{0,20}(?:条消息|个交易日))")
OPEN_RE = re.compile(r"^\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*[，,]\s*(.+?)(?:[。！？!?]|$)", re.S)


def days_in(text):
    """一段中文或英文里写到的日子 → (星期几的集合 0–6, (月, 日) 的集合)。"""
    wd = {i for i, w in enumerate(_EN_DAY) if re.search(r"\b%s\b" % w, text)}
    wd |= {"一二三四五六日".index(x.replace("天", "日")) for x in re.findall(r"(?:周|星期)([一二三四五六日天])", text)}
    md = {(int(a), int(b)) for a, b in re.findall(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)}
    md |= {(_EN_MON.index(a[:3]) + 1, int(b)) for a, b in re.findall(r"\b((?:%s)[a-z]*)\.? (\d{1,2})\b(?!,? ?\d{1,2}:)" % "|".join(_EN_MON), text)}
    return wd, md


def opening_date(opening, day, cards, cut=None):
    """开场第一句是"本期日期，＋一件事"，而这件事的卡里写的是前一两天、没写本期这一天 → 一句话；别的情况返回空字符串。
    day：本期日期（datetime.date）。列几件事的开场（各句分属几张卡）不算：那里的日期是报头。日期后面是句号的也不算。"""
    m = OPEN_RE.match(opening or "")
    if not m or day is None or (int(m.group(1)), int(m.group(2))) != (day.month, day.day):
        return ""
    first = m.group(3).strip()
    if "；" in first or OPEN_META.match(first):
        return ""
    eid, got, second = event_of(first, cards, cut)
    c = next((x for x in cards or [] if eid and x.get("event_id") == eid), None)
    if c is None or (len(re.split(r"[，,、]", first)) > 1 and got < 2.2 * second):
        return ""
    src = {str(s.get("date") or "")[:10] for s in c.get("sources") or [] if isinstance(s, dict)} - {""}
    if not src or max(src) >= day.isoformat():             # 来源里有本期当天的：说不准，不说
        return ""
    wd, md = days_in(card_quotes([c]))
    near = {(day - timedelta(days=i)).weekday() for i in range(1, 4)}
    if (day.month, day.day) in md or day.weekday() in wd or not (wd & near):
        return ""
    return ("开场“%d 月 %d 日，%s……”：这是本期日期，可这件事（%s）的来源最晚是 %s，原文写的是周%s，逗号连着念会听成当天发生。"
            "日期后面改成句号，或者照原文写这件事自己的日子" % (
                day.month, day.day, first[:24], eid, max(src), "、周".join("一二三四五六日"[i] for i in sorted(wd & near))))


# ---------------------------------------------------------------- 限定词
# 只管紧挨着被照搬的那一段的限定词：卡里"限制芯片被走私到中国的可能"，旁白"限制芯片被走私到中国"。离得远的、换了说法的判不准，不说
_MAY = "可能 或许 也许 潜在 有望 未必 恐怕 恐将 或将 或会 预计 预期 预测 料将 疑似 似乎 看起来 看来 好像 风险 嫌疑 大概".split()
_PLAN = "计划 打算 拟 准备 考虑 将 会 即将 正在谈 洽谈 寻求 目标 希望 提议 提案 法案 呼吁 建议 想 要 争取 商讨".split() + _MAY
_SAID = "被指 涉嫌 疑似 据称 声称 指控 据报 据 称 说 指 怀疑 认为 否认 被控".split()
_BEFORE = (("可能", re.compile(r"(?:可能会?|或许|也许|有望|恐将|或将|或会|预计将?|预期将?|疑似|似乎|看起来|好像)$"), _MAY),
           ("计划", re.compile(r"(?:计划|打算|拟|准备|正?考虑|寻求|提议)$"), _PLAN),
           ("被指", re.compile(r"(?:被指|涉嫌|据称|声称|被控)$"), _SAID))
_AFTER = (("可能", re.compile(r"^的?(?:可能|风险|嫌疑)"), _MAY), ("计划", re.compile(r"^的(?:计划|打算|提议|提案|设想)"), _PLAN))
_EN_MAY = re.compile(r"\b(?:potential|possible(?! to\b| for\b)|suspected|alleged|apparent)(?= [a-z])")      # 只认贴着名词的（potential smuggling）
QUAL_MIN = 8                  # 照搬的那一段至少几个汉字
QUAL_MIN_EN, QUAL_SHARE = 12, 0.7     # 中文概括自己就丢了限定词、只有英文摘录里有的：要照搬了这一条的七成以上才说得准


def _pieces(s):
    return [x for x in re.split(r"[，。；：！？,;!?\n]", str(s or "")) if x.strip()]


def _han(s):
    return len(re.findall(r"[\u4e00-\u9fff]", s))


def _common(a, b):
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return a[m.a:m.a + m.size], m.b, m.b + m.size


def lost_qualifier(text, cards):
    """旁白照搬卡里一句、紧挨着的限定词没了 → [一句提醒]。一句旁白最多报一次。"""
    rows, out = card_rows(cards), []
    for s in re.split(r"[。！？!?\n]", text or ""):
        sq = _sq(s)
        hit = None
        for r in rows:
            whole = _sq(r["zh"])
            for piece in _pieces(r["zh"]):
                p = _sq(piece)
                got, i, j = _common(sq, p)
                if _han(got) < QUAL_MIN:
                    continue
                for name, pat, same in _BEFORE:
                    if pat.search(p[:i]) and not any(w in sq for w in same):
                        hit = hit or (name, pat.search(p[:i]).group(0), got, r)
                for name, pat, same in _AFTER:
                    if pat.search(p[j:]) and not any(w in sq for w in same):
                        hit = hit or (name, pat.search(p[j:]).group(0), got, r)
            en = _EN_MAY.search(r["quote"]) if hit is None else None
            same = _MAY + (_SAID if en and en.group(0) in ("suspected", "alleged") else [])
            if en and not any(w in whole or w in sq for w in same):
                got = _common(sq, whole)[0]
                if _han(got) >= QUAL_MIN_EN and len(got) >= QUAL_SHARE * len(whole):
                    hit = ("可能", en.group(0), got, r)
            if hit:
                break
        if hit:
            out.append("“%s”：%s %s[%d] 里紧挨着这一段还有“%s”，旁白里没有了（限定词照留）" % (
                hit[2][:30], hit[3]["event"], hit[3]["field"], hit[3]["index"], hit[1]))
    return out


# ---------------------------------------------------------------- 审读"必须改"里补的判断
# 审读意见.md 的"## 必须改"每条一节（### 1. 标题；位置和原句／问题／依据／改法）。只取标题或"问题"说"漏了、没讲、只剩一半"的那几条：
# 别的条是改错别的说法，导演自己看审读意见就行，列进来反而长
_MISSING = re.compile(r"没有?讲|没说|没提|没写出|没交代|没有更正|没有.{0,12}(?:反驳|回应|条件|例外)|漏|只留|只剩|只说|只写|少了|丢了?|掉了|删")


def must_items(review):
    """审读意见.md → 必须改的每一条 [(标题, 正文)]。认 "### 1. …" 和 "1. **…**" 两种写法；没有这一节返回空。"""
    out, on = [], False
    for ln in str(review or "").splitlines():
        if re.match(r"^##\s", ln):
            on = "必须改" in ln
            continue
        m = re.match(r"^(?:###\s*)?(?:\*\*)?\d+[.、．]\s*(.+)$", ln) if on else None
        if m:
            out.append([m.group(1).strip().strip("*"), []])
        elif on and out:
            out[-1][1].append(ln)
    return [(a, "\n".join(b)) for a, b in out]


def _quoted(text):
    """一段话里引号括着的中文句子（引号里再套引号的也认）。英文的、太短的不要。"""
    out = []
    for q in re.findall(r"[“\"]([^“”\"]+(?:“[^”]*”[^“”\"]*)*)[”\"]", text):
        out += [x.strip() for x in re.split(r"(?<=[。！？!?；;])", q) if _han(x) >= 10]
    return out


def _part(body, name, stop):
    m = re.search(r"%s(.*?)(?=\n\s*-\s*(?:\*\*)?(?:%s)|\Z)" % (name, stop), body, re.S)
    return m.group(1) if m else ""


_UNTOLD = re.compile(r"(?<!原文)(?:没有?讲|没有更正|没有.{0,12}反驳|只留下?|只剩|只引)")     # 整层意思没讲；别的（"没说是跟谁比""删了可能"）是讲了但少几个字


def judgements(review, cut=None, limit=6):
    """审读补进稿子的关键判断 → [{title, text, events, untold, old}]。
    text：改法里给的、原句里没有的句子，几份稿子都补了的优先（那才是要补的那层意思），其次看新词多少；untold：整层意思没讲（不是少几个字）。"""
    out = []
    for title, body in must_items(review):
        if not _MISSING.search(title):
            continue
        old = words(_part(body, "位置和原句", "问题|依据|改法"), cut)
        cand = []                                          # [(第几行, 句子, 这句的词, 新词)]
        for n, ln in enumerate(_part(body, "改法", "$^").splitlines()):
            if re.search(r"可以删|要删|删掉|_en`?\s*(?:第|末|：|:)", ln):
                continue
            for q in _quoted(ln):
                ws = words(q, cut)
                if len(ws - old) >= 4:
                    cand.append((n, q, ws, ws - old))
        if not cand:
            continue
        twice = {i: max([len(x[3] & y[3]) for y in cand if y[0] != x[0]] or [0]) for i, x in enumerate(cand)}
        i = max(twice, key=lambda k: (twice[k], len(cand[k][3]), -k))
        out.append({"title": re.sub(r"（[^（）]*(?:播客|网页|视频|日卡)[^（）]*）\s*$", "", title), "text": cand[i][1],
                    "events": list(dict.fromkeys(_REF.findall(body))), "untold": bool(_UNTOLD.search(title)), "old": old,
                    "ways": [x[2] for x in cand]})
    return out[:limit]


JUDGE_MIN = 0.4               # 补的那句话里有分量的词，旁白里至少要有几成
JUDGE_SAME = 0.6              # 只少了几个字的那种：旁白得先讲了原来那句话（原句的词有六成以上），才谈得上丢


def lost_judgement(text, cards, review, cut=None):
    """审读补的判断，旁白讲了那件事却没有这层意思 → [一句提醒]。旁白没讲那件事的不报（视频本来就讲不全）。"""
    told = {event_of(s, cards, cut)[0] for s in re.split(r"[。！？!?\n]", text or "") if s.strip()}
    have, out = words(text, cut), []
    for j in judgements(review, cut, limit=99):
        ws = words(j["text"], cut)
        same = ws & j["old"]
        if not set(j["events"]) & told:
            continue
        if any(len((w - j["old"]) & have) >= JUDGE_MIN * len(w - j["old"]) for w in j["ways"]):
            continue                                       # 几份稿子各有各的改法，旁白像其中任一种就算带上了
        lost = len(ws & have) < JUDGE_MIN * len(ws)
        if not j["untold"]:
            lost = len(same) >= 3 and len(same & have) >= JUDGE_SAME * len(same)
        if lost:
            out.append("审读“必须改”补过“%s”（%s），旁白讲了这件事却没带上这层意思：“%s”" % (j["title"][:40], "、".join(j["events"][:3]), j["text"][:80]))
    return out


# ---------------------------------------------------------------- 总入口
def facts_report(chapters, day, cards, notes="", review="", cut=None):
    """chapters：每章旁白（第一章是开场）。返回 {"请改": [...], "提醒": [...]}。一项出错只少这一项，写进提醒。"""
    text, ask, warn = "\n".join(chapters), [], []

    def one(name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001  查事实只是多一道，出错绝不挡旁白
            warn.append("“%s”这一项没查成（%s: %s）" % (name, type(e).__name__, str(e)[:80]))

    def names():
        a, w = places_orgs(text, cards, notes, cut)
        ask.extend(a)
        warn.extend(w)
    one("地名机构", names)
    one("开场日期", lambda: ask.extend(x for x in [opening_date(chapters[0] if chapters else "", day, cards, cut)] if x))
    one("限定词", lambda: warn.extend(lost_qualifier(text, cards)))
    one("审读补的判断", lambda: warn.extend(lost_judgement(text, cards, review, cut)))
    return {"请改": ask, "提醒": warn}
