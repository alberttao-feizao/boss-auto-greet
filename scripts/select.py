#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""按 profile.json 的求职诉求，从已抓到的 CSV 里挑出可投岗位。

筛选维度全部来自 profile.json：
  城市 / 方向（自动展开成 BOSS 上的真实叫法）/ 岗位类型（校招·实习·社招）
  / 实习日薪下限 / 正式岗月薪下限 / 排除公司 / 排除关键词 / 排除猎头代招
  以及「已经投过的」自动跳过。

产出 assets/candidates.json，供 greet.py 消费。

用法:
    python scripts/select.py
    python scripts/select.py --limit 10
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

CAND_PATH = os.path.join(env.ASSETS, 'candidates.json')
LOG_PATH = os.path.join(env.ASSETS, 'greet_log.jsonl')


def salary_low(text):
    """取薪资区间下限：'20-40K·15薪'→20000，'350-450元/天'→350，'面议'→0。"""
    s = text or ''
    m = re.search(r'(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*[kK]', s) or \
        re.search(r'(\d+(?:\.\d+)?)\s*[kK]', s)
    if m:
        return float(m.group(1)) * 1000
    m = re.search(r'(\d+)\s*-\s*(\d+)\s*元', s)
    if m:
        return float(m.group(1))
    m = re.search(r'(\d+)\s*元', s)
    return float(m.group(1)) if m else 0


def _kw_pattern(keywords):
    """构造标题匹配正则：纯英文关键词加词边界，避免 AI 命中 Trainee/AIDD。"""
    parts = []
    for k in keywords:
        if re.fullmatch(r'[A-Za-z0-9+#.]+', k):
            parts.append(r'(?<![A-Za-z0-9])' + re.escape(k) + r'(?![A-Za-z0-9])')
        else:
            parts.append(re.escape(k))
    return re.compile('|'.join(parts), re.I)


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


def load_sent():
    sent = set()
    if os.path.isfile(LOG_PATH):
        for ln in open(LOG_PATH, encoding='utf-8'):
            try:
                sent.add(json.loads(ln).get('url'))
            except Exception:
                continue
    return sent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, help='只输出前 N 条')
    args = ap.parse_args()

    profile = env.require_profile()
    if profile is None:
        return 1
    cfg = env.load_config()

    rows = load_rows()
    if not rows:
        print('[ERROR] assets/post_data 下没有 CSV，先跑 scripts/crawl.py', flush=True)
        return 1

    sent = load_sent()
    cities = set(profile['cities'] or [])
    include_kw = env.expand_directions(profile['directions'])
    inc = _kw_pattern(include_kw) if include_kw else None
    excl_kw = list(cfg.get('title_exclude_extra') or []) + list(profile.get('exclude_keywords') or [])
    # 方向自带的关键词不该被排除词误伤：用户说要算法岗时，「算法」就不再是排除项
    inc_set = {k.lower() for k in include_kw}
    excl_kw = [k for k in excl_kw if k.lower() not in inc_set]
    exc = re.compile('|'.join(re.escape(k) for k in excl_kw), re.I) if excl_kw else None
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
        if cities and city not in cities:
            continue
        if inc and not inc.search(title):
            continue
        if exc and exc.search(title):
            continue
        # 学历门槛：只留白名单内的要求（空学历按「学历不限」处理）
        deg = (r.get('学历') or '').strip() or '学历不限'
        if degree_allow and deg not in degree_allow:
            continue
        if no_phd and re.search(r'博士|硕博', title):
            continue
        if any(c and c in company for c in ex_companies):
            continue
        if profile.get('exclude_headhunter') and (r.get('代招') or '').strip() == '是':
            continue

        is_intern = ('实习' in title) or ('元/天' in sal)
        is_campus = (exp == '在校/应届')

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
    print('原始岗位 %d ｜ 已投过 %d ｜ 本次可投 %d' % (len(rows), len(sent), len(out)), flush=True)
    print('条件: 城市=%s ｜ 类型=%s ｜ 方向=%s ｜ 实习≥%s元/天'
          % ('/'.join(profile['cities']) or '不限',
             '+'.join(sorted(want)),
             '/'.join(profile['directions']) or '不限',
             profile['intern_min_daily'] or '不限'), flush=True)
    print('', flush=True)

    if not out:
        print('没有符合条件的岗位。常见原因：', flush=True)
        print('  · 目标城市里没有这个方向的岗位 → 换城市或加方向', flush=True)
        print('  · 已经全投过了（日志里都有记录） → 换公司或换城市', flush=True)
        print('  · 条件太窄 → 放宽实习日薪/方向关键词', flush=True)
        return 0

    for i, j in enumerate(out, 1):
        print('%2d [%s] %-12s %-5s %-38s %s'
              % (i, j['kind'], (j['company'] or '')[:12], (j['city'] or '')[:4],
                 j['title'][:36], (j['salary'] or '')[:11]), flush=True)
    print('', flush=True)
    print('已写入 %s' % CAND_PATH, flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
