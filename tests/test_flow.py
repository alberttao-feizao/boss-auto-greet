# -*- coding: utf-8 -*-
import json
import os
import unittest

import _setup  # noqa: F401
import env

intake = _setup.load_script('intake')
select = _setup.load_script('shortlist')
run = _setup.load_script('run')


class IntakeTest(unittest.TestCase):

    def test_parse_sentence(self):
        got, unknown = intake.parse_text(
            '我是2027届，校招为主，想在北京和上海找AI产品经理和会计，不要外包，不要博士')
        self.assertEqual(got['graduation'], '2027')
        self.assertEqual(got['status'], 'campus')
        self.assertEqual(got['cities'], ['北京', '上海'])
        self.assertEqual(got['directions'], ['AI产品经理', '会计'])
        self.assertEqual(got['exclude_keywords'], ['外包'])
        self.assertNotIn('exclude_companies', got)          # 「不要博士」不是排除公司
        self.assertNotIn('博士', got['degree_allow'])
        self.assertEqual(unknown, [])

    def test_exclusion_phrase_does_not_change_status(self):
        got, _ = intake.parse_text('社招，3年经验，排除日常实习，后端开发')
        self.assertEqual(got['status'], 'social')


class EnvTest(unittest.TestCase):

    def test_crawl_filters_follow_job_types(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['job_types'] = ['campus']
        self.assertEqual(env.crawl_filters(p), {'experience': ['在校生', '应届生']})
        p['job_types'] = ['intern']
        self.assertEqual(env.crawl_filters(p), {'job_type': ['实习']})
        p['job_types'] = ['campus', 'social']
        self.assertEqual(env.crawl_filters(p), {})
        p['job_types'] = []
        self.assertEqual(env.crawl_filters(p), {})

    def test_search_keywords_override(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['directions'] = ['AI产品经理']
        self.assertEqual(env.search_units(p), [('AI产品经理', ['AI产品'])])
        p['search_keywords'] = ['大模型产品']
        self.assertEqual(env.search_units(p), [('自定义搜索词', ['大模型产品'])])

    def test_blocked_jobs_are_not_settled(self):
        with open(env.LOG_PATH, 'w', encoding='utf-8') as f:
            for url, st in (('a', 'sent'), ('b', 'already'), ('c', 'blocked'),
                            ('d', 'unconfirmed'), ('e', 'skip_lang')):
                f.write(json.dumps({'url': url, 'status': st}) + '\n')
        self.assertEqual(env.settled_links(), {'a', 'b'})
        os.remove(env.LOG_PATH)


class SelectTest(unittest.TestCase):

    def test_salary_low(self):
        self.assertEqual(select.salary_low('20-40K·15薪'), 20000)
        self.assertEqual(select.salary_low('350-450元/天'), 350)
        self.assertEqual(select.salary_low('面议'), 0)


class ScriptNameTest(unittest.TestCase):

    def test_no_script_shadows_stdlib_module(self):
        """scripts/ 下的脚本名不能与标准库顶层模块重名。

        `python scripts/run.py` 会把 scripts/ 放进 sys.path[0]，
        一旦脚本名撞上 select / json / csv 这类标准库模块，
        import subprocess 就会命中本地脚本，在 Linux / macOS 上直接报错。
        """
        import sys
        stdlib = set(sys.stdlib_module_names)
        scripts = os.listdir(os.path.join(_setup.ROOT, 'scripts'))
        collisions = [n[:-3] for n in scripts if n.endswith('.py') and n[:-3] in stdlib]
        self.assertEqual(collisions, [], '脚本名与标准库冲突: %s' % collisions)


class PipelineTest(unittest.TestCase):

    def test_units_by_direction_and_city(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['directions'] = ['AI产品经理', '会计']
        p['cities'] = ['北京', '上海']
        units = run.build_units(p, {'companies': []})
        self.assertEqual([(u['label'], u['city']) for u in units],
                         [('AI产品经理', '北京'), ('AI产品经理', '上海'), ('会计', '北京'), ('会计', '上海')])
        self.assertEqual(units[0]['terms'], ['AI产品'])

    def test_units_by_company(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['cities'] = ['北京']
        units = run.build_units(p, {'companies': ['公司A', '公司B']})
        self.assertEqual([(u['kind'], u['label']) for u in units], [('company', '公司A'), ('company', '公司B')])

    def test_no_city_falls_back_to_major_cities(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['directions'] = ['会计']
        units = run.build_units(p, {'companies': []})
        self.assertEqual([u['city'] for u in units], env.CITY_FALLBACK)


if __name__ == '__main__':
    unittest.main()
