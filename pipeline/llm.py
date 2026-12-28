"""frontier-daily 的大模型调用：小米 MiMo（OpenAI 兼容接口）。

密钥规则：只从环境变量 MIMO_API_KEY、MIMO_BASE_URL 读取。本机测试时用 load_local_env()
从本机 .env（位置只看环境变量 FD_ENV_FILE，没设就不读）读入这两个变量，绝不输出它们的值。
只允许 mimo-v2.6 一代（用户 2026-10-14 规定）。
"""
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

import certifi

# uv 装的独立 Python 不带系统证书，用 certifi 的证书库，否则 HTTPS 会报证书校验失败
_SSL = ssl.create_default_context(cafile=certifi.where())

# 本机 .env 的位置：只看环境变量 FD_ENV_FILE；没设就是 None，不读文件
ENV_FILE = Path(os.environ["FD_ENV_FILE"]).expanduser() if os.environ.get("FD_ENV_FILE") else None
FLASH = "mimo-v2.6-flash"
PRO = "mimo-v2.6-pro"


def load_local_env(wanted_keys=("MIMO_API_KEY", "MIMO_BASE_URL")):
    """从本机 .env（FD_ENV_FILE）读取所需变量注入环境（不输出值），返回各变量是否已就位。"""
    if ENV_FILE is not None and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            if k in wanted_keys and not os.environ.get(k):
                os.environ[k] = v.strip().strip('"').strip("'")
    return {k: bool(os.environ.get(k)) for k in wanted_keys}


class ContentFiltered(RuntimeError):
    """MiMo 自己的内容审查不肯处理这份材料（finish_reason 是 content_filter）。同一份材料时过时不过，所以和别的错分开。"""


def _hide(text):
    key = os.environ.get("MIMO_API_KEY", "")
    return text.replace(key, "<已隐藏>") if key else text


def chat(model, system, user, max_tokens=8000, temperature=0.3, timeout=600, retries=3, extra=None):
    """返回 {"content", "usage", "seconds", "model"}；失败抛 RuntimeError（信息里不含密钥）。
    extra：额外的请求字段，原样并进请求，如 {"thinking": {"type": "disabled"}}（MiMo 文档：关深度思考）。"""
    if not str(model).startswith("mimo-v2.6"):
        raise ValueError(f"不允许使用旧模型 {model}，请用 {FLASH} 或 {PRO}")
    key, base = os.environ.get("MIMO_API_KEY", ""), os.environ.get("MIMO_BASE_URL", "")
    if not key or not base:
        raise RuntimeError("没有 MiMo 密钥（MIMO_API_KEY、MIMO_BASE_URL）")
    payload = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system},
                            {"role": "user", "content": user}]}
    payload.update(extra or {})
    req_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    url = base.rstrip("/") + "/chat/completions"
    last = ""
    for attempt in range(retries):
        t0 = time.time()
        req = urllib.request.Request(url, data=req_body, method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                data = json.loads(r.read().decode("utf-8"))
            ch = data["choices"][0]
            if ch.get("finish_reason") == "content_filter":
                raise ContentFiltered("MiMo 内容过滤，拒绝生成")
            return {"content": (ch["message"].get("content") or "").strip(),
                    "usage": data.get("usage", {}), "seconds": round(time.time() - t0, 1),
                    "model": model, "finish": ch.get("finish_reason")}
        except urllib.error.HTTPError as e:
            last = _hide(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(20 * (attempt + 1))
                continue
            raise RuntimeError(last) from None
        except (urllib.error.URLError, TimeoutError) as e:
            last = _hide(f"{e.__class__.__name__}: {str(e)[:200]}")
            if attempt < retries - 1:
                time.sleep(15 * (attempt + 1))
                continue
            raise RuntimeError(last) from None
    raise RuntimeError(last or "MiMo 调用失败")


def parse_json(text):
    """去掉代码块围栏后解析 JSON；模型偶尔在前后加说明文字，取第一个完整的 { … }。"""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        s, e = t.find("{"), t.rfind("}")
        if s >= 0 and e > s:
            return json.loads(t[s:e + 1])
        raise


def cut_retry_on():
    """事件卡等 JSON 回答被截断时，关思考、放宽上限再要一次（2026-12-27 加，默认开）。环境变量 FD_CARD_CUT_RETRY=off 回到原来：
    只补一句提醒、上限不变地再试一次。"""
    return str(os.environ.get("FD_CARD_CUT_RETRY") or "").strip().lower() not in ("off", "0", "false", "no", "关")


def _why_bad(r, max_tokens):
    """回答解析不了时的说明：只写结束原因、字数和用量，不带回答内容（公开仓库的日志里不印稿子）。"""
    u = r.get("usage") or {}
    think = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    return "结束原因 %s，正文 %d 字，输出 %s token%s，上限 %s" % (
        r.get("finish") or "没给", len(r.get("content") or ""), u.get("completion_tokens", "没给"),
        "（思考 %s）" % think if think is not None else "", max_tokens or "默认")


CUT_MAX = 48000          # 截断后重要一次的输出上限；和 cloud/backup_writer.py 选题、审读用的一样


def chat_json(model, system, user, **kw):
    """要求只输出 JSON；解析失败时再试一次：被输出上限截断的（finish_reason 是 length）关思考、把上限放到 CUT_MAX 再要，
    别的情况补一句提醒再要。两次都不行就报 RuntimeError，写明每次的结束原因和用量。
    12-27 加：周日专题卡（16 篇材料）两次都断在半截，日志里只有一句 JSONDecodeError，看不出是截断，而且第二次照原样要、照样断。"""
    r = chat(model, system, user, **kw)
    try:
        return parse_json(r["content"]), r
    except (json.JSONDecodeError, ValueError):
        why = [_why_bad(r, kw.get("max_tokens"))]
        kw2 = dict(kw)
        if cut_retry_on() and r.get("finish") == "length":
            kw2["max_tokens"] = max(CUT_MAX, int(kw.get("max_tokens") or 0))
            kw2["extra"] = {**(kw.get("extra") or {}), "thinking": {"type": "disabled"}}
        print("  注意：MiMo 的 JSON 不完整（%s），%s再要一次" % (why[0], "关思考、上限放到 %d，" % kw2["max_tokens"] if kw2 != kw else ""),
              flush=True)
        r2 = chat(model, system, user + "\n\n（再次提醒：只输出一个合法的 JSON 对象，不要任何说明文字。）", **kw2)
        try:
            return parse_json(r2["content"]), r2
        except (json.JSONDecodeError, ValueError):
            why.append(_why_bad(r2, kw2.get("max_tokens")))
            raise RuntimeError("MiMo 两次都没给出完整的 JSON：第 1 次 %s；第 2 次 %s" % tuple(why)) from None
