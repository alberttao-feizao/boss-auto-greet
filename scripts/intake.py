#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""需求采集：把求职者的自然语言，落成 profile.json。

本技能出厂时不带任何默认筛选，所有条件都来自这里。

  python scripts/intake.py                       # 首次：给出问卷和示例
  python scripts/intake.py --text "你的原话"        # 从原话采集
  python scripts/intake.py --set cities=北京,杭州    # 逐项补/改
  python scripts/intake.py --show                # 看当前条件
  python scripts/intake.py --reset               # 清空重来

规则解析：能识别的落盘，识别不了的列出来让人补。
岗位方向交给内置岗位词库（core/roles.json）识别，
例如「AI 产品经理」会被识别成方向「AI产品经理」，搜索时用「AI产品」。
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402
from role_library import library  # noqa: E402

LANG_ALIAS = {
    'python': 'Python', 'java': 'Java', 'golang': 'Go', 'go': 'Go',
    'c++': 'C++', 'cpp': 'C++', 'c#': 'C#', 'javascript': 'JavaScript',
    'js': 'JavaScript', 'typescript': 'TypeScript', 'ts': 'TypeScript',
    'rust': 'Rust', 'php': 'PHP', 'scala': 'Scala', 'kotlin': 'Kotlin',
}

ANY_HINT = re.compile(r'都可以|都行|不限|无所谓|没要求|随便|看你|all')

GUIDE = """
第一次使用，先花一分钟把你的求职条件说清楚。
一句话说完最好，没要求的部分直接说「都可以」。

请告诉我这几件事（有多少说多少，没说的一律不限制）：

  1. 身份   校招 / 社招 / 实习？哪一届毕业？
  2. 城市   想在哪些城市？不挑就说「都可以」
  3. 方向   想做什么岗位？（产品经理 / AI应用开发 / 后端开发 / 会计 / 运营 / 数据分析…）
           可以带上细分方向，比如「AI产品经理」「新媒体运营」「税务会计」
  4. 技术栈 会哪些语言？（决定哪些岗位会被跳过；不限就说「都可以」）
  5. 底线   实习日薪多少以上、正式岗月薪多少以上、不投哪些公司或类型？
  6. 平台   想在哪些平台投递？（BOSS 直聘 / 猎聘，可多选；也可执行时再选）

三个例子，把「A 城 / B 城 / X 语言」换成你自己的就行：

  「我是 20XX 届，校招为主，想在 A 城和 B 城找工作，方向是 XX 开发，只会 X 语言」
  「N 年经验走社招，只看 C 城，X 语言后端，月薪 XX K 以上，不要猎头代招的」
  「都可以，先看看有什么」

把这句话原样交给我：

    python scripts/intake.py --text "你的原话"
"""


