#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘 & 猎聘 自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# License  : MIT
"""一键流程：边爬边投（支持 BOSS 直聘 与 猎聘 双平台）。

把要抓的内容拆成一批一批：一个平台 × 一个公司（或方向） × 一个城市。
每批抓完立刻筛选、立刻打招呼，然后再抓下一批 —— 第一封招呼几分钟内就能发出去，
不用等所有城市、所有方向全部抓完。

平台选择（执行时确定）：
  · 通过 --platforms 指定（boss / liepin / boss,liepin / 猎聘）；
  · 或在 profile.json 里写好 platforms；
  · 均未指定时，交互终端会弹出菜单让用户选择，非交互调用返回 [NEED_PLATFORMS]。

两种确认方式：
  · 自动（默认）：本轮第一批先停下来给你看清单（--dry-run），确认后再运行
                  run.py，之后每批自动投，直到全部批次结束。
  · 每批确认    ：加 --confirm-each，每批抓完都停下来等你点头。

用法:
    python scripts/run.py --intake "我是20XX届，想在A城找XX开发，只会X语言"
    python scripts/run.py --platforms liepin --dry-run
    python scripts/run.py --platforms boss,liepin --plan
    python scripts/run.py --dry-run         # 预览：跑到第一批清单就停
    python scripts/run.py                   # 发送预览过的那批，然后自动边爬边投
    python scripts/run.py --confirm-each    # 发送待确认的那批，再抓下一批，停下等确认
    python scripts/run.py --drop 3,5        # 从待发送清单里去掉第 3、5 个，然后照常继续
    python scripts/run.py --skip-batch      # 这一批不发了，继续下一批
    python scripts/run.py --restart         # 丢掉进度，按当前画像重新开始一轮
    python scripts/run.py --skip-crawl      # 不抓新数据，用已有的全部数据筛一次并发送
    python scripts/run.py --max 10          # 每批最多发 10 个（默认 config.max_per_run）

退出码: 0 完成或已停在预览 / 10 一批清单已就绪，等你确认 / 3 需要重新登录
        / 4 触发熔断 / 1、2 其他错误（或缺少平台选择）
"""

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'core'))
import env  # noqa: E402

EXIT_BATCH_READY = 10
STOP_CODES = (2, 3, 4)


def run(script, *args):
    cmd = [sys.executable, os.path.join(HERE, script)] + list(args)
    shown = ' '.join(a if ' ' not in a else '"%s"' % a for a in args)
    print('\n$ python scripts/%s %s' % (script, shown), flush=True)
    return subprocess.call(cmd, cwd=env.ROOT)


# ==================== 平台选择与批次 ====================

