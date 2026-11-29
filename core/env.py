#!/usr/bin/env python
# -*- coding: utf-8 -*-

#
# boss-auto-greet — BOSS 直聘自动打招呼投递
# Author   : alberttao <1368396387@qq.com>
# Created  : 2026-11-29
# License  : MIT
"""公共环境：根目录、求职画像、技术配置、路径约定。

两层配置，职责分开：
  profile.json —— 求职者意图（校招/社招、城市、方向、语言、日薪门槛…），
                  由 scripts/intake.py 从自然语言里采集，人可读、可手改。
  config.json  —— 技术参数（抓多少、隔多久、抓不抓详情），跟人无关。
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
SCRIPTS = os.path.join(ROOT, 'scripts')
# 与 boss_crawler.config 保持一致：设了 BOSS_AUTO_ASSETS 就用外部目录，
# 可以在多个技能之间共用同一份登录态和岗位库。
ASSETS = os.environ.get('BOSS_AUTO_ASSETS') or os.path.join(ROOT, 'assets')
POST_DATA = os.path.join(ASSETS, 'post_data')
CONFIG_PATH = os.path.join(ROOT, 'config.json')
PROFILE_PATH = os.path.join(ROOT, 'profile.json')

for p in (CORE, SCRIPTS):
    if p not in sys.path:
        sys.path.insert(0, p)

os.makedirs(ASSETS, exist_ok=True)
os.makedirs(POST_DATA, exist_ok=True)

# ==================== 技术参数 ====================

CONFIG_DEFAULTS = {
    "companies": [],
    "max_per_company_city": 60,
    "max_per_run": 25,
    "delay_seconds": [4, 7],
    "detail": False,
    "title_exclude_extra": [],
}

# ==================== 求职画像 ====================

# 全部留空：本技能不预设任何筛选条件，一切由首次对话时用户自己说。
PROFILE_DEFAULTS = {
    "status": "",                # campus 校招 / social 社招 / intern 实习；空 = 没说
    "graduation": "",            # 如 "2027"
    "cities": [],                # 空 = 用户还没说
    "directions": [],            # 空 = 用户还没说
    "languages": [],             # 空 = 不限语言
    "job_types": [],             # 空 = 全部类型（校招/实习/社招）
    "intern_min_daily": 0,       # 0 = 不限
    "salary_floor": 0,           # 正式岗月薪下限（元），0 = 不限
    "exclude_companies": [],
    "exclude_keywords": [],
    "degree_allow": [],          # 允许的学历要求，空 = 不限
    "exclude_headhunter": False,  # 默认不排除，由用户决定
    "raw_text": "",
}

# 城市白名单（BOSS 用的是中文城市全称）
CITY_LIST = [
    '北京', '上海', '深圳', '广州', '杭州', '成都', '南京', '武汉', '西安', '苏州',
    '厦门', '长沙', '重庆', '天津', '青岛', '合肥', '郑州', '佛山', '东莞', '珠海',
    '无锡', '宁波', '济南', '福州', '大连', '沈阳', '哈尔滨', '昆明', '南昌', '贵阳',
]

# 用户说「都可以 / 不限 / 全国」时用的兜底城市。BOSS 的搜索必须带城市参数，
# 没法真的「全国」，所以按主要城市逐个跑，并在抓取前明确告知。
CITY_FALLBACK = ['北京', '上海', '深圳', '杭州', '广州', '成都', '南京', '武汉', '西安']

ALL_JOB_TYPES = ['campus', 'intern', 'social']


def effective_job_types(profile):
    """job_types 为空表示「全部类型」，不能当成空集合用。"""
    types = [x for x in (profile.get('job_types') or []) if x in ALL_JOB_TYPES]
    return types or list(ALL_JOB_TYPES)

# 方向 → 标题关键词。求职者说「AI应用开发」，这里展开成 BOSS 上真实出现的叫法。
DIRECTION_MAP = {
    'ai_app': {
        'label': 'AI 应用开发',
        'triggers': ['ai应用', 'ai 应用', '大模型应用', 'llm应用', '智能体', 'agent',
                     'ai开发', 'ai 开发', '提示词'],
        'keywords': ['AI', '大模型', 'Agent', '智能体', 'LLM', '应用开发'],
    },
    'backend': {
        'label': '后端开发',
        'triggers': ['后端', '服务端', 'java', 'golang', 'go开发', 'server'],
        'keywords': ['后端', '服务端'],
    },
    'algorithm': {
        'label': '算法',
        'triggers': ['算法', '机器学习', '深度学习', 'nlp', 'cv', '推荐'],
        'keywords': ['算法', '机器学习', '深度学习', 'NLP', 'CV'],
    },
    'data': {
        'label': '数据',
        'triggers': ['数据工程', '数据开发', '数据分析', '数仓', '大数据'],
        'keywords': ['数据', '大数据', '数仓'],
    },
    'frontend': {
        'label': '前端',
        'triggers': ['前端', 'web', 'h5', 'react', 'vue'],
        'keywords': ['前端', 'Web', 'H5'],
    },
    'test': {
        'label': '测试',
        'triggers': ['测试', 'qa', '质量'],
        'keywords': ['测试', 'QA'],
    },
    'product': {
        'label': '产品',
        'triggers': ['产品经理', '产品设计', 'pm'],
        'keywords': ['产品经理', '产品'],
    },
}


def load_config(path=None):
    """读 config.json（技术参数）。"""
    path = path or CONFIG_PATH
    cfg = dict(CONFIG_DEFAULTS)
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            user = json.load(f)
        if not isinstance(user, dict):
            raise ValueError('config.json 必须是对象')
        cfg.update(user)
    return cfg


def load_profile(path=None, quiet=False):
    """读 profile.json（求职意图）。不存在返回 None。"""
    path = path or PROFILE_PATH
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    p = dict(PROFILE_DEFAULTS)
    p.update(data)
    return p


def save_profile(profile, path=None):
    path = path or PROFILE_PATH
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    return path


def require_profile():
    """需要画像的脚本统一入口：缺了就打印引导并返回 None。"""
    p = load_profile()
    if p is None:
        print('[NEED_PROFILE] 还没有求职画像，先做一次需求采集：', flush=True)
        print('    python scripts/intake.py --text "你的原话"', flush=True)
        print('    或运行 python scripts/intake.py 查看引导', flush=True)
    return p


def expand_directions(directions):
    """把「AI应用开发」这类口语方向，展开成标题关键词集合。"""
    out = []
    for d in directions or []:
        low = str(d).lower().strip()
        matched = False
        for spec in DIRECTION_MAP.values():
            if any(t in low for t in spec['triggers']) or low == spec['label'].lower():
                for kw in spec['keywords']:
                    if kw not in out:
                        out.append(kw)
                matched = True
        if not matched and d and d not in out:
            out.append(str(d))
    return out


def hr(title):
    print('\n' + '=' * 52, flush=True)
    print('  %s' % title, flush=True)
    print('=' * 52, flush=True)