def parse_text(text):
    """规则解析自然语言，返回 (profile 片段, 未识别项列表)。"""
    t = (text or '').strip()
    # 先剔除「不要X / 排除X」这类短语：否则「排除日常实习」会让身份被判成实习
    t_clean = re.sub(r'(?:不投|不要|不看|排除|去掉|除了)\s*[^\s，。；、,;]{2,10}', ' ', t)
    low = t_clean.lower()
    got = {}
    unknown = []
    says_any = bool(ANY_HINT.search(t))

    # ── 身份与届别
    m = re.search(r'(\d{2})\s*届', t) or re.search(r'(20\d{2})\s*届', t)
    if m:
        y = m.group(1)
        got['graduation'] = y if len(y) == 4 else ('20' + y)

    has_campus = bool(re.search(r'校招|应届|在校|秋招|春招|毕业生|统招', t))
    has_social = bool(re.search(r'社招|在职|跳槽|工作经验|\d+\s*年经验', t))
    has_intern = bool(re.search(r'实习', t))

    if has_social and not has_campus:
        got['status'] = 'social'
    elif has_campus:
        got['status'] = 'campus'
    elif has_intern and not has_campus:
        got['status'] = 'intern'
    elif not says_any:
        unknown.append('身份：没说校招还是社招')

    types = []
    if has_campus:
        types.append('campus')
    if has_intern:
        types.append('intern')
    if has_social and not has_campus:
        types = ['social']
    if types:
        got['job_types'] = types

    # ── 地域
    cities = [c for c in env.CITY_LIST if c in t]
    if cities:
        got['cities'] = cities
    elif says_any:
        got['cities'] = list(env.CITY_FALLBACK)
        print('[提示] 你说不挑城市，但 BOSS 搜索必须带城市，'
              '已按主要城市逐个跑：%s' % '、'.join(env.CITY_FALLBACK), flush=True)
        print('       想收窄就用 --set cities=A城,B城', flush=True)
    else:
        unknown.append('城市：没说在哪些城市找')

    # ── 语言
    langs = []
    for alias, name in LANG_ALIAS.items():
        pattern = r'(?<![a-zA-Z])' + re.escape(alias) + r'(?![a-zA-Z])'
        if re.search(pattern, low) and name not in langs:
            langs.append(name)
    if langs:
        got['languages'] = langs

    # ── 方向
    dirs = library().parse(t_clean)
    if dirs:
        got['directions'] = dirs
    elif not says_any:
        unknown.append('方向：没听出想做什么岗位，例如 ' +
                       ' / '.join(r['label'] for r in library().roles[:10]) + ' …')

    # ── 薪资底线
    # 三种常见说法都要认：「日薪350」「350/天」「350一天」「350元一天」
    m = re.search(r'(?:日薪|一天|每天)\s*(\d+)', t) \
        or re.search(r'(\d+)\s*元?\s*/\s*天', t) \
        or re.search(r'(\d{2,4})\s*元?\s*[一每]?\s*[天日]', t)
    if m:
        got['intern_min_daily'] = int(m.group(1))
    m = re.search(r'(?:月薪|工资)\s*(\d+(?:\.\d+)?)\s*[kK千]', t) or \
        re.search(r'(\d+(?:\.\d+)?)\s*[kK]\s*以上', t)
    if m:
        got['salary_floor'] = int(float(m.group(1)) * 1000)

    # ── 学历门槛
    if re.search(r'博士.{0,8}(不行|不要|排除|不接受|不考虑)|(不要|排除).{0,4}博士', t):
        got['degree_allow'] = ['本科', '硕士', '学历不限']
    elif re.search(r'本科\s*及?以上|本科就行|本科就可以', t):
        got['degree_allow'] = ['本科', '硕士', '学历不限']

    # ── 排除项
    ex_companies, ex_keywords = [], []
    for m in re.finditer(r'(?:不投|不要|不看|排除|去掉|除了)\s*([^\s，。；、,;]{2,10})', t):
        word = re.sub(r'(的|岗位|职位|公司|工作)$', '', m.group(1).strip())
        if any(k in word for k in ('猎头', '代招')):
            got['exclude_headhunter'] = True
        elif any(k in word for k in ('实习', '校招', '社招', '外包', '驻场',
                                      '出差', '兼职', '派遣')):
            if word not in ex_keywords:
                ex_keywords.append(word)
        elif word in env.CITY_LIST:
            continue
        elif re.fullmatch(r'(boss|boss直聘|zhipin|直聘|猎聘|猎聘网|liepin)(平台|网)?', word, re.I):
            continue
        elif re.fullmatch(r'(博士|硕士|研究生|本科|大专|专科)(生|学历)?', word):
            continue  # 学历门槛单独解析（degree_allow），不算排除公司
        elif word and word not in ex_companies:
            ex_companies.append(word)
    if ex_companies:
        got['exclude_companies'] = ex_companies
    if ex_keywords:
        got['exclude_keywords'] = ex_keywords
    if re.search(r'不要猎头|排除猎头|不接受猎头|不要代招', t):
        got['exclude_headhunter'] = True

    # ── 投递平台（未提及时留空，执行 run.py 时再由用户选择）
    plats = []
    if re.search(r'两个都投|两个平台|全平台|双平台|(?:两个|双|全|两)平台.{0,4}都投|boss.{0,6}猎聘|猎聘.{0,6}boss', t_clean, re.I):
        plats = list(env.PLATFORMS)
    else:
        if re.search(r'boss|zhipin|直聘', t_clean, re.I):
            plats.append('boss')
        if re.search(r'猎聘|liepin', t_clean, re.I):
            plats.append('liepin')
    if plats:
        got['platforms'] = plats

    got['raw_text'] = t
    return got, unknown


