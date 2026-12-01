#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-12-01
# License  : MIT
"""查看和试用内置岗位词库（core/roles.json）。

Agent 在开始抓取前用它把「会搜什么、标题要含什么」念给使用者确认。

用法:
    python scripts/roles.py                          # 列出全部岗位和修饰词
    python scripts/roles.py --resolve "AI产品经理,会计"  # 看某几个方向会怎么搜、怎么筛
    python scripts/roles.py --parse "想找AI产品经理或者数据分析"   # 从一句话里识别方向
    python scripts/roles.py --test "AI产品经理" "大模型产品经理（实习）"  # 试一个标题会不会被选中
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import env  # noqa: E402,F401  (统一 sys.path)
from role_library import RoleLibrary, library  # noqa: E402


def show_spec(spec):
    tag = '' if spec['role'] else '（词库里没有，按原词搜索）'
    print('\n▸ %s%s' % (spec['label'], tag), flush=True)
    if spec['role'] and spec['role'] != spec['label']:
        print('    词库岗位   %s' % spec['role'], flush=True)
    print('    搜索词     %s' % ' / '.join(spec['queries']), flush=True)
    for i, g in enumerate(spec['require']):
        print('    %s %s' % ('标题需含  ' if i == 0 else '并且含    ', '/'.join(g)), flush=True)
    if spec['exclude']:
        print('    标题排除   %s' % '/'.join(spec['exclude']), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--resolve', help='逗号分隔的方向，看它们会怎么搜、怎么筛')
    ap.add_argument('--parse', help='一句话，识别里面的岗位方向')
    ap.add_argument('--test', nargs=2, metavar=('方向', '标题'), help='试一个职位标题会不会被选中')
    args = ap.parse_args()
    lib = library()

    if args.parse:
        dirs = lib.parse(args.parse)
        env.hr('识别到的方向')
        print('  ' + ('、'.join(dirs) if dirs else '（没有识别到词库里的岗位，可以直接用原词作方向）'), flush=True)
        for d in dirs:
            show_spec(lib.resolve(d))
        return 0

    if args.resolve:
        env.hr('搜索与筛选规则')
        for d in [x.strip() for x in args.resolve.split(',') if x.strip()]:
            show_spec(lib.resolve(d))
        return 0

    if args.test:
        spec = lib.resolve(args.test[0])
        ok = RoleLibrary.title_ok(spec, args.test[1])
        print('「%s」在方向「%s」下：%s' % (args.test[1], spec['label'], '会被选中' if ok else '会被筛掉'), flush=True)
        return 0

    env.hr('内置岗位（%d 个）' % len(lib.roles))
    for r in lib.roles:
        alias = [a for a in r.get('aliases') or [] if a != r['label']][:5]
        print('  %-10s 搜 %-28s 也认: %s' % (r['label'], ' / '.join(r.get('queries') or []), '、'.join(alias)), flush=True)
    env.hr('修饰词（写在岗位前面，会拼进搜索词）')
    for m in lib.modifiers:
        print('  %-28s %s' % ('、'.join(m.get('aliases') or []), '' if m.get('title_required', True) else '（只参与搜索）'), flush=True)
    print('\n例：AI + 产品经理 → 搜「AI产品」；新媒体 + 运营 → 搜「新媒体运营」；税务 + 会计 → 搜「税务会计」', flush=True)
    print('想新增岗位：编辑 core/roles.json，照着已有条目加一项即可。', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
