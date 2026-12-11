#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘 & 猎聘 自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# License  : MIT
"""批量点「立即沟通」（BOSS）或「聊一聊 / 投简历」（猎聘），发出账号内默认招呼语 —— 不输入任何文字。

安全阀：
  · 每个岗位之间随机等待（默认 4-7 秒），模拟人工节奏；
  · 命中验证码/限流/额度用尽 → 立刻整体熔断，本批不再继续；
  · 单批上限默认 25 个（config.max_per_run），避免一口气打光当日额度；
  · 送达判据是按钮状态切换（或弹出 IM 窗口 / 投递成功提示），不谎报成功；
  · languages 非空时，先读 JD：强制要求其他语言就跳过（加分项不算）。

用法:
    python scripts/greet.py --dry-run        # 演练：只看会投谁
    python scripts/greet.py                  # 真投
    python scripts/greet.py --platform liepin
    python scripts/greet.py --max 10
退出码: 0 完成 / 1 有失败 / 2 异常 / 3 需要重新登录 / 4 触发熔断
"""

import argparse
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402
import liepin_ui  # noqa: E402

from DrissionPage import WebPage  # noqa: E402
from boss_crawler.config import co  # noqa: E402
from boss_ui import (  # noqa: E402
    XPATH_START_CHAT,
    button_text, close_popup, find_element, lang_blocked, page_risky, read_jd,
)

CAND_PATH = env.CAND_PATH
LOG_PATH = env.LOG_PATH


