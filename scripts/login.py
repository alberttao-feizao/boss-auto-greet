#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""扫码登录 BOSS，并把会话持久化到 assets/chrome_user_data。

判据（三条全过才算登录成功，避免原仓库 check_login_status 默认-True 的假阳性）：
  1. 当前 URL 不在登录页
  2. 页面上没有「登录/注册」按钮
  3. 拿到了鉴权 cookie（zp_at / wt2）

用法:
    python scripts/login.py            # 检查；未登录则打开扫码页并等待
    python scripts/login.py --timeout 300
退出码: 0 已登录 / 1 超时未登录 / 2 异常
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402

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
    url = dp.url or ''
    in_login = ('/web/user/' in url) or ('login' in url.lower())
    try:
        has_btn = bool(dp.eles('xpath://*[contains(@class,"header-login-btn")]'))
    except Exception:
        has_btn = False
    names = _cookie_names(dp)
    auth = ('zp_at' in names) or ('wt2' in names)
    ok = (not in_login) and (not has_btn) and auth
    return ok, {'url': url[:80], 'login_page': in_login, 'login_btn': has_btn, 'auth_cookie': auth}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--timeout', type=int, default=600)
    args = ap.parse_args()

    dp = WebPage(chromium_options=co)
    try:
        env.hr('登录检测')
        dp.get(JOBS_URL)
        time.sleep(2.5)

        ok, info = probe(dp)
        print('[状态] %s' % info, flush=True)
        if ok:
            print('[LOGIN_OK] 已登录，会话已持久化', flush=True)
            dp.quit()
            return 0

        print('[LOGIN_NEEDED] 未登录，正在打开扫码页 —— 请用 BOSS App 扫码', flush=True)
        dp.get(LOGIN_URL)
        deadline = time.time() + args.timeout
        last = 0
        while time.time() < deadline:
            time.sleep(4)
            try:
                ok, info = probe(dp)
                if ok:
                    print('[LOGIN_OK] 扫码成功，正在写入会话', flush=True)
                    dp.quit()
                    print('[LOGIN_OK] 会话已保存到 assets/chrome_user_data', flush=True)
                    return 0
            except Exception:
                pass
            waited = int(time.time() - (deadline - args.timeout))
            if waited - last >= 60:
                last = waited
                print('[WAIT] 已等待 %d 秒' % waited, flush=True)

        print('[LOGIN_TIMEOUT] %d 秒内未检测到登录' % args.timeout, flush=True)
        dp.quit()
        return 1
    except Exception as exc:
        print('[LOGIN_FAIL] %s' % exc, flush=True)
        try:
            dp.quit()
        except Exception:
            pass
        return 2


if __name__ == '__main__':
    sys.exit(main())
