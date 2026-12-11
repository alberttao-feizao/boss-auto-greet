#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘 & 猎聘 自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# License  : MIT
"""猎聘页面交互层：登录检测、风控判定、按钮定位、弹窗处理、JD 读取。

复用了 boss_ui.find_element 与 boss_ui.lang_blocked，顶层仅使用标准库，
避免在无 DrissionPage 的测试环境（如 CI）中导入失败。
"""

import re

from boss_ui import find_element, lang_blocked  # noqa: F401

JOBS_URL = 'https://www.liepin.com/zhaopin/?init=1'
LOGIN_URL = 'https://www.liepin.com/login'

# ==================== 选择器 ====================

# 按钮必须限定在详情页主操作区（.job-apply-container / .job-apply-operate）内，
# 避开页面右侧推荐职位列表里的大量 chat-chat 按钮。
BTN_SELECTORS = (
    'css:.job-apply-operate .apply-box .btn-main',
    'css:.job-apply-container .apply-box a',
    'css:.job-apply-container [data-selector="chat-chat"]',
    'css:.job-apply-operate a',
    'css:.job-apply-operate button',
    'xpath://section[contains(@class,"job-apply-container")]//a[contains(text(),"聊一聊") or contains(text(),"继续聊") or contains(text(),"立即沟通") or contains(text(),"继续沟通") or contains(text(),"已沟通") or contains(text(),"投简历") or contains(text(),"投递简历") or contains(text(),"已投递") or contains(text(),"优先投递") or contains(text(),"立即申请") or contains(text(),"已申请")]',
    'xpath://section[contains(@class,"job-apply-container")]//button[contains(.,"聊一聊") or contains(.,"继续聊") or contains(.,"立即沟通") or contains(.,"继续沟通") or contains(.,"已沟通") or contains(.,"投简历") or contains(.,"投递简历") or contains(.,"已投递") or contains(.,"优先投递") or contains(.,"立即申请") or contains(.,"已申请")]',
)

JD_SELECTORS = (
    'css:[data-selector="job-intro-content"]',
    'css:.job-intro-container dd',
    'css:.job-intro-container',
    'css:.job-detail-box',
    'css:[class*="job-intro"]',
)

POPUP_CLOSE_SELECTORS = (
    'css:.ant-modal-close',
    'css:.im-close',
    'css:[class*="close-btn"]',
    'css:.icon-close',
)

RISK_URL = re.compile(r'captcha|geetest|verify|safe[_-]?check|sec\.liepin|antispam|waf', re.I)
RISK_TITLE = re.compile(r'安全验证|人机验证|验证码|滑动验证|访问验证')
RISK_SELECTORS = (
    'css:#captcha',
    'css:[class*="geetest"]',
    'css:[class*="nc_container"]',
    'css:[class*="verify-wrap"]',
    'css:[class*="captcha"]',
)
RISK_PAT = re.compile(
    r'操作频繁|访问受限|异常访问|请完成验证|行为异常'
    r'|沟通次数.{0,8}(上限|已达|用完)|今日.{0,6}上限|投递次数.{0,8}(上限|已达|用完)'
)

EXPIRED_PAT = re.compile(r'该职位已暂停招聘|此职位停止招聘|已停止招聘|职位已下线')

ALREADY_WORDS = ('继续聊', '继续沟通', '已沟通', '已投递', '已申请')
READY_WORDS = ('聊一聊', '立即沟通', '投简历', '投递简历', '优先投递', '立即申请')


# ==================== 登录与状态判定 ====================

def _cookie_dict(dp):
    """提取当前浏览器 Cookie 为 {name: value}。"""
    cookies = {}
    try:
        for c in dp.cookies(all_domains=True):
            if isinstance(c, dict):
                name = c.get('name')
                val = c.get('value')
            else:
                name = getattr(c, 'name', None)
                val = getattr(c, 'value', None)
            if name:
                cookies[name] = '' if val is None else str(val)
    except Exception:
        pass
    return cookies


def _has_auth_cookie(cookies):
    unique_key = (cookies.get('UniqueKey') or '').strip().strip('"').strip("'")
    lt_auth = (cookies.get('lt_auth') or '').strip()
    valid_flag = (cookies.get('liepin_login_valid') or '').strip().lower()
    return bool(unique_key) or bool(lt_auth) or (valid_flag in ('1', 'true'))


def probe_login(dp):
    """检测猎聘是否处于已登录状态，返回 (ok, info)。"""
    try:
        url = dp.url or ''
    except Exception:
        url = ''
    in_login = ('/login' in url.lower()) or ('passport.liepin.com' in url.lower())
    try:
        has_login_btn = bool(dp.ele('css:#header-quick-menu-login', timeout=0.6))
    except Exception:
        has_login_btn = False
    cookies = _cookie_dict(dp)
    auth = _has_auth_cookie(cookies)
    ok = (not in_login) and (not has_login_btn) and auth
    return ok, {
        'url': url[:80],
        'login_page': in_login,
        'login_btn': has_login_btn,
        'auth_cookie': auth,
    }


