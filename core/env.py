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
CAND_PATH = os.path.join(ASSETS, 'candidates.json')
LOG_PATH = os.path.join(ASSETS, 'greet_log.jsonl')
# 最近一次抓取实际看到的岗位链接。筛选默认只用这一批，避免旧数据混进清单。
LAST_CRAWL_PATH = os.path.join(ASSETS, 'last_crawl.json')
# 边爬边投的进度：还剩哪些批次、当前待发送的清单。
PIPELINE_PATH = os.path.join(ASSETS, 'pipeline_state.json')

# 日志里算「已经处理完」的状态：真发出去了，或者之前就聊过。
# 被熔断拦下（blocked）、未确认送达（unconfirmed）、语言跳过（skip_lang）等
# 都不算，下次还会重新进入清单。
SETTLED_STATUSES = ('sent', 'already')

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
    "search_keywords": [],       # 手动指定的搜索词，非空时覆盖词库给出的搜索词
    "exclude_headhunter": False,  # 默认不排除，由用户决定
    "platforms": [],             # 投递平台列表（boss / liepin）；空 = 执行时选择
    "raw_text": "",
}

# 支持的招聘平台
PLATFORMS = ('boss', 'liepin')
PLATFORM_NAMES = {'boss': 'BOSS 直聘', 'liepin': '猎聘'}
PLATFORM_SHORT = {'boss': 'BOSS', 'liepin': '猎聘'}

_PLATFORM_ALIAS = {
    'boss': ('boss',),
    'boss直聘': ('boss',),
    'zhipin': ('boss',),
    '直聘': ('boss',),
    '1': ('boss',),
    'liepin': ('liepin',),
    '猎聘': ('liepin',),
    '猎聘网': ('liepin',),
    'lp': ('liepin',),
    '2': ('liepin',),
    'all': PLATFORMS,
    'both': PLATFORMS,
    '全部': PLATFORMS,
    '全平台': PLATFORMS,
    '都投': PLATFORMS,
    '两个都投': PLATFORMS,
    '两个平台': PLATFORMS,
    '3': PLATFORMS,
}


def parse_platforms(raw):
    """把用户输入（字符串或列表）规范化为去重且保序的平台列表。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        tokens = [t.strip() for t in raw.replace('，', ',').replace('、', ',').replace('+', ',').replace('/', ',').replace(' ', ',').split(',') if t.strip()]
    elif isinstance(raw, (list, tuple, set)):
        tokens = [str(t).strip() for t in raw if str(t).strip()]
    else:
        return []

    selected = set()
    for tok in tokens:
        key = tok.lower().replace(' ', '')
        mapped = _PLATFORM_ALIAS.get(key)
        if mapped:
            selected.update(mapped)
            continue
        # 支持如「boss和猎聘」的连续中文输入
        if 'boss' in key or '直聘' in key or 'zhipin' in key:
            selected.add('boss')
        if 'liepin' in key or '猎聘' in key:
            selected.add('liepin')
        if any(k in key for k in ('全部', '都投', '全平台', '两个')):
            selected.update(PLATFORMS)

    return [p for p in PLATFORMS if p in selected]


def platform_label(p):
    """返回平台完整中文名称。"""
    return PLATFORM_NAMES.get(p, str(p))


def platform_short(p):
    """返回平台简短中文标签。"""
    return PLATFORM_SHORT.get(p, str(p))


def infer_platform(url):
    """根据岗位链接识别所属平台。"""
    if 'liepin.com' in (url or '').lower():
        return 'liepin'
    return 'boss'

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

# ==================== 岗位词库 ====================
# 方向的搜索词与标题规则统一来自 core/roles.json（见 role_library.py）。
# 画像里存的是用户说的方向原话，例如「AI产品经理」，运行时再展开。

def direction_specs(profile):
    """画像里每个方向 → 词库规则（搜索词、标题需含、标题排除）。"""
    from role_library import library
    lib = library()
    return [lib.resolve(d) for d in (profile.get('directions') or []) if str(d).strip()]


def search_units(profile):
    """抓取单元：[(方向名, [搜索词…]), …]。

    画像里填了 search_keywords 时以它为准（用户或 Agent 手动指定的搜索词），
    否则按每个方向在词库里的搜索词来。
    """
    custom = [k.strip() for k in (profile.get('search_keywords') or []) if str(k).strip()]
    if custom:
        return [('自定义搜索词', custom)]
    units = []
    for spec in direction_specs(profile):
        if spec['queries']:
            units.append((spec['label'], list(spec['queries'])))
    return units


def all_queries(profile):
    out = []
    for _label, qs in search_units(profile):
        for q in qs:
            if q not in out:
                out.append(q)
    return out


def title_matches(specs, title):
    """标题是否符合任意一个方向；没有方向时一律放行。"""
    if not specs:
        return True
    from role_library import RoleLibrary
    return any(RoleLibrary.title_ok(s, title) for s in specs)


def crawl_filters(profile):
    """按身份自动带上 BOSS 的搜索筛选，在源头少抓不相关的岗位。

    只看 job_types：
      · 只要校招，或校招 + 实习 → 经验 = 在校生 / 应届生
      · 只要实习                → 工作类型 = 实习
      · 包含社招                → 不加（社招的经验年限因人而异）
    返回 {crawl.py 的参数名: [取值…]}
    """
    types = set(effective_job_types(profile))
    if 'social' in types:
        return {}
    if types == {'intern'}:
        return {'job_type': ['实习']}
    return {'experience': ['在校生', '应届生']}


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


def hr(title):
    print('\n' + '=' * 52, flush=True)
    print('  %s' % title, flush=True)
    print('=' * 52, flush=True)


def settled_links():
    """投递日志里已经处理完的链接（见 SETTLED_STATUSES）。"""
    done = set()
    if os.path.isfile(LOG_PATH):
        with open(LOG_PATH, encoding='utf-8') as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                if r.get('status') in SETTLED_STATUSES and r.get('url'):
                    done.add(r['url'])
    return done


def load_last_crawl():
    """最近一次抓取的清单：{'time': ..., 'units': [...], 'links': [...]}；没有返回 None。"""
    if not os.path.isfile(LAST_CRAWL_PATH):
        return None
    try:
        with open(LAST_CRAWL_PATH, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None
