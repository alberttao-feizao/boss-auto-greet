#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘 & 猎聘 自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# License  : MIT
"""扫码登录 BOSS 直聘 / 猎聘，并把会话持久化到 assets/chrome_user_data。

BOSS 判据（三条全过才算登录成功）：
  1. 当前 URL 不在登录页
  2. 页面上没有「登录/注册」按钮
  3. 拿到了鉴权 cookie（zp_at / wt2）

猎聘判据（三条全过才算登录成功）：
  1. 当前 URL 不在登录页
  2. 页面上没有 `#header-quick-menu-login`
  3. 拿到了鉴权 cookie（UniqueKey / lt_auth / liepin_login_valid）

用法:
    python scripts/login.py                        # 默认检测 BOSS
    python scripts/login.py --platform liepin      # 检测猎聘
    python scripts/login.py --platforms boss,liepin
    python scripts/login.py --timeout 300
退出码: 0 已登录 / 1 超时未登录 / 2 异常
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402
import liepin_ui  # noqa: E402

from DrissionPage import WebPage  # noqa: E402
from boss_crawler.config import co  # noqa: E402

JOBS_URL = 'https://www.zhipin.com/web/geek/job'
LOGIN_URL = 'https://www.zhipin.com/web/user/?ka=header-login'


def _cookie_names(dp):
    names = set()
    try:
        for c in dp.cookies(all_domains=True):
            n = c.get('name') if isinstance(c, dict) else getattr(c, 'name', None)
            if n:
                names.add(n)
    except Exception:
        pass
    return names


def probe(dp):
    """BOSS 登录检测。"""
    url = dp.url or ''
    in_login = ('/web/user/' in url) or ('login' in url.lower())
    try:
        has_btn = bool(dp.ele('xpath://*[contains(@class,"header-login-btn")]', timeout=0.6))
    except Exception:
        has_btn = False
    names = _cookie_names(dp)
    auth = ('zp_at' in names) or ('wt2' in names)
    ok = (not in_login) and (not has_btn) and auth
    return ok, {'url': url[:80], 'login_page': in_login, 'login_btn': has_btn, 'auth_cookie': auth}


def login_one(dp, platform, timeout):
    """检测并在未登录时引导用户扫码完成单个平台的登录。返回 0/1。"""
    if platform == 'liepin':
        label = '猎聘'
        jobs_url = liepin_ui.JOBS_URL
        login_url = liepin_ui.LOGIN_URL
        probe_fn = liepin_ui.probe_login
        scan_hint = '请用猎聘 App 扫码或手机号登录'
    else:
        label = 'BOSS 直聘'
        jobs_url = JOBS_URL
        login_url = LOGIN_URL
        probe_fn = probe
        scan_hint = '请用 BOSS App 扫码'

    env.hr('登录检测 · %s' % label)
    dp.get(jobs_url)
    time.sleep(2.5)

    ok, info = probe_fn(dp)
    print('[状态] %s' % info, flush=True)
    if ok:
        print('[LOGIN_OK] %s 已登录，会话已持久化' % label, flush=True)
        return 0

    print('[LOGIN_NEEDED] %s 未登录，正在打开登录页 —— %s' % (label, scan_hint), flush=True)
    dp.get(login_url)
    deadline = time.time() + timeout
    last = 0
    while time.time() < deadline:
        time.sleep(4)
        try:
            ok, info = probe_fn(dp)
            if ok:
                print('[LOGIN_OK] %s 登录成功，正在写入会话' % label, flush=True)
                return 0
        except Exception:
            pass
        waited = int(time.time() - (deadline - timeout))
        if waited - last >= 60:
            last = waited
            print('[WAIT] 已等待 %d 秒' % waited, flush=True)

    print('[LOGIN_TIMEOUT] %d 秒内未检测到 %s 登录' % (timeout, label), flush=True)
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--platforms', '--platform', dest='platforms', default='boss',
                    help='要检查登录的平台，如 boss / liepin / boss,liepin')
    ap.add_argument('--timeout', type=int, default=600)
    args = ap.parse_args()

    platforms = env.parse_platforms(args.platforms)
    if not platforms:
        print('[ERROR] 无法识别平台参数: %s（可选 boss / liepin / boss,liepin）' % args.platforms, flush=True)
        return 2

    dp = WebPage(chromium_options=co)
    try:
        for plat in platforms:
            code = login_one(dp, plat, args.timeout)
            if code != 0:
                dp.quit()
                return code

        dp.quit()
        print('[LOGIN_OK] 会话已保存到 assets/chrome_user_data', flush=True)
        return 0
    except Exception as exc:
        print('[LOGIN_FAIL] %s' % exc, flush=True)
        try:
            dp.quit()
        except Exception:
            pass
        return 2


if __name__ == '__main__':
    sys.exit(main())
