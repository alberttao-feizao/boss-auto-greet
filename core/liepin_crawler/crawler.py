#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""猎聘抓取引擎：列表翻页监听、数据映射、去重落盘、可选详情回填。

顶层仅依赖标准库与本包 config，浏览器（DrissionPage）在 crawl_cli 内部按需导入。
"""

import csv
import json
import math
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
                           salary=None, scale=None, exclude_headhunter=False,
                           job_types=None):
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
    ptypes = {x.strip() for x in (job_types or []) if x and x.strip()}

    if jtypes or exps:
        if jtypes == ['实习']:
            params['workYearCode'] = '2'
        elif exps and all(e in ('在校生', '应届生') for e in exps):
            # 只有未携带混合岗位类型（如校招+实习）时才在源头限死应届生
            if not ptypes or ptypes == {'campus'}:
                params['workYearCode'] = '1'
        elif len(exps) == 1 and exps[0] in WORK_YEAR_MAP:
            params['workYearCode'] = WORK_YEAR_MAP[exps[0]]
    elif ptypes == {'campus'}:
        params['workYearCode'] = '1'
    elif ptypes == {'intern'}:
        params['workYearCode'] = '2'

    sals = [s for s in (salary or []) if s in SALARY_MAP]
    if len(sals) == 1:
        params['salaryCode'] = SALARY_MAP[sals[0]]

    scales = [s for s in (scale or []) if s in SCALE_MAP]
    if len(scales) == 1:
        params['compScale'] = SCALE_MAP[scales[0]]

    if exclude_headhunter:
        params['jobKind'] = '2'

    return params


def resolve_liepin_filter_passes(degrees=None, experience=None, job_type=None,
                                 salary=None, scale=None, exclude_headhunter=False,
                                 job_types=None):
    """生成猎聘单个 (词/公司, 城市) 单元的抓取子查询序列：[(标签, filters), ...]。

    猎聘的 workYearCode 仅支持单值且同时选校招+实习时若不传该参数会混入大量社招。
    因此未手动传参且画像同时含 campus 与 intern（不含 social）时，拆成应届生 + 实习生两遍抓取；
    其余情况保持单遍。
    """
    base = resolve_liepin_filters(
        degrees=degrees,
        experience=experience,
        job_type=job_type,
        salary=salary,
        scale=scale,
        exclude_headhunter=exclude_headhunter,
        job_types=job_types,
    )
    ptypes = {x.strip() for x in (job_types or []) if x and x.strip()}
    if not (experience or job_type) and ptypes == {'campus', 'intern'}:
        return [
            ('应届生', {**base, 'workYearCode': '1'}),
            ('实习生', {**base, 'workYearCode': '2'}),
        ]
    return [('', base)]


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


def _process_cards(cards, file_path, existing_links, csv_writer, run_seen=None,
                   max_items=None, unit_seen=None):
    written = skipped = run_dups = processed = 0
    for card in cards:
        if max_items is not None and processed >= max_items:
            break
        row = card_to_row(card)
        link = row['link']
        if not link:
            continue
        if unit_seen is not None:
            if link in unit_seen:
                continue
            unit_seen.add(link)
        processed += 1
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


def _decode_packet_body(body):
    """兼容 dict、str、bytes 三种响应体格式。"""
    if isinstance(body, dict):
        return body
    if isinstance(body, bytes):
        try:
            body = body.decode('utf-8', 'ignore')
        except Exception:
            return None
    if isinstance(body, str):
        text = body.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def _wait_job_cards_ex(dp, timeout=12):
    """等真正带职位列表的搜索接口，返回 (jobCardList, pagination, got_packet)。

    同一个搜索页会连发两个名字相近的请求：先 `pc-search-job-cond-init`（筛选项初始化，
    没有职位列表），再 `pc-search-job`（真正的列表，含 jobCardList）。
    这里按「包里有没有 jobCardList」筛选，并区分「接口返回空列表（got_packet=True）」
    与「超时未收到有效包（got_packet=False）」。
    """
    deadline = time.time() + timeout
    while True:
        left = deadline - time.time()
        if left <= 0:
            return [], {}, False
        pkt = dp.listen.wait(timeout=left)
        if not pkt:
            return [], {}, False
        raw_body = getattr(getattr(pkt, 'response', None), 'body', None)
        body = _decode_packet_body(raw_body)
        if not isinstance(body, dict) or body.get('flag') != 1:
            continue
        inner = body.get('data') or {}
        cards = (inner.get('data') or {}).get('jobCardList')
        if isinstance(cards, list):
            return cards, (inner.get('pagination') or {}), True


def _wait_job_cards(dp, timeout=12):
    """等真正带职位列表的那个搜索接口，返回 (jobCardList, pagination)。"""
    cards, pagination, _got = _wait_job_cards_ex(dp, timeout=timeout)
    return cards, pagination


def _advance_page(dp):
    """在当前搜索结果页触发下一页请求（调用前需已开启 listen）。

    猎聘在线同时存在两套搜索前端，URL 的 currentPage 均无法直接驱动翻页：
      · v2（登录态分栏）：滚动独立容器 #lp-search-job-list 触发哨兵加载下一页；
      · v1（未登录分页）：点击 .list-pagination-box .ant-pagination-next。
    返回 'v2' / 'v1'，无法继续翻页时返回 None。
    """
    try:
        v2_box = dp.ele('css:#lp-search-job-list', timeout=1.5)
    except Exception:
        v2_box = None
    if v2_box:
        try:
            dp.run_js(
                'var box=document.getElementById("lp-search-job-list");'
                'if(box){box.scrollTop=box.scrollHeight;}'
                'var s=document.querySelector("#lp-search-job-list .job-list-sentinel");'
                'if(s && s.scrollIntoView){s.scrollIntoView({block:"end"});}'
            )
            return 'v2'
        except Exception:
            return None

    try:
        nxt = dp.ele('css:.list-pagination-box .ant-pagination-next', timeout=1.0)
    except Exception:
        nxt = None
    if nxt:
        try:
            cls = nxt.attr('class') or ''
            aria_disabled = (nxt.attr('aria-disabled') or '').lower()
            if 'ant-pagination-disabled' in cls or aria_disabled == 'true':
                return None
            nxt.click()
            return 'v1'
        except Exception:
            return None

    return None


def _should_stop_pagination(expected_page, pagination):
    """根据返回分页信息判断是否停止继续翻页，返回 (stop, reason)。

    不检查 hasNext（猎聘实网该字段恒为 False）。
    """
    pag = pagination if isinstance(pagination, dict) else {}
    cur = pag.get('currentPage')
    if cur is not None:
        try:
            if int(cur) != expected_page:
                return True, '页码未前进（期望 %d，返回 %s）' % (expected_page, cur)
        except (TypeError, ValueError):
            pass
    try:
        total_page = int(pag.get('totalPage') or 0)
    except (TypeError, ValueError):
        total_page = 0
    if total_page and expected_page + 1 >= total_page:
        return True, '已到末页'
    return False, ''


def crawl_cli(mode, terms, cities, count_limit=60, with_detail=False,
              degrees=None, extra=None, exclude_headhunter=False, manifest=None,
              job_types=None):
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
    passes = resolve_liepin_filter_passes(
        degrees=degrees,
        experience=extra.get('-e'),
        job_type=extra.get('-j'),
        salary=extra.get('-s'),
        scale=extra.get('--scale'),
        exclude_headhunter=exclude_headhunter,
        job_types=job_types,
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
                unit_seen = set()

                with open(file_path, 'a', encoding=ENCODING, newline='') as f:
                    csv_writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)

                    for pass_idx, (pass_label, pass_filters) in enumerate(passes):
                        if count_limit and len(unit_seen) >= count_limit:
                            print('\n已达到数量限制 %d 条' % count_limit, flush=True)
                            break

                        left_passes = len(passes) - pass_idx
                        pass_budget = math.ceil((count_limit - len(unit_seen)) / left_passes) if count_limit else None
                        pass_processed = 0
                        consecutive_timeout = 0
                        page = 0

                        if pass_label:
                            budget_note = ('，预算 %d 条' % pass_budget) if pass_budget is not None else ''
                            print('\n[猎聘 · %s] 开始抓取%s' % (pass_label, budget_note), flush=True)

                        while page < MAX_PAGES:
                            if pass_budget is not None and pass_processed >= pass_budget:
                                break

                            dp.listen.start('pc-search-job')
                            try:
                                if page == 0:
                                    url = build_search_url(term, city_code, page=0, filters=pass_filters)
                                    print('\n[第1页] 访问: %s' % url, flush=True)
                                    dp.get(url)
                                else:
                                    mode_pg = _advance_page(dp)
                                    if not mode_pg:
                                        print('\n[第%d页] 页面没有更多分页控件，结束当前子查询' % (page + 1), flush=True)
                                        break
                                    print('\n[第%d页] 触发翻页（%s）...' % (page + 1, mode_pg), flush=True)
                                cards, pagination, got_packet = _wait_job_cards_ex(dp, timeout=12)
                            finally:
                                try:
                                    dp.listen.stop()
                                except Exception:
                                    pass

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

                            if not got_packet:
                                consecutive_timeout += 1
                                if consecutive_timeout >= 2:
                                    print('[第%d页] 连续两次未收到搜索响应，结束当前子查询' % (page + 1), flush=True)
                                    break
                                print('[第%d页] 未收到搜索响应，等待后重试当前页...' % (page + 1), flush=True)
                                sleep_config.sleep('retry')
                                continue

                            consecutive_timeout = 0
                            if not cards:
                                print('[第%d页] 接口返回 0 条职位，结束当前子查询' % (page + 1), flush=True)
                                break

                            before_unit = len(unit_seen)
                            remaining_budget = (pass_budget - pass_processed) if pass_budget is not None else None
                            written, skipped, run_dups = _process_cards(
                                cards, file_path, existing_links, csv_writer, run_seen,
                                max_items=remaining_budget, unit_seen=unit_seen,
                            )
                            delta = len(unit_seen) - before_unit
                            pass_processed += delta
                            written_unit += written
                            total_written += written
                            total_skipped += skipped
                            total_run_dups += run_dups

                            print('[第%d页] 获取到 %d 条，纳入 %d 条（新写 %d 条，跳过 %d 条重复）'
                                  % (page + 1, len(cards), delta, written, skipped), flush=True)

                            if pass_budget is not None and pass_processed >= pass_budget:
                                print('[已达子批上限 %d 条]' % pass_budget, flush=True)
                                break

                            if should_skip_remaining_pages(len(cards), run_dups):
                                print('[第%d页] 本页重复率过高，跳过剩余分页' % (page + 1), flush=True)
                                break

                            stop, reason = _should_stop_pagination(page, pagination)
                            if stop:
                                if reason != '已到末页':
                                    print('[第%d页] %s，结束当前子查询' % (page + 1, reason), flush=True)
                                break

                            page += 1
                            sleep_config.sleep('page')

                        if pass_idx + 1 < len(passes) and (not count_limit or len(unit_seen) < count_limit):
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
