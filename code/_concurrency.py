#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""並行數偵測（共用模組）：free-threaded 偵測、可用核心數、worker 數決定。

生成腳本同 template 共用同一套邏輯，避免每個 script 複製一份。
"""
import os
import sys
import sysconfig


def detect_free_threading():
    # 官方 free-threaded 偵測（PEP 703／PEP 779，python3.14t）
    try:
        return sysconfig.get_config_var("Py_GIL_DISABLED") == 1 and not sys._is_gil_enabled()
    except Exception:
        return False


def detect_cpu_cores():
    # 自動偵測真正可用核心：container／cgroup／taskset 限制下 cpu_count() 會報 host 數值
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        return max(1, len(os.process_cpu_count() or 0))
    except AttributeError:
        pass
    return max(1, os.cpu_count() or 4)


def worker_count(total):
    override = os.environ.get("RSS_WORKERS", "").strip()
    if override.isdigit() and int(override) >= 1:
        return max(1, min(int(override), max(total, 1)))
    if total <= 1:
        return 1
    if detect_free_threading():
        return min(8, max(2, total // 10))
    # GIL 已啟用（lxml 等未宣告 free-threading safe）：threads 自動對齊可用核心，I/O 等待照樣釋放 GIL
    return max(1, min(detect_cpu_cores(), total))