def login_lost(dp):
    """会话失效或出现登录弹窗拦截时返回 True。"""
    try:
        url = dp.url or ''
    except Exception:
        return False
    low = url.lower()
    if ('/login' in low) or ('passport.liepin.com' in low):
        return True
    try:
        if dp.ele('css:#header-quick-menu-login', timeout=0.5):
            return True
    except Exception:
        pass
    # 检测点击或跳转触发的登录弹窗（同时没有鉴权 Cookie）
    try:
        has_modal = bool(dp.ele('css:[class*="login-modal"], css:[class*="passport-login"]', timeout=0.4))
    except Exception:
        has_modal = False
    if has_modal and not _has_auth_cookie(_cookie_dict(dp)):
        return True
    return False


def page_risky(dp):
    """页面是否触发猎聘验证码、限流或每日沟通上限。"""
    try:
        url = dp.url or ''
        title = dp.title or ''
    except Exception:
        return False

    if RISK_URL.search(url) or RISK_TITLE.search(title):
        return True

    for sel in RISK_SELECTORS:
        try:
            if dp.ele(sel, timeout=0.4):
                return True
        except Exception:
            continue

    try:
        body = dp.ele('tag:body', timeout=2)
        text = (body.text if body else '')[:1200]
    except Exception:
        return False
    return bool(RISK_PAT.search(text or ''))


def job_expired(dp):
    """判断详情页职位是否已暂停招聘或下线。"""
    try:
        if dp.ele('css:[data-testid="detail-expired"]', timeout=0.4):
            return True
        container = dp.ele('css:.job-apply-container, css:[class*="expired"]', timeout=0.4)
        if container and EXPIRED_PAT.search(container.text or ''):
            return True
    except Exception:
        pass
    return False


# ==================== 交互与 JD 读取 ====================

def button_element(dp, timeout=1.5):
    """定位职位详情页主操作区按钮。"""
    return find_element(dp, BTN_SELECTORS, timeout=timeout)


def button_text(dp):
    """读取主操作按钮当前文案，读不到返回空串。"""
    el = button_element(dp, timeout=1.5)
    if not el:
        return ''
    try:
        return (el.text or '').strip()
    except Exception:
        return ''


def classify_button(text):
    """把猎聘按钮文案归类为 already / ready / none。"""
    t = (text or '').strip()
    if not t:
        return 'none'
    if any(w in t for w in ALREADY_WORDS):
        return 'already'
    if any(w in t for w in READY_WORDS):
        return 'ready'
    return 'none'


IM_SELECTORS = (
    'css:[class*="im-chat"]',
    'css:[class*="chat-drawer"]',
    'css:[class*="im-panel"]',
)
TOAST_SELECTORS = (
    'css:.ant-message-success',
    'xpath://*[contains(text(),"已投递") or contains(text(),"投递成功") or contains(text(),"沟通成功") or contains(text(),"招呼已发送")]',
)


def _is_visible(el):
    """兼容 DrissionPage 元素对象与测试桩的可见性判断。"""
    if not el:
        return False
    states = getattr(el, 'states', None)
    if states is not None and hasattr(states, 'is_displayed'):
        try:
            return bool(states.is_displayed)
        except Exception:
            return True
    return True


def has_visible_im(dp):
    """当前页面是否存在可见的 IM 聊天窗口或抽屉。"""
    for sel in IM_SELECTORS:
        try:
            el = dp.ele(sel, timeout=0.4)
            if _is_visible(el):
                return True
        except Exception:
            continue
    return False


def has_success_toast(dp):
    """当前页面是否出现可见的投递/沟通成功提示。"""
    for sel in TOAST_SELECTORS:
        try:
            el = dp.ele(sel, timeout=0.4)
            if _is_visible(el):
                return True
        except Exception:
            continue
    return False


def im_or_toast_confirmed(dp, had_im_before=False):
    """点击后探测是否新弹出可见 IM 窗口或出现投递成功提示。"""
    if has_success_toast(dp):
        return True
    if not had_im_before and has_visible_im(dp):
        return True
    return False


def close_popup(dp):
    """关闭点击后可能弹出的 IM 浮层或提示框，关不掉不算错误。"""
    for sel in POPUP_CLOSE_SELECTORS:
        try:
            el = dp.ele(sel, timeout=0.6)
            if el:
                el.click()
                return True
        except Exception:
            continue
    return False


def read_jd(dp):
    """读取猎聘职位介绍正文；长度不足或读不到返回空串。"""
    for sel in JD_SELECTORS:
        try:
            el = dp.ele(sel, timeout=1.5)
            if el:
                txt = (el.text or '').strip()
                if len(txt) > 40:
                    return txt
        except Exception:
            continue
    return ''