def show(profile):
    env.hr('当前求职条件')
    if not profile:
        print('（还没有 profile.json，先跑一次需求采集）', flush=True)
        return
    status_cn = {'campus': '校招', 'social': '社招', 'intern': '实习'}.get(
        profile.get('status'), profile.get('status') or '未说明')
    type_cn = {'campus': '校招岗', 'intern': '实习岗', 'social': '社招岗'}
    types = profile.get('job_types') or []
    rows = [
        ('身份', '%s%s' % (status_cn, ('（%s 届）' % profile['graduation']) if profile.get('graduation') else '')),
        ('岗位类型', ' + '.join(type_cn.get(x, x) for x in types) if types else '全部（校招+实习+社招）'),
        ('城市', '、'.join(profile.get('cities') or []) or '未设置'),
        ('方向', '、'.join(profile.get('directions') or []) or '不限（会命中所有岗位）'),
        ('语言', '、'.join(profile.get('languages') or []) or '不限'),
        ('实习日薪', '%s 元/天以上' % profile.get('intern_min_daily') if profile.get('intern_min_daily') else '不限'),
        ('正式岗月薪', '%sK 以上' % (profile.get('salary_floor') // 1000) if profile.get('salary_floor') else '不限'),
        ('学历门槛', '、'.join(profile.get('degree_allow') or []) or '不限'),
        ('排除公司', '、'.join(profile.get('exclude_companies') or []) or '无'),
        ('排除关键词', '、'.join(profile.get('exclude_keywords') or []) or '无'),
        ('排除猎头', '是' if profile.get('exclude_headhunter') else '否'),
        ('投递平台', ' + '.join(env.platform_label(p) for p in (profile.get('platforms') or []))
                     or '执行时选择（BOSS 直聘 / 猎聘）'),
    ]
    for k, v in rows:
        print('  %-8s %s' % (k, v), flush=True)

    specs = env.direction_specs(profile)
    custom = profile.get('search_keywords') or []
    if specs or custom:
        print('\n  ── 搜索与筛选规则（来自岗位词库）', flush=True)
        for sp in specs:
            tag = '' if sp['role'] else '（词库里没有，按原词搜索）'
            print('  %s%s' % (sp['label'], tag), flush=True)
            if not custom:
                print('      搜索词   %s' % ' / '.join(sp['queries']), flush=True)
            for i, g in enumerate(sp['require']):
                print('      %s %s' % ('标题需含' if i == 0 else '并且含  ', '/'.join(g[:8]) + (' …' if len(g) > 8 else '')), flush=True)
            if sp['exclude']:
                print('      标题排除 %s' % '/'.join(sp['exclude'][:8]), flush=True)
        if custom:
            print('  手动指定的搜索词: %s' % ' / '.join(custom), flush=True)
        auto = env.crawl_filters(profile)
        if auto:
            labels = {'experience': '经验', 'job_type': '工作类型'}
            print('  抓取时自动带上: %s（按身份推断）' % '，'.join(
                '%s=%s' % (labels.get(k, k), '/'.join(v)) for k, v in auto.items()), flush=True)
    if profile.get('raw_text'):
        print('\n  原话: %s' % profile['raw_text'][:120], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', help='求职者的自然语言描述')
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE',
                    help='逐项覆盖，如 --set cities=北京,杭州')
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--reset', action='store_true')
    args = ap.parse_args()

    if args.reset:
        if os.path.isfile(env.PROFILE_PATH):
            os.remove(env.PROFILE_PATH)
            print('[OK] 已清除 profile.json', flush=True)
        else:
            print('[INFO] 本来就没有 profile.json', flush=True)
        return 0

    if args.show:
        show(env.load_profile())
        return 0

    if not args.text and not args.set:
        profile = env.load_profile()
        if profile:
            print('[INFO] 已有求职条件（重新采集请加 --text 或 --reset）', flush=True)
            show(profile)
            return 0
        print(GUIDE, flush=True)
        return 1

    profile = env.load_profile() or dict(env.PROFILE_DEFAULTS)
    unknown = []

    if args.text:
        got, unknown = parse_text(args.text)
        profile.update(got)

    for pair in args.set:
        if '=' not in pair:
            print('[WARN] 忽略无法解析的 --set %s（应为 key=value）' % pair, flush=True)
            continue
        k, v = pair.split('=', 1)
        k, v = k.strip(), v.strip()
        if k == 'cities' and ANY_HINT.fullmatch(v):
            profile[k] = list(env.CITY_FALLBACK)
        elif k == 'platforms':
            profile[k] = env.parse_platforms(v)
        elif k in ('cities', 'directions', 'languages', 'job_types',
                   'exclude_companies', 'exclude_keywords',
                   'degree_allow', 'search_keywords'):
            profile[k] = [x.strip() for x in v.split(',') if x.strip()]
        elif k in ('intern_min_daily', 'salary_floor'):
            try:
                profile[k] = int(v)
            except ValueError:
                print('[WARN] %s 需要整数' % k, flush=True)
        elif k == 'exclude_headhunter':
            profile[k] = v.lower() in ('1', 'true', 'yes', '是')
        elif k in env.PROFILE_DEFAULTS:
            profile[k] = v
        else:
            print('[WARN] 未知字段 %s' % k, flush=True)

    path = env.save_profile(profile)
    show(profile)

    print('', flush=True)
    print('[OK] 已写入 %s' % path, flush=True)

    if unknown:
        hints = {'身份': 'status=campus 或 social',
                 '城市': 'cities=A城,B城',
                 '方向': 'directions=AI产品经理,会计'}
        print('\n还需要你补充（这些没解析出来）：', flush=True)
        for u in unknown:
            print('  · %s' % u, flush=True)
            hint = hints.get(u.split('：')[0])
            if hint:
                print('    补法: python scripts/intake.py --set %s' % hint, flush=True)

    if not profile.get('cities'):
        print('\n[!] 城市为空 —— BOSS 按城市搜索，必须至少给一个，或说「都可以」。', flush=True)
        print('    python scripts/intake.py --set cities=A城', flush=True)
        return 1

    if not profile.get('directions'):
        print('\n[!] 方向为空 —— 不限制方向时，几乎所有岗位都会进入筛选池，'
              '建议至少给一个方向。', flush=True)

    print('\n下一步: python scripts/run.py --dry-run', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())