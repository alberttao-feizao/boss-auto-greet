#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""一键流程：需求采集 → 登录 → 抓岗位 → 筛选 → 批量打招呼。

分成五步是为了让每一步都能单独重跑；本脚本只是把顺序串起来，
任何一步失败都会停下，不带着坏状态往下走。

用法:
    python scripts/run.py --intake "我是2027届，在深圳和上海找后端开发，只会Python"
    python scripts/run.py                 # 已有画像：登录→抓→筛→发
    python scripts/run.py --skip-crawl    # 已有数据，只重新筛选并发送
    python scripts/run.py --dry-run       # 只到筛选为止，不发送
    python scripts/run.py --skip-login    # 确认已登录，省一次检测
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'core'))
import env  # noqa: E402


def run(script, *args):
    cmd = [sys.executable, os.path.join(HERE, script)] + list(args)
    shown = ' '.join(a if ' ' not in a else '"%s"' % a for a in args)
    print('\n$ python scripts/%s %s' % (script, shown), flush=True)
    return subprocess.call(cmd, cwd=env.ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--intake', metavar='原话',
                    help='把求职者的自然语言描述交给需求采集，然后继续流程')
    ap.add_argument('--skip-login', action='store_true')
    ap.add_argument('--skip-crawl', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--max', type=int)
    args = ap.parse_args()

    # 第一步永远是「知道自己要什么」：没有画像就不往下走
    if args.intake:
        code = run('intake.py', '--text', args.intake)
        if code != 0:
            return code
    elif env.load_profile() is None:
        env.hr('还没有求职画像')
        print('先跑一次需求采集，用一句大白话说明你要找什么工作：', flush=True)
        print('  python scripts/run.py --intake "我是2027届，在深圳和上海找后端开发，只会Python"', flush=True)
        print('\n不确定怎么说？看引导和示例：', flush=True)
        print('  python scripts/intake.py', flush=True)
        return 1

    if not args.skip_login:
        code = run('login.py')
        if code != 0:
            print('\n[STOP] 登录未完成，流程中止。先跑 python scripts/login.py 扫码。', flush=True)
            return code

    if not args.skip_crawl:
        code = run('crawl.py')
        if code not in (0, None):
            print('\n[STOP] 抓取失败（退出码 %s），流程中止。' % code, flush=True)
            return code

    code = run('select.py')
    if code != 0:
        return code

    if args.dry_run:
        print('\n[DRY-RUN] 已停在筛选结果，未发送。去掉 --dry-run 才会真投。', flush=True)
        return 0

    argv = []
    if args.max:
        argv += ['--max', str(args.max)]
    return run('greet.py', *argv)


if __name__ == '__main__':
    sys.exit(main())
