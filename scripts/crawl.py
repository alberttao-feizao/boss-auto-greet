#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""按画像和配置抓岗位，落盘到 assets/post_data/company/ 或 custom/。

两种模式（自动选择）：
  · companies 非空 → 公司定向：把这些公司在目标城市的在招岗全抓下来
  · 否则           → 关键词搜索，搜索词来自岗位词库（core/roles.json），
                     例如方向「AI产品经理」搜「AI产品」

画像只要校招/实习时，会自动带上 BOSS 的经验或工作类型筛选，少抓不相关的岗位。
本轮实际看到的岗位链接写进 assets/last_crawl.json，筛选默认只用这一批。

用法:
    python scripts/crawl.py               # 按画像抓
    python scripts/crawl.py --companies 公司A,公司B --cities A城
    python scripts/crawl.py --keywords "AI产品,数据产品"
退出码: 0 完成 / 2 参数或数据错误 / 3 需要重新登录
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402


def build_argv(cfg, companies, keywords, cities, count, detail, degrees=None, extra=None):
    if companies:
        mode, terms = 'company', companies
    elif keywords:
        mode, terms = 'custom', keywords
    else:
        return None

    argv = ['crawl', '-m', mode,
            '-p', ','.join(terms),
            '-c', ','.join(cities),
            '-n', str(count),
            '-y']
    if detail:
        argv.append('-d')
    if degrees:
        argv += ['-deg', ','.join(degrees)]
    for flag, vals in (extra or {}).items():
        if vals:
            argv += [flag, ','.join(vals)]
    return argv, mode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--platform', default='boss', help='抓岗平台：boss / liepin（默认 boss）')
    ap.add_argument('--companies', help='逗号分隔，覆盖配置')
    ap.add_argument('--keywords', help='逗号分隔，覆盖配置')
    ap.add_argument('--cities', help='逗号分隔，覆盖配置')
    ap.add_argument('--count', type=int, help='每个公司每城最多抓多少')
    ap.add_argument('--detail', action='store_true', help='同时抓 JD 详情（慢很多）')
    ap.add_argument('--degree', help='学历筛选，如 "本科,硕士"。默认取画像里的 degree_allow')
    ap.add_argument('--experience', help='经验筛选，如 "在校生,应届生"（=校招）')
    ap.add_argument('--job-type', help='工作类型：全职 / 实习 / 兼职')
    ap.add_argument('--salary', help='薪资区间，如 "20-50K"')
    ap.add_argument('--scale', help='公司规模，如 "1000-9999人"')
    args = ap.parse_args()

    profile = env.require_profile()
    if profile is None:
        return 1
    cfg = env.load_config()

    companies = (args.companies.split(',') if args.companies else cfg['companies']) or []
    # 搜索词默认由岗位词库展开画像里的方向，例如 AI产品经理 → AI产品
    keywords = (args.keywords.split(',') if args.keywords else env.all_queries(profile))
    cities = (args.cities.split(',') if args.cities else profile.get('cities')) or []
    if args.degree:
        degrees = [d.strip() for d in args.degree.split(',') if d.strip()]
    else:
        # 画像里的学历白名单直接变成搜索条件，在源头过滤掉基层岗位
        degrees = [d for d in (profile.get('degree_allow') or []) if d != '学历不限']
    count = args.count or cfg['max_per_company_city']
    detail = args.detail or cfg['detail']

    companies = [c.strip() for c in companies if c and c.strip()]
    keywords = [k.strip() for k in keywords if k and k.strip()]
    cities = [c.strip() for c in cities if c and c.strip()]

    if not cities:
        cities = list(env.CITY_FALLBACK)
        print('[提示] 没设置城市，按主要城市逐个跑：%s' % '、'.join(cities), flush=True)
        print('       想收窄: python scripts/intake.py --set cities=A城,B城', flush=True)

    plats = env.parse_platforms(args.platform)
    if len(plats) != 1:
        print('[ERROR] crawl.py 每次只抓单个平台（可选 boss 或 liepin），收到: %s' % args.platform, flush=True)
        return 2
    platform = plats[0]

    extra = {}
    auto_note = ''
    manual_exp_or_type = bool(args.experience or args.job_type)
    eff_job_types = env.effective_job_types(profile)
    if not manual_exp_or_type:
        if platform == 'boss':
            # BOSS 规则：只要校招 → 在校生/应届生；只要实习 → 实习
            auto = env.crawl_filters(profile)
            if auto.get('experience'):
                args.experience = ','.join(auto['experience'])
            if auto.get('job_type'):
                args.job_type = ','.join(auto['job_type'])
            if auto:
                auto_note = '（按身份自动带上）'
        elif set(eff_job_types) == {'campus'}:
            auto_note = '（按身份自动带上 workYearCode=1 应届生）'
        elif set(eff_job_types) == {'intern'}:
            auto_note = '（按身份自动带上 workYearCode=2 实习生）'
        elif set(eff_job_types) == {'campus', 'intern'}:
            auto_note = '（按身份自动拆成 workYearCode=1 应届生 + workYearCode=2 实习生两轮抓取）'
    if args.experience:
        extra['-e'] = [x.strip() for x in args.experience.split(',') if x.strip()]
    if args.job_type:
        extra['-j'] = [x.strip() for x in args.job_type.split(',') if x.strip()]
    if args.salary:
        extra['-s'] = [x.strip() for x in args.salary.split(',') if x.strip()]
    if args.scale:
        extra['--scale'] = [x.strip() for x in args.scale.split(',') if x.strip()]

    built = build_argv(cfg, companies, keywords, cities, count, detail, degrees, extra)
    if not built:
        print('[ERROR] 既没有指定公司，也没有岗位方向，无法抓取。', flush=True)
        print('  两条路任选一条：', flush=True)
        print('    1) 给方向（推荐）: python scripts/intake.py --set directions=AI产品经理,会计', flush=True)
        print('    2) 指定公司      : python scripts/crawl.py --companies "公司A,公司B"', flush=True)
        return 2
    argv, mode = built
    argv += ['--manifest', env.LAST_CRAWL_PATH]

    env.hr('开始抓岗位')
    print('平台  : %s' % env.platform_label(platform), flush=True)
    print('模式  : %s' % ('公司定向' if mode == 'company' else '关键词搜索'), flush=True)
    print('目标  : %s' % ','.join(companies or keywords), flush=True)
    print('城市  : %s' % ','.join(cities), flush=True)
    print('上限  : 每项每城 %d 条' % count, flush=True)
    print('详情  : %s' % ('是' if detail else '否'), flush=True)
    print('学历  : %s' % ('/'.join(degrees) if degrees else '不限'), flush=True)
    if extra or auto_note:
        extra_str = ' '.join('%s=%s' % (k, '/'.join(v)) for k, v in extra.items())
        print('附加  : %s%s' % (extra_str, auto_note), flush=True)
    print('预计  : 约 %d 分钟' % max(2, len(cities) * len(companies or keywords) // 3), flush=True)

    if platform == 'liepin':
        from liepin_crawler import crawl_cli as liepin_crawl_cli
        terms = companies if mode == 'company' else keywords
        code = liepin_crawl_cli(
            mode=mode,
            terms=terms,
            cities=cities,
            count_limit=count,
            with_detail=detail,
            degrees=degrees,
            extra=extra,
            exclude_headhunter=bool(profile.get('exclude_headhunter')),
            manifest=env.LAST_CRAWL_PATH,
            job_types=None if manual_exp_or_type else eff_job_types,
        )
        print('[DONE] 抓取结束，退出码 %s' % code, flush=True)
        return code

    sys.argv = argv
    from boss_crawler import main as crawl_main

    try:
        code = crawl_main()
    except SystemExit as exc:
        code = exc.code
    code = code if isinstance(code, int) else 0
    print('[DONE] 抓取结束，退出码 %s' % code, flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())