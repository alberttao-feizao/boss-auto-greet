# -*- coding: utf-8 -*-
import argparse
import json
import os
import tempfile
import unittest
from unittest import mock

import _setup  # noqa: F401
import env
import liepin_ui
from liepin_crawler import (
    CITY_CODES,
    build_search_url,
    card_to_row,
    clean_job_url,
    normalize_degree,
    resolve_liepin_filters,
)
from liepin_crawler.crawler import _wait_job_cards, _write_manifest

intake = _setup.load_script('intake')
shortlist = _setup.load_script('shortlist')
run = _setup.load_script('run')


class PlatformEnvTest(unittest.TestCase):

    def test_parse_platforms(self):
        self.assertEqual(env.parse_platforms('boss'), ['boss'])
        self.assertEqual(env.parse_platforms('猎聘'), ['liepin'])
        self.assertEqual(env.parse_platforms('BOSS直聘、猎聘网'), ['boss', 'liepin'])
        self.assertEqual(env.parse_platforms('3'), ['boss', 'liepin'])
        self.assertEqual(env.parse_platforms('全部'), ['boss', 'liepin'])
        self.assertEqual(env.parse_platforms('unknown'), [])

    def test_infer_platform(self):
        self.assertEqual(env.infer_platform('https://www.liepin.com/job/1987280353.shtml'), 'liepin')
        self.assertEqual(env.infer_platform('https://www.liepin.com/a/82687019.shtml'), 'liepin')
        self.assertEqual(env.infer_platform('https://www.zhipin.com/job_detail/abc.html'), 'boss')


class LiepinCrawlerTest(unittest.TestCase):

    def test_city_codes_cover_all_env_cities(self):
        for city in env.CITY_LIST:
            self.assertIn(city, CITY_CODES, '猎聘城市代码缺少: %s' % city)
        self.assertEqual(CITY_CODES['全国'], '410')
        self.assertEqual(CITY_CODES['北京'], '010')
        self.assertEqual(CITY_CODES['深圳'], '050090')

    def test_normalize_degree_and_url(self):
        self.assertEqual(normalize_degree('统招本科'), '本科')
        self.assertEqual(normalize_degree('硕士及以上'), '硕士')
        self.assertEqual(normalize_degree(''), '')
        self.assertEqual(
            clean_job_url('https://www.liepin.com/job/1987280353.shtml?imscid=xxx'),
            'https://www.liepin.com/job/1987280353.shtml',
        )
        self.assertEqual(clean_job_url('', '82687019', '1'), 'https://www.liepin.com/a/82687019.shtml')

    def test_resolve_filters_and_search_url(self):
        f1 = resolve_liepin_filters(degrees=['本科'], job_type=['实习'], exclude_headhunter=True)
        self.assertEqual(f1, {'eduLevel': '040', 'workYearCode': '2', 'jobKind': '2'})

        # 多学历 / 混合类型时不传单值筛选，交由 shortlist 精筛
        f2 = resolve_liepin_filters(degrees=['本科', '硕士'], experience=['在校生', '应届生'])
        self.assertEqual(f2, {'workYearCode': '1'})

        url = build_search_url('AI产品', '010', page=2, filters=f1)
        self.assertIn('https://www.liepin.com/zhaopin/?', url)
        self.assertIn('dq=010', url)
        self.assertIn('currentPage=2', url)
        self.assertIn('workYearCode=2', url)
        self.assertIn('jobKind=2', url)

    def test_card_to_row_variants(self):
        campus_card = {
            'job': {
                'jobId': '87280353',
                'jobKind': '2',
                'title': 'AI产品经理',
                'dq': '北京-朝阳区',
                'salary': '12-18k·15薪',
                'requireEduLevel': '统招本科',
                'campusJobKind': '应届',
                'link': 'https://www.liepin.com/job/1987280353.shtml?trace=1',
                'labels': ['Python', 'LLM'],
            },
            'comp': {
                'compName': '测试科技',
                'compIndustry': '人工智能',
                'compScale': '1000-2000人',
                'compStage': '已上市',
            },
            'recruiter': {
                'recruiterName': '王女士',
                'recruiterTitle': 'HR',
                'imShowText': '刚刚活跃',
                'imStatus': True,
            },
        }
        row = card_to_row(campus_card)
        self.assertEqual(row['link'], 'https://www.liepin.com/job/1987280353.shtml')
        self.assertEqual(row['城市'], '北京')
        self.assertEqual(row['区域'], '朝阳区')
        self.assertEqual(row['经验'], '在校/应届')
        self.assertEqual(row['学历'], '本科')
        self.assertEqual(row['代招'], '否')
        self.assertEqual(row['HR在线'], '是')

        hh_intern_card = {
            'job': {
                'jobId': '83800589',
                'jobKind': '1',
                'title': 'Python实习生',
                'dq': '上海',
                'salary': '200-300元/天',
                'campusJobKind': '实习',
            },
            'comp': {'compName': '某猎头客户'},
            'recruiter': {},
        }
        row2 = card_to_row(hh_intern_card)
        self.assertEqual(row2['经验'], '实习')
        self.assertEqual(row2['代招'], '是')
        self.assertEqual(row2['link'], 'https://www.liepin.com/a/83800589.shtml')