def log(entry):
    with open(LOG_PATH, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')


def already_logged():
    return env.settled_links()


def login_lost(dp):
    """会话失效时 BOSS 会把详情页跳到登录页，或者右上角出现「登录/注册」。"""
    try:
        url = dp.url or ''
        if '/web/user' in url:
            return True
        return bool(dp.ele('css:.header-login-btn', timeout=0.5))
    except Exception:
        return False


def _handle_boss(dp, job, url, langs, dry_run):
    """处理单个 BOSS 岗位，返回 ('ok'|'already'|'skip_lang'|'failed'|'login'|'blocked', extra_sleep)。"""
    if login_lost(dp):
        return 'login', 0

    if page_risky(dp):
        log({'ts': time.strftime('%F %T'), 'platform': 'boss', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': 'blocked'})
        return 'blocked', 0

    txt = button_text(dp)
    print('  按钮: %s' % (txt or '(未找到)'), flush=True)

    if '继续沟通' in txt:
        print('  已沟通过，跳过', flush=True)
        log({'ts': time.strftime('%F %T'), 'platform': 'boss', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': 'already'})
        return 'already', None

    if '立即沟通' in txt:
        if langs:
            jd = read_jd(dp)
            reason = lang_blocked(jd, tuple(langs))
            if reason:
                print('  跳过（强制要求其他语言）: %s' % reason, flush=True)
                log({'ts': time.strftime('%F %T'), 'platform': 'boss', 'company': job.get('company'),
                     'title': job.get('title'), 'url': url,
                     'status': 'skip_lang', 'reason': reason})
                return 'skip_lang', random.uniform(2, 4)
            if not jd:
                print('  ⚠ 没读到 JD，无法判定语言，按可投处理', flush=True)

        if dry_run:
            print('  [DRY] 可投', flush=True)
            return 'dry', None

        el = find_element(dp, ['css:.btn-startchat', XPATH_START_CHAT], timeout=2)
        if not el:
            print('  失败: 按钮消失', flush=True)
            return 'failed', None
        el.click()
        time.sleep(2.6)
        close_popup(dp)
        time.sleep(1.4)

        after = button_text(dp)
        sent = ('继续沟通' in after) or (after and after != txt)
        if sent:
            print('  已发送（按钮变为 %s）' % (after or '未知'), flush=True)
            status = 'sent'
        else:
            print('  未确认（按钮仍为 %s）' % (after or '未知'), flush=True)
            status = 'unconfirmed'
        log({'ts': time.strftime('%F %T'), 'platform': 'boss', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': status})
        return ('ok' if sent else 'failed'), None

    print('  跳过: 页面无沟通按钮（可能已下线）', flush=True)
    log({'ts': time.strftime('%F %T'), 'platform': 'boss', 'company': job.get('company'),
         'title': job.get('title'), 'url': url, 'status': 'no_button'})
    return 'failed', None


def _handle_liepin(dp, job, url, langs, dry_run):
    """处理单个猎聘岗位，返回 ('ok'|'already'|'skip_lang'|'failed'|'login'|'blocked', extra_sleep)。"""
    if liepin_ui.login_lost(dp):
        return 'login', 0

    if liepin_ui.page_risky(dp):
        log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': 'blocked'})
        return 'blocked', 0

    if liepin_ui.job_expired(dp):
        print('  跳过: 职位已暂停招聘', flush=True)
        log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': 'no_button'})
        return 'failed', None

    txt = liepin_ui.button_text(dp)
    kind = liepin_ui.classify_button(txt)
    print('  按钮: %s' % (txt or '(未找到)'), flush=True)

    if kind == 'already':
        print('  已沟通过/已投递，跳过', flush=True)
        log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': 'already'})
        return 'already', None

    if kind == 'ready':
        if langs:
            jd = liepin_ui.read_jd(dp)
            reason = liepin_ui.lang_blocked(jd, tuple(langs))
            if reason:
                print('  跳过（强制要求其他语言）: %s' % reason, flush=True)
                log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
                     'title': job.get('title'), 'url': url,
                     'status': 'skip_lang', 'reason': reason})
                return 'skip_lang', random.uniform(2, 4)
            if not jd:
                print('  ⚠ 没读到 JD，无法判定语言，按可投处理', flush=True)

        if dry_run:
            print('  [DRY] 可投', flush=True)
            return 'dry', None

        el = liepin_ui.button_element(dp, timeout=2)
        if not el:
            print('  失败: 按钮消失', flush=True)
            return 'failed', None
        had_im = liepin_ui.has_visible_im(dp)
        el.click()
        time.sleep(2.6)
        confirmed = liepin_ui.im_or_toast_confirmed(dp, had_im_before=had_im)
        liepin_ui.close_popup(dp)
        time.sleep(1.4)

        after = liepin_ui.button_text(dp)
        sent = (liepin_ui.classify_button(after) == 'already') or confirmed
        if sent:
            print('  已发送（按钮/状态: %s）' % (after or '弹窗确认'), flush=True)
            status = 'sent'
        else:
            print('  未确认（按钮仍为 %s）' % (after or '未知'), flush=True)
            status = 'unconfirmed'
        log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
             'title': job.get('title'), 'url': url, 'status': status})
        return ('ok' if sent else 'failed'), None

    print('  跳过: 页面无沟通/投递按钮（可能已下线）', flush=True)
    log({'ts': time.strftime('%F %T'), 'platform': 'liepin', 'company': job.get('company'),
         'title': job.get('title'), 'url': url, 'status': 'no_button'})
    return 'failed', None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--platform', choices=['auto', 'boss', 'liepin'], default='auto',
                    help='投递平台：auto（按链接自动识别）/ boss / liepin')
    ap.add_argument('--max', type=int, help='本批最多投几个')
    ap.add_argument('--dry-run', action='store_true', help='只探测不点击')
    ap.add_argument('--no-lang-filter', action='store_true', help='关闭语言过滤')
    ap.add_argument('--file', default=CAND_PATH, help='岗位清单 JSON')
    args = ap.parse_args()

    cfg = env.load_config()
    profile = env.require_profile()
    if profile is None:
        return 2
    if not os.path.isfile(args.file):
        print('[ERROR] 找不到 %s，先跑 scripts/shortlist.py' % args.file, flush=True)
        return 2

    with open(args.file, encoding='utf-8') as f:
        jobs = json.load(f)

    done = already_logged()
    jobs = [j for j in jobs if j.get('url') not in done]
    limit = args.max or cfg['max_per_run']
    jobs = jobs[:limit]

    langs = [] if args.no_lang_filter else (profile.get('languages') or [])
    delay_lo, delay_hi = (cfg.get('delay_seconds') or [4, 7])[:2]

    env.hr('批量打招呼')
    print('待处理: %d 个 ｜ 上限 %d ｜ 间隔 %.0f-%.0f 秒' % (len(jobs), limit, delay_lo, delay_hi), flush=True)
    print('语言过滤: %s' % ('只接受 ' + '/'.join(langs) if langs else '关闭'), flush=True)
    print('模式: %s' % ('演练（不点击）' if args.dry_run else '真实发送'), flush=True)

    if not jobs:
        print('\n没有待投岗位。', flush=True)
        return 0

    dp = WebPage(chromium_options=co)
    ok = already = failed = skipped = 0

    try:
        for i, job in enumerate(jobs, 1):
            url = job.get('url', '')
            plat = args.platform if args.platform != 'auto' else (job.get('platform') or env.infer_platform(url))
            name = '[%s] %s · %s' % (env.platform_short(plat), job.get('company', '?'), (job.get('title') or '?')[:26])
            print('\n--- [%d/%d] %s ---' % (i, len(jobs), name), flush=True)

            if not url:
                failed += 1
                print('  跳过: 无链接', flush=True)
                continue

            try:
                dp.get(url)
                time.sleep(3)

                handler = _handle_liepin if plat == 'liepin' else _handle_boss
                outcome, custom_wait = handler(dp, job, url, langs, args.dry_run)

                if outcome == 'login':
                    print('  [LOGIN_NEEDED] %s 登录已失效，停止本批。请重新扫码: python scripts/login.py --platform %s'
                          % (env.platform_label(plat), plat), flush=True)
                    dp.quit()
                    print('\n已处理 %d 个 ｜ 成功 %d ｜ 已沟通 %d ｜ 跳过 %d ｜ 失败 %d'
                          % (i - 1, ok, already, skipped, failed), flush=True)
                    return 3

                if outcome == 'blocked':
                    print('  [BREAK] %s 命中验证码/限流/额度提示，立即停止本批' % env.platform_label(plat), flush=True)
                    dp.quit()
                    print('\n熔断：已处理 %d 个 ｜ 成功 %d ｜ 已沟通 %d ｜ 跳过 %d ｜ 失败 %d'
                          % (i - 1, ok, already, skipped, failed), flush=True)
                    return 4

                if outcome == 'ok':
                    ok += 1
                elif outcome == 'already':
                    already += 1
                elif outcome == 'skip_lang':
                    skipped += 1
                elif outcome == 'failed':
                    failed += 1

                if i < len(jobs):
                    wait = custom_wait if custom_wait is not None else random.uniform(delay_lo, delay_hi)
                    print('  等待 %.1f 秒...' % wait, flush=True)
                    time.sleep(wait)
                continue

            except Exception as exc:
                failed += 1
                print('  异常: %s' % exc, flush=True)

            if i < len(jobs):
                wait = random.uniform(delay_lo, delay_hi)
                print('  等待 %.1f 秒...' % wait, flush=True)
                time.sleep(wait)

        dp.quit()
        print('\n完成：成功 %d ｜ 已沟通过 %d ｜ 语言跳过 %d ｜ 失败 %d ｜ 共 %d'
              % (ok, already, skipped, failed, len(jobs)), flush=True)
        print('日志: %s' % LOG_PATH, flush=True)
        return 0 if failed == 0 else 1
    except Exception as exc:
        print('[ERROR] %s' % exc, flush=True)
        try:
            dp.quit()
        except Exception:
            pass
        return 2


if __name__ == '__main__':
    sys.exit(main())
