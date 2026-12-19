#!/usr/bin/env python3
"""
自动优选刷新器（精简版）
========================
每 2 小时由 GitHub Actions 运行：
  1. 拉取公共优选 API（cf.090227.xyz，电信/联通/移动三条线路）
  2. 合并去重，规范化为 edgetunnel 优选 API 能吃的 `IP:443#备注` 行
  3. 追加少量静态优选域名作兜底
  4. 输出 public/optimal.txt，由 GitHub Pages 发布

安全规则：三家 API 合计拉到的条目 < 3 时以失败退出，workflow 不会发布，
GitHub Pages 上保留上一版好列表，绝不发空表。
每条线路拉取失败或返回为空时自动重试 3 次（间隔递增），
避免公共 API 偶发抖动导致整轮刷新失败。
仅使用 Python 标准库，无第三方依赖。
"""

import os
import sys
import time
import ipaddress
import urllib.request
from datetime import datetime, timezone

APIS = [
    ("电信", "https://cf.090227.xyz/ct?ips=8&port=443"),
    ("联通", "https://cf.090227.xyz/cu?ips=8&port=443"),
    ("移动", "https://cf.090227.xyz/cmcc?ips=8&port=443"),
]

# 静态优选域名兜底（社区常用 CF 优选域名，仅作末尾补充）
STATIC_FALLBACK = [
    ("saas.sin.fan:443", "静态优选1"),
    ("cdn.204910.best:443", "静态优选2"),
    ("cf.877774.xyz:443", "静态优选3"),
    ("www.shopify.com:443", "静态优选4"),
]

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public", "optimal.txt")
MIN_API_ENTRIES = 12
TIMEOUT = 20
MAX_ATTEMPTS = 3


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (edge-optimal)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read(1 << 20).decode("utf-8", "replace")


def parse(text):
    """解析 `IP#备注` 或 `IP:端口#备注`，只接受公网 IPv4 且端口为 443（或无端口）。"""
    ips = []
    for chunk in text.replace(",", "\n").splitlines():
        line = chunk.strip()
        if not line or line.startswith("#"):
            continue
        addr = line.split("#")[0].strip()
        host, _, port = addr.partition(":")
        if port and port.strip() != "443":
            continue
        try:
            ip = ipaddress.IPv4Address(host.strip())
        except ValueError:
            continue
        if ip.is_global:
            ips.append(str(ip))
    return ips


def fetch_ips(carrier, url):
    """拉取单条线路，失败或为空时重试，最多 MAX_ATTEMPTS 次。"""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            ips = parse(fetch(url))
            if ips:
                return ips
            print(f"[WARN] {carrier}优选 API 第 {attempt} 次返回为空", flush=True)
        except Exception as exc:
            print(f"[WARN] {carrier}优选 API 第 {attempt} 次拉取失败: {exc}", flush=True)
        if attempt < MAX_ATTEMPTS:
            time.sleep(5 * attempt)
    return []


def main():
    lines = []
    seen = set()
    total_api = 0
    for carrier, url in APIS:
        ips = fetch_ips(carrier, url)
        count = 0
        for ip in ips:
            if ip in seen:
                continue
            seen.add(ip)
            count += 1
            total_api += 1
            lines.append(f"{ip}:443#{carrier}优选{count:02d}")
        print(f"[OK] {carrier}: 新增 {count} 条", flush=True)

    if total_api < MIN_API_ENTRIES:
        print(f"[FATAL] 优选 API 合计仅 {total_api} 条 (< {MIN_API_ENTRIES})，判定本次运行失败，不发布。", flush=True)
        sys.exit(1)

    for addr, remark in STATIC_FALLBACK:
        host = addr.split(":")[0]
        if host not in seen:
            seen.add(host)
            lines.append(f"{addr}#{remark}")

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    tmp_path = OUT_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp_path, OUT_PATH)
    print(f"[DONE] 共 {len(lines)} 条（API {total_api} + 静态 {len(lines) - total_api}），生成于 {stamp} -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