class LiepinUiAndShortlistTest(unittest.TestCase):

    def test_classify_button(self):
        self.assertEqual(liepin_ui.classify_button('聊一聊'), 'ready')
        self.assertEqual(liepin_ui.classify_button('投简历'), 'ready')
        self.assertEqual(liepin_ui.classify_button('继续聊'), 'already')
        self.assertEqual(liepin_ui.classify_button('已投递'), 'already')
        self.assertEqual(liepin_ui.classify_button(''), 'none')

    def test_lang_blocked_reused(self):
        self.assertIsNotNone(liepin_ui.lang_blocked('必须精通Java和C++后端开发。', ('Python',)))
        self.assertIsNone(liepin_ui.lang_blocked('熟悉Python或Go其中一种语言即可。', ('Python',)))

    def test_shortlist_annual_salary_and_degree(self):
        self.assertAlmostEqual(shortlist.salary_low('24-36万'), 20000.0)
        self.assertEqual(shortlist.normalize_degree('统招本科'), '本科')
        self.assertEqual(shortlist.normalize_degree('硕士及以上'), '硕士')


class MultiPlatformFlowTest(unittest.TestCase):

    def test_intake_parses_platforms(self):
        got, unknown = intake.parse_text('我是2027届，校招，在北京找AI产品经理，投BOSS和猎聘')
        self.assertEqual(got['platforms'], ['boss', 'liepin'])
        self.assertEqual(unknown, [])

        got2, _ = intake.parse_text('社招，上海，会计，只投猎聘')
        self.assertEqual(got2['platforms'], ['liepin'])

        # 没提平台就别替他定，留空交给 run.py 执行时再问
        got3, _ = intake.parse_text('校招，深圳，AI应用开发，只会 Python')
        self.assertNotIn('platforms', got3)

    def test_build_units_multi_platform(self):
        p = dict(env.PROFILE_DEFAULTS)
        p['directions'] = ['AI产品经理']
        p['cities'] = ['北京', '上海']
        units = run.build_units(p, {'companies': []}, platforms=['boss', 'liepin'])
        self.assertEqual(
            [(u['platform'], u['label'], u['city']) for u in units],
            [
                ('boss', 'AI产品经理', '北京'),
                ('boss', 'AI产品经理', '上海'),
                ('liepin', 'AI产品经理', '北京'),
                ('liepin', 'AI产品经理', '上海'),
            ],
        )

    def test_resolve_platforms_prompts_when_unset_noninteractive(self):
        args = argparse.Namespace(platforms=None, restart=False)
        p = dict(env.PROFILE_DEFAULTS)
        with mock.patch.object(run, '_is_interactive', return_value=False):
            plats, code = run.resolve_platforms(args, p, None)
        self.assertIsNone(plats)
        self.assertEqual(code, 2)

    def test_resolve_platforms_from_cli_and_state(self):
        args = argparse.Namespace(platforms='猎聘,boss', restart=False)
        plats, code = run.resolve_platforms(args, dict(env.PROFILE_DEFAULTS), None)
        self.assertEqual(plats, ['boss', 'liepin'])
        self.assertEqual(code, 0)

        args_empty = argparse.Namespace(platforms=None, restart=False)
        plats2, code2 = run.resolve_platforms(
            args_empty,
            dict(env.PROFILE_DEFAULTS),
            {'platforms': ['liepin'], 'done': False},
        )
        self.assertEqual(plats2, ['liepin'])
        self.assertEqual(code2, 0)


class _Pkt:
    """假的监听包：只带一个 response.body。"""

    def __init__(self, body):
        self.response = mock.Mock(body=body)


class _FakeListen:
    def __init__(self, packets):
        self.packets = list(packets)

    def wait(self, timeout=None):
        return self.packets.pop(0) if self.packets else None


class _FakeDP:
    def __init__(self, packets):
        self.listen = _FakeListen(packets)


class LiepinSearchPacketTest(unittest.TestCase):
    """抓取端两个「静默失效」的回归用例。"""

    def test_wait_job_cards_skips_cond_init(self):
        """搜索页先发 pc-search-job-cond-init（没有 jobCardList），不能拿它当结果。"""
        cond_init = {'flag': 1, 'data': {'data': {'filterList': []}}}
        real = {
            'flag': 1,
            'data': {
                'data': {'jobCardList': [{'job': {'title': 'AI应用开发工程师'}}]},
                'pagination': {'totalPage': 3},
            },
        }
        dp = _FakeDP([_Pkt(cond_init), _Pkt(real)])
        cards, pagination = _wait_job_cards(dp, timeout=1)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]['job']['title'], 'AI应用开发工程师')
        self.assertEqual(pagination['totalPage'], 3)

    def test_wait_job_cards_gives_up_quietly(self):
        dp = _FakeDP([_Pkt({'flag': 0})])
        cards, pagination = _wait_job_cards(dp, timeout=0.5)
        self.assertEqual(cards, [])
        self.assertEqual(pagination, {})

    def test_manifest_has_no_bom(self):
        """清单是给 env.load_last_crawl() 读的，带 BOM 会让筛选退回全部历史数据。"""
        path = os.path.join(tempfile.mkdtemp(prefix='bag-manifest-'), 'last_crawl.json')
        _write_manifest(path, ['AI应用开发·深圳'], {'https://www.liepin.com/job/1.shtml'})

        with open(path, 'rb') as f:
            self.assertNotEqual(f.read(3), b'\xef\xbb\xbf')
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        self.assertEqual(data['platform'], 'liepin')
        self.assertEqual(len(data['links']), 1)


if __name__ == '__main__':
    unittest.main()
