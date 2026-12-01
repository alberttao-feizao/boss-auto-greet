#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-12-01
# License  : MIT
"""岗位词库：把口语化的求职方向，翻译成 BOSS 上好用的搜索词和标题筛选规则。

词库数据在 core/roles.json，本模块只负责三件事：

  parse(text)        从一句话里找出岗位方向，例如「想做 AI 产品经理和会计」
                     → ['AI产品经理', '会计']
  resolve(direction) 把一个方向展开成规则：
                     AI产品经理 → 搜索词 ['AI产品']，
                                 标题需同时命中「产品经理/产品策划…」和「AI/大模型…」，
                                 标题出现「销售/产品运营…」则排除
  title_ok(spec, t)  按规则判断一个职位标题是否符合

匹配规则：岗位名取最长、最靠右的叫法（中文复合词的中心语在后面，
「税务会计」是会计而不是税务），再向左吸收紧挨着的修饰词。
英文词按单词边界匹配，AI 不会命中 Trainee。
"""

import json
import os
import re

ROLES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'roles.json')

_ASCII_ALNUM = re.compile(r'[A-Za-z0-9]')


def norm(text):
    """匹配用的归一化：去空白、转小写。"""
    return re.sub(r'\s+', '', str(text or '')).lower()


def term_pattern(term):
    """单个词 → 正则片段。首尾是英文/数字时加单词边界，中间空格可有可无。"""
    t = str(term or '').strip()
    if not t:
        return None
    body = r'\s*'.join(re.escape(p) for p in t.split())
    if _ASCII_ALNUM.match(t[0]):
        body = r'(?<![A-Za-z0-9])' + body
    if _ASCII_ALNUM.match(t[-1]):
        body = body + r'(?![A-Za-z0-9])'
    return body


def compile_terms(terms):
    """一组词 → 「命中任意一个即可」的正则；空组返回 None。"""
    parts = [p for p in (term_pattern(t) for t in (terms or [])) if p]
    return re.compile('|'.join(parts), re.I) if parts else None


def _boundary_ok(text, start, end):
    """归一化文本里，英文别名两侧不能紧挨英文字母或数字（java ≠ javascript）。"""
    if _ASCII_ALNUM.match(text[start]) and start > 0 and _ASCII_ALNUM.match(text[start - 1]):
        return False
    if _ASCII_ALNUM.match(text[end - 1]) and end < len(text) and _ASCII_ALNUM.match(text[end]):
        return False
    return True


class RoleLibrary(object):

    def __init__(self, data):
        self.roles = [r for r in data.get('roles', []) if r.get('label')]
        self.modifiers = list(data.get('modifiers', []))
        self._role_alias = []      # (归一化别名, role)
        for r in self.roles:
            names = list(r.get('aliases') or []) + [r['label']]
            for a in names:
                n = norm(a)
                if n and (n, r['id']) not in {(x, y['id']) for x, y in self._role_alias}:
                    self._role_alias.append((n, r))
        self._mod_alias = []       # (归一化别名, 展示用原文, modifier)
        for m in self.modifiers:
            for a in m.get('aliases') or []:
                n = norm(a)
                if n:
                    self._mod_alias.append((n, str(a), m))
        # 修饰词按长度降序，向左吸收时优先取最长的叫法
        self._mod_alias.sort(key=lambda x: -len(x[0]))
        self.by_id = {r['id']: r for r in self.roles}
        self._cache = {}

    @classmethod
    def load(cls, path=None):
        with open(path or ROLES_PATH, encoding='utf-8') as f:
            return cls(json.load(f))

    # ---------- 识别 ----------

    def _modifier_ending_at(self, text, end, consumed):
        for n, display, m in self._mod_alias:
            start = end - len(n)
            if start < 0 or text[start:end] != n:
                continue
            if any(consumed[start:end]) or not _boundary_ok(text, start, end):
                continue
            return start, display, m
        return None

    def find(self, text):
        """在一句话里找岗位方向，返回 [(位置, [修饰词原文…], role), …]，按出现顺序。"""
        low = norm(text)
        if not low:
            return []
        hits = []
        for n, role in self._role_alias:
            for m in re.finditer(re.escape(n), low):
                s, e = m.start(), m.end()
                if _boundary_ok(low, s, e):
                    hits.append((s, e, role))
        # 最长优先；同样长时最靠右优先（中心语在后）
        hits.sort(key=lambda h: (-(h[1] - h[0]), -h[0]))
        consumed = [False] * len(low)
        found = []
        for s, e, role in hits:
            if any(consumed[s:e]):
                continue
            mods, pos = [], s
            while True:
                got = self._modifier_ending_at(low, pos, consumed)
                if not got:
                    break
                pos, display, _m = got
                mods.insert(0, display)
            for i in range(pos, e):
                consumed[i] = True
            found.append((pos, mods, role))
        found.sort(key=lambda x: x[0])
        return found

    def parse(self, text):
        """一句话 → 方向标签列表，例如 ['AI产品经理', '会计']。"""
        out = []
        for _pos, mods, role in self.find(text):
            label = ''.join(mods) + role['label']
            if label not in out:
                out.append(label)
        return out

    # ---------- 展开 ----------

    def _modifier_by_display(self, display):
        n = norm(display)
        for an, _d, m in self._mod_alias:
            if an == n:
                return m
        return None

    def resolve(self, direction):
        """一个方向 → 规则 dict：

            label     方向名（原样）
            role      命中的词库岗位名；词库里没有时为 None
            queries   搜索词
            require   标题必须命中的词组列表（每组命中一个）
            exclude   标题出现即排除的词
        """
        key = str(direction or '').strip()
        if key in self._cache:
            return self._cache[key]

        found = self.find(key)
        if not found:
            spec = {'label': key, 'role': None, 'queries': [key] if key else [],
                    'require': [[key]] if key else [], 'exclude': []}
        else:
            # 一个方向理应只对应一个岗位；万一写了「后端/前端」这种并列，取第一个
            _pos, mods, role = found[0]
            mod_specs = [self._modifier_by_display(d) for d in mods]
            if mods:
                queries = [''.join(mods) + (role.get('core') or role['queries'][0])]
            else:
                queries = list(role.get('queries') or [role['label']])
            require = [list(g) for g in (role.get('require') or []) if g]
            for m in mod_specs:
                if m and m.get('title_required', True):
                    require.append(list(m.get('require') or []))
            req_terms = {norm(t) for g in require for t in g}
            exclude = [t for t in (role.get('exclude') or []) if norm(t) not in req_terms]
            spec = {'label': key, 'role': role['label'], 'queries': queries,
                    'require': require, 'exclude': exclude}

        spec['_req'] = [r for r in (compile_terms(g) for g in spec['require']) if r]
        spec['_exc'] = compile_terms(spec['exclude'])
        self._cache[key] = spec
        return spec

    @staticmethod
    def title_ok(spec, title):
        t = title or ''
        if spec.get('_exc') is not None and spec['_exc'].search(t):
            return False
        return all(r.search(t) for r in spec.get('_req') or [])


_LIB = None


def library():
    """进程内只读一次 roles.json。"""
    global _LIB
    if _LIB is None:
        _LIB = RoleLibrary.load()
    return _LIB