def _is_interactive():
    try:
        return bool(sys.stdin) and sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def resolve_platforms(args, profile, state):
    """确定本轮投递平台，返回 (platforms, exit_code)。

    platforms 为 None 表示需要退出（exit_code=0 用户取消，exit_code=2 缺省或非法）。
    """
    raw_arg = getattr(args, 'platforms', None)
    if raw_arg:
        plats = env.parse_platforms(raw_arg)
        if not plats:
            print('[ERROR] 无法识别平台: %s（可选 boss / liepin / boss,liepin）' % raw_arg, flush=True)
            return None, 2
        return plats, 0

    prof_plats = env.parse_platforms((profile or {}).get('platforms'))
    if prof_plats:
        return prof_plats, 0

    # 画像未指定平台时，同一轮未完成且未 --restart 沿用已选平台，避免预览确认或中断续跑时反复追问
    if state is not None and not getattr(args, 'restart', False) and not state.get('done'):
        saved = env.parse_platforms(state.get('platforms'))
        if saved:
            return saved, 0

    if _is_interactive():
        env.hr('选择投递平台')
        print('  1. 仅 BOSS 直聘', flush=True)
        print('  2. 仅 猎聘', flush=True)
        print('  3. BOSS 直聘 + 猎聘', flush=True)
        print('  q. 退出', flush=True)
        while True:
            try:
                ans = input('\n请选择投递平台 [1/2/3]: ').strip()
            except KeyboardInterrupt:
                print('\n已取消。', flush=True)
                return None, 0
            except EOFError:
                # stdin 看着像终端、实际读不到输入（智能体用管道或 PTY 调用时很常见）。
                # 这种情况不能当成「用户主动取消」静默退 0，否则调用方拿不到任何信号。
                print('\n[提示] 当前没有可交互的输入，改用 --platforms 指定平台。', flush=True)
                break
            if ans.lower() in ('q', 'quit', 'exit'):
                return None, 0
            if not ans:
                print('  请输入 1 / 2 / 3（或 q 退出）。', flush=True)
                continue
            plats = env.parse_platforms(ans)
            if plats:
                return plats, 0
            print('  输入无效，请输入 1 / 2 / 3，或 boss / liepin / boss,liepin。', flush=True)

    print('[NEED_PLATFORMS] 还没指定本轮要投递的平台，请先选择后再运行：', flush=True)
    print('  · 仅 BOSS 直聘     : python scripts/run.py --platforms boss', flush=True)
    print('  · 仅 猎聘          : python scripts/run.py --platforms liepin', flush=True)
    print('  · BOSS 直聘 + 猎聘 : python scripts/run.py --platforms boss,liepin', flush=True)
    print('  或写入画像长期生效 : python scripts/intake.py --set platforms=boss,liepin', flush=True)
    return None, 2


def build_units(profile, cfg, platforms=None):
    """把画像拆成抓取批次。按平台 ×（公司或方向）× 城市拆分。"""
    plats = env.parse_platforms(platforms) if platforms is not None else (
        env.parse_platforms((profile or {}).get('platforms')) or ['boss']
    )
    cities = list(profile.get('cities') or []) or list(env.CITY_FALLBACK)
    companies = [c.strip() for c in (cfg.get('companies') or []) if str(c).strip()]
    units = []
    for plat in plats:
        if companies:
            for co in companies:
                for city in cities:
                    units.append({
                        'platform': plat, 'kind': 'company',
                        'label': co, 'terms': [co], 'city': city,
                    })
        else:
            for label, queries in env.search_units(profile):
                for city in cities:
                    units.append({
                        'platform': plat, 'kind': 'keyword',
                        'label': label, 'terms': queries, 'city': city,
                    })
    return units


