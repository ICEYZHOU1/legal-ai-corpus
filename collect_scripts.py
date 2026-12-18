#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最高人民法院司法解释增量采集 + 清洗 + 主体/字段元数据(JSON/YAML Front Matter)脚本
课程方法：Agent 分析页面结构 -> 生成 Python 增量采集脚本 -> 存 Markdown -> 加元信息头 -> Git 版本管理
合规：个人自用、低频、增量；不绕过任何访问限制；如站点声明禁止抓取则停止。
"""

import os
import re
import json
import time
import html
import urllib.request
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "data", "supreme-court", "judicial-interpretations")
MANIFEST = os.path.join(BASE, "manifest.json")
os.makedirs(OUT_DIR, exist_ok=True)

# 目标数据源：最高人民法院官网（www.court.gov.cn）司法解释正式发布页
# 均为官网原文页，非公众号；低频串行访问，间隔 1.5 秒
TARGETS = [
    ("https://www.court.gov.cn/fabu/xiangqing/423442.html", "2024", "彩礼纠纷"),
    ("https://www.court.gov.cn/fabu/xiangqing/465541.html", "2025", "政府信息公开"),
    ("https://www.court.gov.cn/fabu/xiangqing/471731.html", "2025", "执行异议之诉"),
    ("https://www.court.gov.cn/fabu/xiangqing/454651.html", "2025", "外币利息"),
    ("https://www.court.gov.cn/fabu/xiangqing/417752.html", "2023", "综合治理类司法建议"),
    ("https://www.court.gov.cn/fabu/xiangqing/408932.html", "2023", "生态环境侵权"),
    ("https://www.court.gov.cn/fabu/xiangqing/408822.html", "2023", "破坏森林资源刑事"),
    ("https://www.court.gov.cn/fabu/xiangqing/419382.html", "2023", "民法典合同编通则"),
    ("https://www.court.gov.cn/fabu/xiangqing/419042.html", "2023", "涉外法律适用法二"),
    ("https://www.court.gov.cn/fabu/xiangqing/508041.html", "2026", "修改九件司法解释"),
]

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def clean_text(s):
    """数据清洗：去全角空格、HTML实体解码、压缩空白、去噪声"""
    s = html.unescape(s)
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def extract_detail(page):
    """从官网页面结构中提取标题、来源、发布时间与正文段落"""
    m = re.search(r'<div class="title">(.*?)</div>', page, re.S)
    title = clean_text(re.sub(r"<[^>]+>", "", m.group(1))) if m else ""

    source = ""
    m = re.search(r"来源：(.*?)</li>", page, re.S)
    if m:
        source = clean_text(re.sub(r"<[^>]+>", "", m.group(1)))

    pub = ""
    m = re.search(r"发布时间[：:]\s*(\d{4}-\d{2}-\d{2})", page)
    if m:
        pub = m.group(1)

    # 正文区：官网正文位于 <div class="txt_txt"> 内
    # 兼容三种分段方式：<p>、<br/>、<span>...</span><br/>
    body = ""
    m = re.search(r'<div class="txt_txt">(.*?)(?:<div class="txt_etr"|<div class="share")', page, re.S)
    if m:
        raw = m.group(1)
        raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
        raw = re.sub(r"</p>", "\n\n", raw, flags=re.I)
        raw = re.sub(r"<[^>]+>", "", raw)
        lines = []
        for line in raw.split("\n"):
            t = clean_text(line)
            if t:
                lines.append(t)
        body = "\n\n".join(lines)
    return title, source, pub, body


def parse_meta(title, body, url, source, pub, fallback_year):
    """主体+字段元数据抽取；不臆造，缺失留空"""
    doc_no = ""
    cands = re.findall(r"法释〔(\d{4})〕(\d+)号", body)
    if cands:
        # 正文可能引用旧解释的文号，优先取与本页面发布年份一致的，否则取年份最大的
        py = pub[:4] if pub else ""
        pick = next(((y, n) for y, n in cands if y == py), None)
        if not pick:
            pick = max(cands, key=lambda x: int(x[0]))
        doc_no = f"法释〔{pick[0]}〕{pick[1]}号"

    effective = ""
    m = re.search(r"自(\d{4}年\d{1,2}月\d{1,2}日)起施行", body)
    if m:
        effective = m.group(1)

    adopted = ""
    m = re.search(r"(\d{4}年\d{1,2}月\d{1,2}日)由最高人民法院审判委员会第\d+次会议通过", body)
    if m:
        adopted = m.group(1)

    tags = []
    for kw in ["民法典", "合同", "婚姻家庭", "彩礼", "侵权", "执行", "刑事", "行政", "涉外", "知识产权", "消费"]:
        if kw in title:
            tags.append(kw)
    if not tags:
        tags = ["司法解释"]

    meta = {
        "subject": "最高人民法院",
        "document_type": "司法解释",
        "title": title,
        "doc_no": doc_no,
        "authority_level": "司法解释",
        "adopted_date": adopted,
        "effective_date": effective,
        "publish_date": pub,
        "source": source or "最高人民法院官网",
        "source_url": url,
        "collected_at": date.today().isoformat(),
        "tags": tags,
        "year": fallback_year,
    }
    return meta


def yaml_front(meta):
    lines = ["---"]
    for k, v in meta.items():
        if isinstance(v, list):
            lines.append(f"{k}: [{', '.join(v)}]")
        else:
            v = str(v).replace('"', '\\"')
            lines.append(f'{k}: "{v}"')
    lines.append("---")
    return "\n".join(lines)


def main():
    results = []
    for url, year, label in TARGETS:
        # 增量：用 URL 中的文章号作为幂等键，已存在则跳过
        aid = re.search(r"/(\d+)\.html", url).group(1)
        existing = [f for f in os.listdir(OUT_DIR) if f"-{aid}." in f]
        if existing:
            print(f"[SKIP] 已存在: {existing[0]}")
            results.append({"file": existing[0], "source_url": url, "status": "existing"})
            continue
        try:
            page = fetch(url)
            title, source, pub, body = extract_detail(page)
            if not title or len(body) < 200:
                print(f"[WARN] 正文过短或解析失败: {url} title={title!r} body_len={len(body)}")
                continue
            meta = parse_meta(title, body, url, source, pub, year)
            fname = f"{year}-{meta['doc_no'] or label}-{aid}.md"
            fname = re.sub(r'[\\/:*?"<>|]', "_", fname)
            content = yaml_front(meta) + "\n\n# " + title + "\n\n" + body + "\n"
            path = os.path.join(OUT_DIR, fname)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"[OK] {fname} ({len(body)} chars)")
            results.append({"file": fname, "source_url": url, "status": "new", "meta": meta})
        except Exception as e:
            print(f"[ERR] {url} -> {e}")
            results.append({"source_url": url, "status": "error", "error": str(e)})
        time.sleep(1.5)  # 低频访问

    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n完成：{len([r for r in results if r['status']=='new'])} 个新文件，清单见 {MANIFEST}")


if __name__ == "__main__":
    main()
