#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""按 profile.json 的求职诉求，从已抓到的 CSV 里挑出可投岗位。

筛选维度全部来自 profile.json：
  城市 / 方向（按岗位词库展开成标题规则）/ 岗位类型（校招·实习·社招）
  / 实习日薪下限 / 正式岗月薪下限 / 学历 / 排除公司 / 排除关键词 / 排除猎头代招
  以及「已经投过的」自动跳过。

范围：默认只看最近一次抓取实际看到的岗位（assets/last_crawl.json），
这些岗位刚刚还在线；加 --all 才会把 post_data 里的历史数据一起筛。

产出 assets/candidates.json，供 greet.py 消费。

用法:
    python scripts/shortlist.py
    python scripts/shortlist.py --limit 10
    python scripts/shortlist.py --all       # 连同历史抓取的数据一起筛
"""

import argparse
import csv
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402
from role_library import compile_terms, norm  # noqa: E402

CAND_PATH = env.CAND_PATH


def salary_low(text):
    """取薪资区间下限（元/月或元/天）：'20-40K·15薪'→20000，'24-36万'→20000，'350-450元/天'→350，'面议'→0。"""
    s = text or ''
    m = re.search(r'(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*[kK]', s) or \
        re.search(r'(\d+(?:\.\d+)?)\s*[kK]', s)
    if m:
        return float(m.group(1)) * 1000
    m = re.search(r'(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*[万wW]', s) or \
        re.search(r'(\d+(?:\.\d+)?)\s*[万wW]', s)
    if m:
        return float(m.group(1)) * 10000 / 12
    m = re.search(r'(\d+)\s*-\s*(\d+)\s*元', s)
    if m:
        return float(m.group(1))
    m = re.search(r'(\d+)\s*元', s)
    return float(m.group(1)) if m else 0


def normalize_degree(deg):
    """统一不同平台的学历写法，如「统招本科」「本科及以上」→「本科」。"""
    s = (deg or '').strip()
    if not s:
        return '学历不限'
    if '统招本科' in s:
        return '本科'
    for std in ('博士', '硕士', '本科', '大专', '中专/中技', '高中', '初中及以下', '学历不限'):
        if std in s:
            return std
    if '中专' in s:
        return '中专/中技'
    return s


def load_rows():
    rows = []
    for p in sorted(glob.glob(os.path.join(env.POST_DATA, '**', '*.csv'), recursive=True)):
        try:
            with open(p, encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f):
                    r['_src'] = os.path.basename(p)
                    rows.append(r)
        except Exception as exc:
            print('[WARN] 读不了 %s: %s' % (os.path.basename(p), exc), flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--platform', choices=['all', 'boss', 'liepin'], default='all',
                    help='只筛选指定平台：all / boss / liepin（默认 all）')
    ap.add_argument('--limit', type=int, help='只输出前 N 条')
    ap.add_argument('--all', action='store_true', help='连同历史抓取的数据一起筛')
    args = ap.parse_args()

    profile = env.require_profile()
    if profile is None:
        return 1
    cfg = env.load_config()

    rows = load_rows()
    if not rows:
        print('[ERROR] assets/post_data 下没有 CSV，先跑 scripts/crawl.py', flush=True)
        return 1

    scope_note = '全部历史数据'
    if not args.all:
        last = env.load_last_crawl()
        if last is not None:
            live = set(last.get('links') or [])
            rows = [r for r in rows if (r.get('link') or '').strip() in live]
            scope_note = '最近一次抓取（%s，%s）' % (
                last.get('time', '?'), '、'.join(last.get('units') or []) or '—')
        else:
            print('[提示] 还没有抓取记录，本次按全部历史数据筛选', flush=True)

    sent = env.settled_links()
    cities = set(profile['cities'] or [])
    specs = env.direction_specs(profile)

    # 排除词：画像 + 配置。方向自己要求的词不参与排除 —— 要算法岗时「算法」就不是排除项
    own_terms = {norm(t) for sp in specs for g in sp['require'] for t in g}
    excl_kw = list(cfg.get('title_exclude_extra') or []) + list(profile.get('exclude_keywords') or [])
    excl_kw = [k for k in excl_kw if norm(k) not in own_terms]
    exc = compile_terms(excl_kw)
    ex_companies = set(profile.get('exclude_companies') or [])

    # job_types 为空 = 不限制，不能当成空集合（否则一个岗位都进不来）
    want = set(env.effective_job_types(profile))
    degree_allow = set(profile.get('degree_allow') or [])
    no_phd = ('博士' not in degree_allow) and bool(degree_allow)
    min_daily = profile['intern_min_daily'] or 0
    salary_floor = profile.get('salary_floor') or 0

    out, seen = [], set()
    for r in rows:
        title = (r.get('职位') or '').strip()
        exp = (r.get('经验') or '').strip()
        sal = (r.get('薪资') or '').strip()
        city = (r.get('城市') or '').strip()
        url = (r.get('link') or '').strip()
        company = (r.get('公司') or '').strip()

        if not title or not url:
            continue
        plat = env.infer_platform(url)
        if args.platform != 'all' and plat != args.platform:
            continue
        if cities and city not in cities:
            continue
        if not env.title_matches(specs, title):
            continue
        # 「外包」「人力」这类词常常只写在公司名里，所以标题和公司名都看
        if exc and (exc.search(title) or exc.search(company)):
            continue
        # 学历门槛：只留白名单内的要求（空学历按「学历不限」处理）
        deg = normalize_degree(r.get('学历'))
        if degree_allow and deg not in degree_allow:
            continue
        if no_phd and re.search(r'博士|硕博', title):
            continue
        if any(c and c in company for c in ex_companies):
            continue
        if profile.get('exclude_headhunter') and (r.get('代招') or '').strip() == '是':
            continue

        is_intern = ('实习' in title) or ('元/天' in sal) or ('实习' in exp)
        is_campus = (exp == '在校/应届') or ('应届' in exp) or ('在校' in exp)

        if is_intern:
            kind = 'intern'
            if 'intern' not in want:
                continue
            if salary_low(sal) < min_daily:
                continue
        elif is_campus:
            kind = 'campus'
            if 'campus' not in want:
                continue
        else:
            kind = 'social'
            if 'social' not in want:
                continue
            if salary_floor and salary_low(sal) and salary_low(sal) < salary_floor:
                continue

        if url in seen or url in sent:
            continue
        seen.add(url)

        out.append({
            'platform': plat,
            'company': company, 'title': title, 'city': city,
            'salary': sal, 'exp': exp,
            'kind': {'campus': '校招', 'intern': '实习', 'social': '社招'}[kind],
            'url': url,
        })

    order = {'校招': 0, '实习': 1, '社招': 2}
    out.sort(key=lambda j: (order.get(j['kind'], 9), j['company'] or ''))

    if args.limit:
        out = out[:args.limit]

    with open(CAND_PATH, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    env.hr('筛选结果')
    print('范围: %s' % scope_note, flush=True)
    print('候选岗位 %d ｜ 历史已投 %d ｜ 本次可投 %d' % (len(rows), len(sent), len(out)), flush=True)
    print('条件: 城市=%s ｜ 类型=%s ｜ 方向=%s ｜ 实习≥%s元/天'
          % ('/'.join(profile['cities']) or '不限',
             '+'.join(sorted(want)),
             '/'.join(profile['directions']) or '不限',
             profile['intern_min_daily'] or '不限'), flush=True)
    print('', flush=True)

    if not out:
        print('这一轮没有符合条件的岗位。常见原因：', flush=True)
        print('  · 目标城市里这个方向的岗位不多 → 换城市或加方向', flush=True)
        print('  · 都已经投过了（日志里都有记录） → 换公司或换城市', flush=True)
        print('  · 条件偏窄 → 放宽实习日薪，或看看 intake.py --show 里的标题规则', flush=True)
        return 0

    for i, j in enumerate(out, 1):
        ptag = env.platform_short(j.get('platform', 'boss'))
        print('%2d [%s·%s] %-12s %-5s %-36s %s'
              % (i, ptag, j['kind'], (j['company'] or '')[:12], (j['city'] or '')[:4],
                 j['title'][:34], (j['salary'] or '')[:11]), flush=True)
    print('', flush=True)
    print('已写入 %s' % CAND_PATH, flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
