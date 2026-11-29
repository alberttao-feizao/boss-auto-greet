#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""BOSS 页面交互层：按钮定位、弹窗处理、JD 读取、任职语言判定。

从原仓库 resume_matcher/auto_apply.py 里抽出本技能真正需要的部分，
去掉简历匹配/评分/材料生成那整条依赖链，保证本目录零外部耦合。
"""

import re

# ==================== 选择器 ====================

XPATH_START_CHAT = (
    "//div[@class='btn-container']"
    "//a[@class='btn btn-startchat']"
    "[contains(text(),'立即沟通')]"
)
XPATH_CONTINUE_CHAT = (
    "//div[@class='btn-container']"
    "//a[@class='btn btn-startchat']"
    "[contains(text(),'继续沟通')]"
)
XPATH_DELIVER_RESUME = "//div[@class='btn-container']//a[contains(text(),'投递简历')]"
XPATH_POPUP_CLOSE = "//i[@class='icon-close']"

BOOT_ANCHOR = "//div[@class='btn-container']//a[@class='btn btn-startchat']"

RISK_PAT = re.compile(
    r'安全验证|验证码|操作频繁|异常访问|访问受限|请完成验证|滑块'
    r'|沟通次数|达到上限|今日.*上限|次数已用完'
)

# ==================== 基础操作 ====================


def find_element(dp, selectors, timeout=2.0):
    """按优先级逐个尝试选择器，返回第一个命中的元素。"""
    for sel in selectors:
        try:
            el = dp.ele(sel, timeout=timeout)
            if el:
                return el
        except Exception:
            continue
    return None


def close_popup(dp):
    """关掉可能挡住按钮的弹窗；关不掉不算错误。"""
    try:
        el = dp.ele('xpath:%s' % XPATH_POPUP_CLOSE, timeout=1.0)
        if el:
            el.click()
            return True
    except Exception:
        pass
    return False


def button_text(dp):
    """读「立即沟通/继续沟通」当前文案，读不到返回空串。"""
    for sel in ('css:.btn-startchat', XPATH_START_CHAT, XPATH_CONTINUE_CHAT,
                'css:.btn-container a'):
        try:
            el = dp.ele(sel, timeout=1.5)
            if el:
                txt = (el.text or '').strip()
                if txt:
                    return txt
        except Exception:
            continue
    return ''


def page_risky(dp):
    """页面是否出现风控提示（验证码/限流/额度用尽）。"""
    try:
        body = dp.ele('tag:body', timeout=2)
        text = (body.text if body else '')[:1500]
    except Exception:
        return False
    return bool(RISK_PAT.search(text or ''))


# ==================== JD 与语言判定 ====================

LANG_HARD = re.compile(
    r'(精通|熟练掌握|熟悉|扎实|必须|硬性|要求|具备).{0,14}(C\+\+|Java|Golang|Go语言|Go\s*语言)'
    r'|(C\+\+|Java|Golang|Go语言)\s*(开发经验|编程经验|语言基础|功底)'
)
LANG_ANY = re.compile(r'C\+\+|Java|Golang|Go语言|Rust|Node\.js|PHP|Scala|Kotlin')
LANG_SOFT = re.compile(r'加分|优先|了解|可选|非必须|有.{0,6}经验者优先|nice|plus')


def read_jd(dp):
    """读取岗位详情正文；读不到返回空串。"""
    for sel in ('css:.job-sec-text', 'css:.job-detail-section', 'css:.job-sec',
                'css:[class*="job-detail"] .text', 'css:.detail-content'):
        try:
            el = dp.ele(sel, timeout=1.5)
            if el:
                txt = (el.text or '').strip()
                if len(txt) > 60:
                    return txt
        except Exception:
            continue
    return ''


def lang_blocked(jd, allowed=('Python',)):
    """JD 是否强制要求 allowed 之外的语言。

    判据逐句扫描：
      · 句子里出现其他语言，且带「精通/熟练掌握/必须具备」等硬性措辞 → 命中；
      · 句子同时写了 Python，或写「任一/其中一种/等语言」→ 说明是多选一，不算；
      · 只出现在「加分/优先/了解」语境 → 不算。

    Returns: 命中的原句片段，或 None。
    """
    if not jd:
        return None

    allow_pat = '|'.join(re.escape(a) for a in allowed) if allowed else ''
    multi_ok = re.compile(r'%s|任一|其中一种|等语言|至少一种|任一语言' % allow_pat, re.I) \
        if allow_pat else re.compile(r'任一|其中一种|等语言|至少一种')

    for sent in re.split(r'[。；;\n]', jd):
        sent = sent.strip()
        if len(sent) < 4 or not LANG_ANY.search(sent):
            continue
        # 顿号/逗号是并列分隔符，不能当句子边界切开 ——
        # 「至少熟悉 Golang、Java、Python 中的一种」切开会丢掉 Python，造成误判
        if multi_ok.search(sent):
            continue
        if LANG_SOFT.search(sent) and not re.search(r'必须|硬性|精通', sent):
            continue
        if LANG_HARD.search(sent):
            return sent[:60]
    return None
