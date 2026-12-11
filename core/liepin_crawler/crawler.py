#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""猎聘抓取引擎：列表翻页监听、数据映射、去重落盘、可选详情回填。

顶层仅依赖标准库与本包 config，浏览器（DrissionPage）在 crawl_cli 内部按需导入。
"""

import csv
import json
import os
import time
import urllib.parse

from .config import (
    CITY_CODES, CSV_FIELDS, DUP_PAGE_MIN_LINKS, DUP_PAGE_RATIO,
    EDU_MAP, ENCODING, MAX_PAGES, SALARY_MAP, SCALE_MAP, WORK_YEAR_MAP,
    output_path,
)

DEGREE_PREFIXES = ('博士', '硕士', '本科', '大专', '中专/中技', '中专', '高中', '初中及以下', '学历不限')


def normalize_degree(raw):
    """把猎聘「统招本科」「本科及以上」等文案规范为标准学历词；空串原样返回。"""
    s = (raw or '').strip()
    if not s:
        return ''
    if '统招本科' in s:
        return '本科'
    for deg in DEGREE_PREFIXES:
        if deg in s:
            return '中专/中技' if deg == '中专' else deg
    return s


def clean_job_url(url, job_id='', job_kind=''):
    """清理追踪参数，并在缺少 link 时按 jobId / jobKind 兜底拼出详情页链接。"""
    u = (url or '').strip()
    if u:
        return u.split('?', 1)[0]
    jid = str(job_id or '').strip()
    if not jid:
        return ''
    if str(job_kind) == '1':
        return 'https://www.liepin.com/a/%s.shtml' % jid
    return 'https://www.liepin.com/job/%s.shtml' % jid


def card_to_row(card):
    """把 pc-search-job 返回的单条 jobCardList 项转换为标准 CSV 行字典。"""
    job = card.get('job') or {}
    comp = card.get('comp') or {}
    recruiter = card.get('recruiter') or {}

    link = clean_job_url(
        job.get('link') or job.get('pcLink') or '',
        job.get('jobId', ''),
        job.get('jobKind', ''),
    )

    dq = (job.get('dq') or '').strip()
    if '-' in dq:
        city, district = dq.split('-', 1)
    else:
        city, district = dq, ''

    campus_kind = (job.get('campusJobKind') or '').strip()
    work_years = (job.get('requireWorkYears') or '').strip()
    if '应届' in campus_kind or '在校' in campus_kind:
        exp = '在校/应届'
    elif '实习' in campus_kind:
        exp = '实习'
    else:
        exp = work_years

    job_kind = str(job.get('jobKind') or '').strip()
    proxy = '是' if job_kind == '1' else ('否' if job_kind else '')
    im_status = recruiter.get('imStatus')
    hr_online = '' if im_status is None else ('是' if im_status else '否')

    labels = job.get('labels') or []
    skills_str = ' '.join(str(x).strip() for x in labels if str(x).strip())

    return {
        'link': link,
        '职位': (job.get('title') or '').strip(),
        '城市': city.strip(),
        '区域': district.strip(),
        '商圈': '',
        '地址': '',
        '公司': (comp.get('compName') or '').strip(),
        '薪资': (job.get('salary') or '').strip(),
        '经验': exp,
        '学历': normalize_degree(job.get('requireEduLevel') or ''),
        '领域': (comp.get('compIndustry') or '').strip(),
        '性质': (comp.get('compStage') or '').strip(),
        '规模': (comp.get('compScale') or '').strip(),
        '技能标签': skills_str,
        '福利标签': '',
        '位置': '',
        '岗位要求和职责': '',
        '公司信息': '',
        '已失效': '',
        '代招': proxy,
        'HR活跃度': (recruiter.get('imShowText') or '').strip(),
        'HR在线': hr_online,
        'HR职位': (recruiter.get('recruiterTitle') or '').strip(),
        'HR姓名': (recruiter.get('recruiterName') or '').strip(),
        'HR公司': '',
    }


def resolve_liepin_filters(degrees=None, experience=None, job_type=None,
                           salary=None, scale=None, exclude_headhunter=False):
    """把通用筛选条件翻译为猎聘 URL 查询参数。

    猎聘的 workYearCode 与 eduLevel 在搜索 URL 中仅支持单值；
    存在多值（例如校招+实习、本科+硕士）时不写进 URL，留给 shortlist.py 精筛。
    """
    params = {}

    degs = [d for d in (degrees or []) if d in EDU_MAP]
    if len(degs) == 1:
        params['eduLevel'] = EDU_MAP[degs[0]]

    jtypes = [x.strip() for x in (job_type or []) if x.strip()]
    exps = [x.strip() for x in (experience or []) if x.strip()]
    if jtypes == ['实习']:
        params['workYearCode'] = '2'
    elif exps and all(e in ('在校生', '应届生') for e in exps):
        params['workYearCode'] = '1'
    elif len(exps) == 1 and exps[0] in WORK_YEAR_MAP:
        params['workYearCode'] = WORK_YEAR_MAP[exps[0]]

    sals = [s for s in (salary or []) if s in SALARY_MAP]
    if len(sals) == 1:
        params['salaryCode'] = SALARY_MAP[sals[0]]

    scales = [s for s in (scale or []) if s in SCALE_MAP]
    if len(scales) == 1:
        params['compScale'] = SCALE_MAP[scales[0]]

    if exclude_headhunter:
        params['jobKind'] = '2'

    return params


def build_search_url(query, city_code, page=0, filters=None):
    """构造猎聘搜索页 URL（currentPage 从 0 开始）。"""
    qs = [
        ('key', query),
        ('dq', city_code),
        ('city', city_code),
        ('currentPage', str(page)),
    ]
    for k, v in (filters or {}).items():
        if v:
            qs.append((k, str(v)))
    return 'https://www.liepin.com/zhaopin/?' + urllib.parse.urlencode(qs)


def should_skip_remaining_pages(page_size, run_dups):
    """本页跨关键词重复达到阈值时提前结束当前关键词翻页。"""
    if page_size < DUP_PAGE_MIN_LINKS:
        return False
    return (run_dups / page_size) >= DUP_PAGE_RATIO


def _init_csv(file_path):
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    if not os.path.exists(file_path):
        with open(file_path, 'w', encoding=ENCODING, newline='') as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()


def _load_existing_links(file_path):
    links = set()
    if os.path.exists(file_path):
        try:
            with open(file_path, 'r', encoding=ENCODING) as f:
                for row in csv.DictReader(f):
                    if row.get('link'):
                        links.add(row['link'])
        except Exception:
            pass
    return links


def _write_manifest(path, units, links):
    """把本轮实际看到的岗位链接写盘，供 shortlist.py 只筛这一批。

    必须用不带 BOM 的 utf-8：CSV 用 utf-8-sig 是为了 Excel 双击不乱码，但这份 JSON 是给
    env.load_last_crawl() 读的，BOM 会让 json.load 直接抛错，筛选静默退回「全部历史数据」。
    """
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({
                'time': time.strftime('%Y-%m-%d %H:%M'),
                'platform': 'liepin',
                'units': units,
                'links': sorted(links),
            }, f, ensure_ascii=False, indent=1)
    except OSError as e:
        print('[警告] 写入抓取清单失败: %s' % e, flush=True)


def _process_cards(cards, file_path, existing_links, csv_writer, run_seen=None):
    written = skipped = run_dups = 0
    for card in cards:
        row = card_to_row(card)
        link = row['link']
        if not link:
            continue
        seen_this_run = (run_seen is not None) and (link in run_seen)
        if seen_this_run:
            run_dups += 1
        if link in existing_links or seen_this_run:
            skipped += 1
            if run_seen is not None:
                run_seen.add(link)
            continue
        csv_writer.writerow(row)
        existing_links.add(link)
        if run_seen is not None:
            run_seen.add(link)
        written += 1
    return written, skipped, run_dups


def _backfill_details(dp, file_path, sleep_config, liepin_ui):
    """可选：回填新抓取岗位的 JD 正文。"""
    if not os.path.exists(file_path):
        return 0
    with open(file_path, 'r', encoding=ENCODING) as f:
        rows = list(csv.DictReader(f))
    targets = [r for r in rows if r.get('link') and not (r.get('岗位要求和职责') or '').strip()]
    if not targets:
        return 0
    print('\n正在补充猎聘 %d 个岗位 JD...' % len(targets), flush=True)
    ok = 0
    for i, row in enumerate(targets, 1):
        try:
            dp.get(row['link'])
            time.sleep(1.8)
            if liepin_ui.login_lost(dp) or liepin_ui.page_risky(dp):
                print('  [WARN] 详情采集触发登录/风控，提前结束详情补充', flush=True)
                break
            jd = liepin_ui.read_jd(dp)
            if jd:
                row['岗位要求和职责'] = jd
                ok += 1
        except Exception as exc:
            print('  [WARN] 详情读取失败: %s' % exc, flush=True)
        if i % sleep_config.detail_batch == 0:
            sleep_config.sleep('batch')
        else:
            sleep_config.sleep('detail')
    with open(file_path, 'w', encoding=ENCODING, newline='') as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    return ok


def _wait_job_cards(dp, timeout=12):
    """等真正带职位列表的那个搜索接口，返回 (jobCardList, pagination)。

    同一个搜索页会连发两个名字相近的请求：先 `pc-search-job-cond-init`（筛选项初始化，
    没有职位列表），再 `pc-search-job`（真正的列表，含 jobCardList）。只取第一个命中的
    包会拿到 cond-init，jobCardList 恒为空，整批岗位被误判成「无数据」。
    所以这里按「包里有没有 jobCardList」筛，而不是按 URL 是否命中。
    """
    deadline = time.time() + timeout
    while True:
        left = deadline - time.time()
        if left <= 0:
            return [], {}
        pkt = dp.listen.wait(timeout=left)
        if not pkt:
            return [], {}
        body = getattr(getattr(pkt, 'response', None), 'body', None)
        if not isinstance(body, dict) or body.get('flag') != 1:
            continue
        inner = body.get('data') or {}
        cards = (inner.get('data') or {}).get('jobCardList')
        if isinstance(cards, list):
            return cards, (inner.get('pagination') or {})


def crawl_cli(mode, terms, cities, count_limit=60, with_detail=False,
              degrees=None, extra=None, exclude_headhunter=False, manifest=None):
    """执行猎聘抓岗流程。退出码约定：0 完成 / 2 参数错误 / 3 需重新登录 / 4 风控拦截。"""
    from DrissionPage import WebPage
    from boss_crawler.config import co, sleep_config
    import liepin_ui

    city_pairs = []
    for c in (cities or []):
        name = '全国' if c in ('全国', '不限') else c.strip()
        code = CITY_CODES.get(name)
        if not code:
            print('[WARN] 猎聘暂不支持城市「%s」，已跳过' % c, flush=True)
            continue
        city_pairs.append((name, code))
    if not city_pairs:
        print('[ERROR] 猎聘没有可用的目标城市', flush=True)
        return 2

    extra = extra or {}
    filters = resolve_liepin_filters(
        degrees=degrees,
        experience=extra.get('-e'),
        job_type=extra.get('-j'),
        salary=extra.get('-s'),
        scale=extra.get('--scale'),
        exclude_headhunter=exclude_headhunter,
    )

    dp = WebPage(chromium_options=co)
    run_seen = set()
    unit_names = ['%s·%s' % (t, c[0]) for t in terms for c in city_pairs]
    _write_manifest(manifest, unit_names, run_seen)

    try:
        print('\n[登录检测] 正在打开猎聘搜索页...', flush=True)
        dp.get(liepin_ui.JOBS_URL)
        time.sleep(2.0)
        ok, info = liepin_ui.probe_login(dp)
        if not ok:
            print('[状态] %s' % info, flush=True)
            print('[LOGIN_NEEDED] 未检测到猎聘登录态。请先运行 python scripts/login.py --platform liepin', flush=True)
            dp.quit()
            return 3
        print('[OK] 猎聘登录状态已确认，开始爬取...', flush=True)

        total_written = total_skipped = total_run_dups = 0
        for term in terms:
            for city_name, city_code in city_pairs:
                print('\n' + '=' * 50, flush=True)
                print('正在爬取 [猎聘]: %s - %s' % (term, city_name), flush=True)
                print('=' * 50, flush=True)

                file_path = output_path('company' if mode == 'company' else 'custom', term, city_name)
                _init_csv(file_path)
                existing_links = _load_existing_links(file_path)

                written_unit = 0
                consecutive_empty = 0
                page = 0

                with open(file_path, 'a', encoding=ENCODING, newline='') as f:
                    csv_writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)

                    while page < MAX_PAGES:
                        if count_limit and written_unit >= count_limit:
                            print('\n已达到数量限制 %d 条' % count_limit, flush=True)
                            break

                        url = build_search_url(term, city_code, page=page, filters=filters)
                        print('\n[第%d页] 访问: %s' % (page + 1, url), flush=True)

                        dp.listen.start('pc-search-job')
                        dp.get(url)
                        cards, pagination = _wait_job_cards(dp, timeout=12)
                        dp.listen.stop()

                        if liepin_ui.login_lost(dp):
                            print('[LOGIN_NEEDED] 猎聘抓取途中登录失效，已停止。', flush=True)
                            _write_manifest(manifest, unit_names, run_seen)
                            dp.quit()
                            return 3

                        if liepin_ui.page_risky(dp):
                            print('[BREAK] 猎聘触发验证码或风控拦截，已停止。', flush=True)
                            _write_manifest(manifest, unit_names, run_seen)
                            dp.quit()
                            return 4

                        if not cards:
                            consecutive_empty += 1
                            if consecutive_empty >= 2:
                                print('[第%d页] 连续无数据，结束当前批次' % (page + 1), flush=True)
                                break
                            print('[第%d页] 暂无数据，等待重试...' % (page + 1), flush=True)
                            sleep_config.sleep('retry')
                            page += 1
                            continue

                        consecutive_empty = 0
                        written, skipped, run_dups = _process_cards(
                            cards, file_path, existing_links, csv_writer, run_seen
                        )
                        written_unit += written
                        total_written += written
                        total_skipped += skipped
                        total_run_dups += run_dups

                        print('[第%d页] 获取到 %d 条，写入 %d 条（跳过 %d 条重复）'
                              % (page + 1, len(cards), written, skipped), flush=True)

                        if should_skip_remaining_pages(len(cards), run_dups):
                            print('[第%d页] 本页重复率过高，跳过剩余分页' % (page + 1), flush=True)
                            break

                        total_page = int(pagination.get('totalPage') or 0)
                        has_next = pagination.get('hasNext')
                        if (total_page and page + 1 >= total_page) or (has_next is False):
                            break

                        page += 1
                        sleep_config.sleep('page')

                if with_detail and written_unit > 0:
                    _backfill_details(dp, file_path, sleep_config, liepin_ui)

        dp.quit()
        _write_manifest(manifest, unit_names, run_seen)
        print('\n[猎聘爬取完成] 写入 %d 条 ｜ 跳过重复 %d 条 ｜ 跨关键词重复 %d 条'
              % (total_written, total_skipped, total_run_dups), flush=True)
        return 0
    except Exception as exc:
        print('[ERROR] 猎聘抓取异常: %s' % exc, flush=True)
        _write_manifest(manifest, unit_names, run_seen)
        try:
            dp.quit()
        except Exception:
            pass
        return 2
