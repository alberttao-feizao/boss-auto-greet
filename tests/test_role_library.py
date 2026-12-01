# -*- coding: utf-8 -*-
import json
import os
import unittest

import _setup  # noqa: F401
from role_library import RoleLibrary, library


class ParseTest(unittest.TestCase):

    def setUp(self):
        self.lib = library()

    def test_modifier_composes_with_role(self):
        self.assertEqual(self.lib.parse('我想投AI产品经理'), ['AI产品经理'])
        self.assertEqual(self.lib.parse('AI 产品'), ['AI产品经理'])
        self.assertEqual(self.lib.parse('Java后端'), ['Java后端开发'])
        self.assertEqual(self.lib.parse('新媒体运营'), ['新媒体运营'])

    def test_head_noun_wins(self):
        # 中心语在后：税务会计是会计，不是税务
        self.assertEqual(self.lib.parse('税务会计'), ['税务会计'])
        self.assertEqual(self.lib.resolve('税务会计')['role'], '会计')

    def test_sentence_with_several_directions(self):
        got = self.lib.parse('我是2027届，想在A城找AI 产品经理或者数据分析，只会Python')
        self.assertEqual(got, ['AI产品经理', '数据分析'])

    def test_english_word_boundary(self):
        self.assertEqual(self.lib.parse('javascript前端'), ['前端开发'])

    def test_every_label_parses_to_itself(self):
        for role in self.lib.roles:
            self.assertEqual(self.lib.parse(role['label']), [role['label']], role['label'])


class ResolveTest(unittest.TestCase):

    def setUp(self):
        self.lib = library()

    def test_queries(self):
        self.assertEqual(self.lib.resolve('AI产品经理')['queries'], ['AI产品'])
        self.assertEqual(self.lib.resolve('数据产品经理')['queries'], ['数据产品'])
        self.assertEqual(self.lib.resolve('产品经理')['queries'], ['产品经理'])
        self.assertEqual(self.lib.resolve('会计')['queries'], ['会计'])

    def test_unknown_direction_falls_back_to_raw_text(self):
        spec = self.lib.resolve('不在词库的岗位')
        self.assertIsNone(spec['role'])
        self.assertEqual(spec['queries'], ['不在词库的岗位'])

    def test_title_rules(self):
        spec = self.lib.resolve('AI产品经理')
        ok = RoleLibrary.title_ok
        self.assertTrue(ok(spec, 'AI产品经理'))
        self.assertTrue(ok(spec, '大模型产品经理（实习）'))
        self.assertTrue(ok(spec, '2026届AI产品岗'))
        self.assertFalse(ok(spec, '产品经理'))           # 缺 AI
        self.assertFalse(ok(spec, 'AI产品运营实习生'))    # 排除词
        self.assertFalse(ok(spec, 'Trainee产品经理'))     # AI 不能命中 Trainee
        acc = self.lib.resolve('会计')
        self.assertTrue(ok(acc, '总账会计'))
        self.assertFalse(ok(acc, '财税顾问'))

    def test_language_modifier_only_shapes_query(self):
        spec = self.lib.resolve('Java后端开发')
        self.assertEqual(spec['queries'], ['Java后端'])
        self.assertTrue(RoleLibrary.title_ok(spec, '后端开发工程师'))


class DataFileTest(unittest.TestCase):

    def test_roles_json_is_well_formed(self):
        path = os.path.join(_setup.ROOT, 'core', 'roles.json')
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        ids = set()
        for r in data['roles']:
            self.assertNotIn(r['id'], ids)
            ids.add(r['id'])
            for key in ('label', 'aliases', 'queries', 'require', 'exclude'):
                self.assertIn(key, r, '%s 缺 %s' % (r['id'], key))
            self.assertTrue(r['queries'], r['id'])
            self.assertTrue(all(g for g in r['require']), r['id'])


if __name__ == '__main__':
    unittest.main()