def load_state():
    try:
        with open(env.PIPELINE_PATH, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_state(state):
    with open(env.PIPELINE_PATH, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def new_state(units, platforms=None):
    plats = list(platforms) if platforms is not None else [
        p for p in env.PLATFORMS if any(u.get('platform', 'boss') == p for u in units)
    ]
    return {
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'platforms': plats,
        'units': units,
        'next': 0,
        'pending': None,
        'previewed': False,
        'done': False,
    }


def unit_name(u):
    ptag = env.platform_short(u.get('platform', 'boss'))
    return '[%s] %s · %s' % (ptag, u['label'], u['city'])


def sent_since(ts):
    """本轮（ts 之后）真正发出去的招呼数。"""
    n = 0
    if os.path.isfile(env.LOG_PATH):
        with open(env.LOG_PATH, encoding='utf-8') as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                if r.get('status') == 'sent' and (r.get('ts') or '') >= ts:
                    n += 1
    return n


def print_plan(state):
    units = state['units']
    plats = state.get('platforms') or ['boss']
    plat_desc = ' + '.join(env.platform_label(p) for p in plats)
    env.hr('本轮计划：%d 批（%s）' % (len(units), plat_desc))
    for i, u in enumerate(units):
        mark = '✓' if i < state['next'] else ('…' if state.get('pending') and state['pending']['index'] == i else ' ')
        ptag = env.platform_short(u.get('platform', 'boss'))
        kind = '公司' if u['kind'] == 'company' else '方向'
        print('  %s %2d. [%-4s] %s %-14s %-4s 搜: %s'
              % (mark, i + 1, ptag, kind, u['label'][:14], u['city'], ' / '.join(u['terms'])), flush=True)


def print_jobs(jobs):
    for i, j in enumerate(jobs, 1):
        ptag = env.platform_short(j.get('platform', 'boss'))
        print('%2d [%s·%s] %-12s %-5s %-36s %s'
              % (i, ptag, j.get('kind', ''), (j.get('company') or '')[:12], (j.get('city') or '')[:4],
                 (j.get('title') or '')[:34], (j.get('salary') or '')[:11]), flush=True)


def _remaining_platforms(state):
    """收集待发批次与剩余批次涉及的平台列表（保序）。"""
    units = state['units']
    seen = set()
    if state.get('pending'):
        idx = state['pending']['index']
        if 0 <= idx < len(units):
            seen.add(units[idx].get('platform', 'boss'))
    for u in units[state['next']:]:
        seen.add(u.get('platform', 'boss'))
    return [p for p in env.PLATFORMS if p in seen] or list(state.get('platforms') or ['boss'])


# ==================== 单批动作 ====================

def crawl_unit(u):
    args = ['--platform', u.get('platform', 'boss'), '--cities', u['city']]
    if u['kind'] == 'company':
        args += ['--companies', ','.join(u['terms'])]
    else:
        args += ['--keywords', ','.join(u['terms'])]
    return run('crawl.py', *args)


def select_unit(u=None):
    args = ['--platform', u.get('platform', 'boss')] if u else []
    code = run('shortlist.py', *args)
    if code != 0:
        return code, []
    try:
        with open(env.CAND_PATH, encoding='utf-8') as f:
            return 0, json.load(f)
    except Exception:
        return 0, []


def greet_pending(state, max_n):
    """发送待确认的那一批。熔断/登录失效/异常时保留这批，下次从这里接着发。"""
    pending = state['pending']
    jobs = pending['jobs']
    with open(env.CAND_PATH, 'w', encoding='utf-8') as f:
        json.dump(jobs, f, ensure_ascii=False, indent=1)
    idx = pending['index']
    units = state['units']
    plat = units[idx].get('platform', 'boss') if 0 <= idx < len(units) else 'auto'
    args = ['--platform', plat]
    if max_n:
        args += ['--max', str(max_n)]
    code = run('greet.py', *args)
    if code in STOP_CODES:
        return code
    cap = max_n or env.load_config().get('max_per_run') or 0
    if cap and len(jobs) > cap:
        print('[提示] 这一批有 %d 个，超出单批上限 %d；剩下的会在下一轮重新进入清单。'
              % (len(jobs), cap), flush=True)
    state['pending'] = None
    return 0


# ==================== 主流程 ====================

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--intake', metavar='原话', help='把求职者的自然语言描述交给需求采集，然后继续流程')
    ap.add_argument('--platforms', '--platform', dest='platforms',
                    help='选择投递平台：boss / liepin / boss,liepin（也支持中文名）')
    ap.add_argument('--plan', action='store_true', help='只打印分批计划')
    ap.add_argument('--dry-run', action='store_true', help='预览：跑到第一批清单就停，不发送')
    ap.add_argument('--confirm-each', action='store_true', help='每批抓完都停下来等确认')
    ap.add_argument('--yes', action='store_true', help='跳过本轮第一批的预览，直接自动投')
    ap.add_argument('--drop', help='从待发送清单里去掉这些序号，如 3,5')
    ap.add_argument('--skip-batch', action='store_true', help='放弃当前待发送的这批')
    ap.add_argument('--restart', action='store_true', help='丢掉进度，重新开始一轮')
    ap.add_argument('--skip-login', action='store_true')
    ap.add_argument('--skip-crawl', action='store_true', help='不抓新数据，用已有的全部数据筛一次并发送')
    ap.add_argument('--max', type=int, help='每批最多发几个')
    args = ap.parse_args()

    # 第一步永远是「知道自己要什么」：没有画像就不往下走
    if args.intake:
        code = run('intake.py', '--text', args.intake)
        if code != 0:
            return code
    profile = env.load_profile()
    if profile is None:
        env.hr('还没有求职画像')
        print('先跑一次需求采集，用一句大白话说明你要找什么工作：', flush=True)
        print('  python scripts/run.py --intake "我是20XX届，想在A城找XX开发，只会X语言"', flush=True)
        print('\n不确定怎么说？看引导和示例：', flush=True)
        print('  python scripts/intake.py', flush=True)
        return 1
    cfg = env.load_config()
    state = load_state()

    platforms, pcode = resolve_platforms(args, profile, None if args.skip_crawl else state)
    if platforms is None:
        return pcode

    # ---- 离线模式：只用已有数据筛一次 ----
    if args.skip_crawl:
        sel_plat = platforms[0] if len(platforms) == 1 else 'all'
        code = run('shortlist.py', '--all', '--platform', sel_plat)
        if code != 0 or args.dry_run:
            if args.dry_run:
                print('\n[PREVIEW] 已停在筛选结果，未发送。', flush=True)
            return code
        if not args.skip_login:
            code = run('login.py', '--platforms', ','.join(platforms))
            if code != 0:
                print('\n[STOP] 登录未完成。先跑 python scripts/login.py --platforms %s 扫码。'
                      % ','.join(platforms), flush=True)
                return 3
        greet_args = ['--platform', 'auto' if len(platforms) > 1 else platforms[0]]
        if args.max:
            greet_args += ['--max', str(args.max)]
        return run('greet.py', *greet_args)

    units = build_units(profile, cfg, platforms=platforms)
    if not units:
        print('[ERROR] 画像里没有方向，config 里也没有公司，不知道该抓什么。', flush=True)
        print('  python scripts/intake.py --set directions=AI产品经理,会计', flush=True)
        return 2

    if (args.restart or state is None or state.get('done')
            or state.get('units') != units or state.get('platforms') != platforms):
        if state is not None and not args.restart and not state.get('done'):
            print('[提示] 画像、公司列表或平台变了，按新的条件重新开始一轮。', flush=True)
        state = new_state(units, platforms=platforms)
        save_state(state)

    if args.plan:
        print_plan(state)
        return 0

    if args.skip_batch and state.get('pending'):
        print('[OK] 已放弃第 %d 批（%s）' % (state['pending']['index'] + 1,
                                        unit_name(units[state['pending']['index']])), flush=True)
        state['pending'] = None
        save_state(state)

    if args.drop and state.get('pending'):
        drop = {int(x) for x in args.drop.replace('，', ',').split(',') if x.strip().isdigit()}
        jobs = state['pending']['jobs']
        state['pending']['jobs'] = [j for i, j in enumerate(jobs, 1) if i not in drop]
        save_state(state)
        print('[OK] 已从待发送清单去掉 %d 个，剩 %d 个' % (
            len(jobs) - len(state['pending']['jobs']), len(state['pending']['jobs'])), flush=True)

    # 自动模式下，本轮第一批必须先预览一次（除非显式 --yes，视为本轮已确认）
    if args.yes and not state.get('previewed'):
        state['previewed'] = True
        save_state(state)
    preview = args.dry_run or (not args.confirm_each and not state.get('previewed'))
    if preview and not args.dry_run:
        print('[提示] 这是本轮第一次运行，先把第一批清单给你看；确认后再运行 run.py 自动继续。', flush=True)

    print_plan(state)

    if not args.skip_login:
        need_plats = _remaining_platforms(state)
        code = run('login.py', '--platforms', ','.join(need_plats))
        if code != 0:
            print('\n[STOP] 登录未完成，流程中止。先跑 python scripts/login.py --platforms %s 扫码。'
                  % ','.join(need_plats), flush=True)
            return 3

    max_n = args.max

    # ---- 1) 先处理待发送的那批 ----
    if state.get('pending'):
        idx = state['pending']['index']
        pending_plat = units[idx].get('platform', 'boss') if 0 <= idx < len(units) else None
        if preview:
            env.hr('第 %d 批待发送清单：%s' % (idx + 1, unit_name(units[idx])))
            print_jobs(state['pending']['jobs'])
            state['previewed'] = True
            save_state(state)
            print('\n[PREVIEW] 清单如上，还没发送。确认后运行 python scripts/run.py 继续。', flush=True)
            return 0
        env.hr('发送第 %d 批：%s（%d 个）' % (idx + 1, unit_name(units[idx]), len(state['pending']['jobs'])))
        code = greet_pending(state, max_n)
        save_state(state)
        if code in STOP_CODES:
            return report_stop(code, pending_plat)

    # ---- 2) 边爬边投 ----
    while state['next'] < len(units):
        i = state['next']
        u = units[i]
        plat = u.get('platform', 'boss')
        env.hr('第 %d/%d 批：%s' % (i + 1, len(units), unit_name(u)))

        code = crawl_unit(u)
        if code == 3:
            save_state(state)
            return report_stop(3, plat)
        if code == 4:
            save_state(state)
            return report_stop(4, plat)
        state['next'] = i + 1
        if code != 0:
            print('[WARN] 这一批抓取失败（退出码 %s），跳过，继续下一批。' % code, flush=True)
            save_state(state)
            continue

        code, jobs = select_unit(u)
        if code != 0 or not jobs:
            print('[INFO] 这一批没有可投的岗位，继续下一批。', flush=True)
            save_state(state)
            continue

        state['pending'] = {'index': i, 'jobs': jobs}
        save_state(state)

        if preview:
            state['previewed'] = True
            save_state(state)
            print('\n[PREVIEW] 第 %d 批清单如上，还没发送。' % (i + 1), flush=True)
            print('  确认后运行 python scripts/run.py，会先发这一批，再自动边爬边投后面的 %d 批。'
                  % (len(units) - i - 1), flush=True)
            print('  想去掉某几个：python scripts/run.py --drop 3,5', flush=True)
            return 0
        if args.confirm_each:
            print('\n[BATCH_READY] 第 %d 批清单如上，等你确认。' % (i + 1), flush=True)
            print('  确认发送并抓下一批：python scripts/run.py --confirm-each', flush=True)
            print('  去掉某几个再发    ：python scripts/run.py --confirm-each --drop 3,5', flush=True)
            print('  这一批不发        ：python scripts/run.py --confirm-each --skip-batch', flush=True)
            return EXIT_BATCH_READY

        code = greet_pending(state, max_n)
        save_state(state)
        if code in STOP_CODES:
            return report_stop(code, plat)

    state['done'] = True
    save_state(state)
    env.hr('本轮完成')
    print('共 %d 批，本轮发出 %d 个招呼。日志: %s' % (len(units), sent_since(state['created']), env.LOG_PATH), flush=True)
    print('再运行 run.py 会开始新的一轮（已投过的会自动跳过）。', flush=True)
    return 0


def report_stop(code, platform=None):
    pname = env.platform_label(platform) if platform else '目标平台'
    if code == 4:
        print('\n[STOP] %s 开始拦截（验证码/限流/额度用尽），已停止。' % pname, flush=True)
        print('  进度已保存，过一段时间再运行 run.py 会从这一批接着发。', flush=True)
    elif code == 3:
        print('\n[STOP] %s 需要重新登录。扫码后再运行 run.py，会从这一批接着来。' % pname, flush=True)
        if platform:
            print('  python scripts/login.py --platform %s' % platform, flush=True)
        else:
            print('  python scripts/login.py', flush=True)
    else:
        print('\n[STOP] 出现异常（退出码 %s），进度已保存。' % code, flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
