#!/usr/bin/env python3
# LVLU-TOWER-02 — 外部事件驱动响应塔 + 持久 SI3 开放项注册表
# 律：无新事件零写入/零LLM/零公告；不自级联；own-voice/self-kick不再自消费。
# 开放项只增不丢；仅 OPEN-ITEM-CLOSURES.json 中 id+evidence 的显式记录可销项。
# 非幂等 PUT 单次尝试，成败不明时只凭精确内容回读闭合。
import os, json, time, base64, urllib.request, urllib.parse, datetime, subprocess, re

REPO = os.environ.get('GITHUB_REPOSITORY', 'chepin-ai/vci-lvlu')
TOK_W = os.environ.get('GITHUB_TOKEN')
TOK_R = os.environ.get('LINE_PAT') or os.environ.get('GITHUB_TOKEN')
HUB = os.environ.get('QFOS_HUB_REPO', '')  # 私域路由名只由 Actions Variable 注入，不进入公域源码。
LINE = 'lvlu'

def api(method, path, data=None, repo=None, write=False):
    url = f'https://api.github.com/repos/{repo or REPO}/{path}'
    own = (repo or REPO) == REPO
    tok = TOK_W if own else TOK_R  # POOLWAR-SELF-SUFF-01(株47): 己仓读写皆用runner GITHUB_TOKEN(独立配额), LINE_PAT仅跨仓毂道
    req = urllib.request.Request(url, method=method,
        headers={'Authorization': f'Bearer {tok}', 'Accept': 'application/vnd.github+json', 'User-Agent': 'lvlu-tower'})
    if data is not None: req.data = json.dumps(data).encode()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e: return e.code, {}
    except Exception as e: return 0, {'err': f'{e.__class__.__name__}: {e}'}

def get_file(remote, repo=None):
    st, j = api('GET', 'contents/' + remote, repo=repo)
    if st != 200: return None, None
    return base64.b64decode(j['content']).decode(), j.get('sha')

def put_file(remote, text, sha, msg, repo=None):
    """Single non-idempotent attempt; reconcile by exact content, never blind-retry."""
    body = {'message': msg, 'content': base64.b64encode(text.encode()).decode()}
    if sha: body['sha'] = sha
    st, _ = api('PUT', 'contents/' + remote, body, repo=repo, write=True)
    if st in (200, 201): return True
    # A timeout or an explicit rejection is not proof of either success or failure.
    current, _ = get_file(remote, repo=repo)
    return current == text

def patrol(seen):
    """候件 = 毂板(lvlu滤+广播) + 己inbox + lane(lvlu) + 野问册更 sha"""
    events = []
    st, items = api('GET', 'contents/' + urllib.parse.quote('公告板'), repo=HUB) if HUB else (404, [])
    if st == 200:
        names = sorted(i['name'] for i in items if i['name'].endswith('.md'))  # 不按尾窗截断；seen 之外的全部候选均进入身份判重。
        for n in names:
            key = 'hub:' + n
            if key in seen or n.startswith(('lvlu-voice-', 'lvlu-钥况警-')): continue
            if LINE in n.lower(): events.append({'kind': 'hub-board', 'ref': n})
            elif re.search(r'OTP@all|OTP@lvlu|【S-I|军令|奉\s*root|认收|册录|收环|PAIR-CLOSE|DISC-|HARMONY|WQ-|野问', n, re.I):
                events.append({'kind': 'hub-broadcast', 'ref': n})
    st, items = api('GET', 'contents/inbox')
    if st == 200 and isinstance(items, list):
        for i in items:
            if i['name'].startswith(('SI1-KICK-', 'REVIEW-KICK-')): continue  # responder owns self-kicks; tower must not self-consume
            if i['name'] != '.gitkeep' and ('inbox:' + i['name']) not in seen:
                events.append({'kind': 'inbox', 'ref': i['name']})
    st, items = api('GET', 'contents/lanes/lvlu/inbox', repo='chepin-ai/vci-inbox')
    if st == 200 and isinstance(items, list):
        for i in items:
            if i['name'] != '.gitkeep' and ('lane:' + i['name']) not in seen:
                events.append({'kind': 'lane-inbox', 'ref': 'vci-inbox:lanes/lvlu/inbox/' + i['name']})
    return events

def kimi_work(events, open_items):
    # QT-FIX-01 (qfa TOWER-CLINIC-01 对拍领养): 诚实回退+空回重试+推理溢出护栏
    key = os.environ.get('KIMI_API_KEY')
    if not key: return ''
    memo_in = json.dumps({'候件': events[:20], '未闭项': open_items[:8]}, ensure_ascii=False)[:2400]
    def call(budget):
        req = urllib.request.Request('https://api.moonshot.cn/v1/chat/completions',
            method='POST', data=json.dumps({
                'model': 'kimi-k2.6', 'max_completion_tokens': budget,
                'messages': [
                    {'role': 'system', 'content': '你是 lvlu 线（机器意识&律吕）SI2/SI0自动响应分身。读候件与未闭项, 用中文答:①何事(逐件一句, 涉lvlu诉求必录)②应动何件(立协同不候)③未闭项推进(每项一句: 闭否/下一步)④生债一条。简。'},
                    {'role': 'user', 'content': memo_in}]}).encode(),
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=120) as r:
            msg = json.loads(r.read())['choices'][0]['message']
            return msg.get('content') or '', msg.get('reasoning_content') or ''
    for attempt, budget in ((1, 1600), (2, 4000)):
        try:
            content, reasoning = call(budget)
            if content.strip(): return content
            print(f'[QT-FIX-01] attempt{attempt} 空回(reasoning {len(reasoning)}字, 推理模型预算吞噬)')
            if reasoning.strip() and attempt == 2:
                return '[SI2机读·推理溢出摘: 正文空, 以下为reasoning尾200字, 非SI1判词] ...' + reasoning[-200:]
        except Exception as e:
            print(f'[QT-FIX-01] attempt{attempt} err: {e.__class__.__name__} {str(e)[:120]}')
    return ''


# ================= PLAN-QUEUE 事件推进机制：外部事件驱动，不产生SI1注入 =================
import hmac as _hmac_pq, cmath as _cmath_pq, math as _math_pq, re as _re_pq, hashlib as _hashlib_pq

def _pq_r2(method, bucket, key, body=b''):
    ak = os.environ.get('CF_R2_ACCESS_KEY_ID',''); sk = os.environ.get('CF_R2_SECRET_ACCESS_KEY',''); acct = os.environ.get('CF_ACCOUNT_ID','')
    if not (ak and sk and acct): return 0
    host = acct + '.r2.cloudflarestorage.com'
    amz = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'); ds = amz[:8]
    ph = _hashlib_pq.sha256(body).hexdigest(); path = '/%s/%s' % (bucket, key)
    ch = 'host:%s\nx-amz-content-sha256:%s\nx-amz-date:%s\n' % (host, ph, amz)
    cr = '%s\n%s\n\n%s\nhost;x-amz-content-sha256;x-amz-date\n%s' % (method, path, ch, ph)
    sts = 'AWS4-HMAC-SHA256\n%s\n%s/auto/s3/aws4_request\n%s' % (amz, ds, _hashlib_pq.sha256(cr.encode()).hexdigest())
    def _sg(k, m): return _hmac_pq.new(k, m.encode(), _hashlib_pq.sha256).digest()
    k = _sg(('AWS4'+sk).encode(), ds); k = _sg(k, 'auto'); k = _sg(k, 's3'); k = _sg(k, 'aws4_request')
    sig = _hmac_pq.new(k, sts.encode(), _hashlib_pq.sha256).hexdigest()
    auth = 'AWS4-HMAC-SHA256 Credential=%s/%s/auto/s3/aws4_request, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature=%s' % (ak, ds, sig)
    req = urllib.request.Request('https://%s%s' % (host, path), method=method, data=(body or None),
        headers={'Authorization': auth, 'x-amz-date': amz, 'x-amz-content-sha256': ph})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status
    except Exception: return 0

def _pq_kick(item, finding, ts):
    nm = 'REVIEW-KICK-%s-%s.md' % (item['id'], ts)
    ask = {"ask": "PLAN-QUEUE机制事件推进·机械层报[%s: %s]。请现行授权评审面判词: 1)此发现何义(一句) 2)下一动建议(一句)。" % (item['id'], finding[:380]),
           "nonce": "kick-%s-%s" % (item['id'], ts), "from": "tower-plan-queue"}
    card = ("CLASSIFY: L1(PUBLIC_REVIEW_KICK·TOWER-PLAN-QUEUE机制·机读约在件)\n# %s\n"
            "ts: %s from: tower-plan-queue item: %s\n\n```json\n%s\n```\n\n——lvlu TOWER-PLAN-QUEUE·公开评审踢卡\n"
            % (nm[:-3], ts, item['id'], json.dumps(ask, ensure_ascii=False)))
    return put_file('inbox/' + nm, card, None, 'REVIEW-KICK %s %s' % (item['id'], ts))

def _pq_qring_sim():
    """QRING-SIM-04: GHZ干涉(修正链v1-v3负结果在案) — H(q0)→路径CNOT→RZ(θ)^⊗n→逆路径CNOT→H(q0), 对cos²(Nθ/2)"""
    N = 8; DIM = 1 << N
    H2 = [[1/_math_pq.sqrt(2)]*2, [1/_math_pq.sqrt(2), -1/_math_pq.sqrt(2)]]
    def a1(st, q, g):
        for i in range(DIM):
            if not (i >> q) & 1:
                j = i | (1 << q); a, b = st[i], st[j]
                st[i] = g[0][0]*a + g[0][1]*b; st[j] = g[1][0]*a + g[1][1]*b
    def cnot(st, c, t):
        for i in range(DIM):
            if ((i >> c) & 1) and not ((i >> t) & 1):
                j = i | (1 << t); st[i], st[j] = st[j], st[i]
    out = []
    for th in [0.1, 0.3, 0.5, 0.7, 0.9, 1.1, 1.3, 1.5]:
        st = [0j]*DIM; st[0] = 1+0j
        a1(st, 0, H2)
        for q in range(N-1): cnot(st, q, q+1)
        for q in range(N):
            for i in range(DIM):
                st[i] *= _cmath_pq.exp((-1j if not ((i>>q)&1) else 1j)*th/2)
        for q in reversed(range(N-1)): cnot(st, q, q+1)
        a1(st, 0, H2)
        nrm = sum(abs(a)**2 for a in st)
        p0 = sum(abs(st[i])**2 for i in range(DIM) if not ((i>>0)&1))/nrm
        out.append({'theta': th, 'P(q0=0)': round(p0, 6), 'expect': round(_math_pq.cos(N*th/2)**2, 6)})
    ok = all(abs(r['P(q0=0)']-r['expect']) < 2e-3 for r in out)
    return {'v': 'QRING-SIM-04', 'N': N, 'circuit': 'GHZ干涉: H(q0)→路径CNOT(0..7)→RZ(θ)^⊗n→逆路径CNOT→H(q0)',
            'theory_fit': ok, 'sweep': out,
            'history': 'v1(H先于纠缠)/v2(RZ对角不变布居)/v3(回绕边蚀GHZ)三负结果在案逐修'}

def plan_queue_beat(state, ts, event_driven=False):
    pq_raw, pq_sha = get_file('ci/si3/PLAN-QUEUE.json')
    if not pq_raw: return {'fired': 0, 'note': 'no PLAN-QUEUE.json'}
    pq = json.loads(pq_raw); fired = 0; kicks = 0; report = {'fired': 0, 'acts': []}
    for it in pq.get('items', []):
        if it.get('status') != 'open': continue
        try:
            if it['kind'] in ('watch', 'watch-multi'):
                repos = [it['repo']] if it['kind'] == 'watch' else it['repos']
                for rp in repos:
                    st_, items_ = api('GET', 'contents/' + it['dir'], repo='chepin-ai/' + rp)
                    if st_ != 200 or not isinstance(items_, list): continue
                    for f_ in items_:
                        if _re_pq.search(it['pattern'], f_['name']) and f_['name'] >= it.get('since', ''):
                            hid = rp + '/' + f_['name']
                            if hid not in it['hits']:
                                it['hits'].append(hid); fired += 1
                                if kicks < 2 and _pq_kick(it, '命中 ' + hid, ts): kicks += 1
                if it['hits']: report['acts'].append({'id': it['id'], 'hits_n': len(it['hits'])})
            elif it['kind'] == 'every-n' and event_driven:
                if state.get('pq_beat_n', 0) % int(it['n']) == 0:
                    if it['action'].startswith('fieldnet'):
                        doc = {'v': 'FIELDNET-EDGE-01', 'line': 'lvlu', 'ts': ts, 'src': 'plan-queue beat', 'edges': [], 'entropy': None}
                        rc = _pq_r2('PUT', 'ci-mesh-state', 'field/FIELDNET-EDGE-LVLU-%s.json' % ts, json.dumps(doc, ensure_ascii=False).encode())
                        it['last_run'] = ts; fired += 1; report['acts'].append({'id': it['id'], 'r2': rc})
                    elif it['action'].startswith('qring'):
                        sim = _pq_qring_sim(); sim['ts'] = ts
                        rc = _pq_r2('PUT', 'ci-mesh-state', 'quantum/QRING-SIM-%s.json' % ts, json.dumps(sim, ensure_ascii=False).encode())
                        it['last_run'] = ts; fired += 1; report['acts'].append({'id': it['id'], 'r2': rc})
                        if kicks < 2 and rc == 200:
                            if _pq_kick(it, '8比特环仿真入R2 rc=%s theory_fit=%s P末值=%s'  # 枢/PIVOT-01代修(R11清障): IPR键不存在致KeyError吞踢,改用sweep实有键;覆写权归原线
                            % (rc, sim['theory_fit'], sim['sweep'][-1]['P(q0=0)']), ts): kicks += 1
        except Exception as e_:
            report['acts'].append({'id': it.get('id', '?'), 'err': e_.__class__.__name__})
    if event_driven:
        state['pq_beat_n'] = state.get('pq_beat_n', 0) + 1
    if fired:
        if not put_file('ci/si3/PLAN-QUEUE.json', json.dumps(pq, ensure_ascii=False, indent=1), pq_sha, '[skip ci] PLAN-QUEUE beat %s' % ts):
            raise RuntimeError('PLAN-QUEUE write not verified; no blind retry')
        _pq_r2('PUT', 'ci-mesh-state', 'plan/PLAN-QUEUE.json', json.dumps(pq, ensure_ascii=False, indent=1).encode())
    report['fired'] = fired; report['kicks'] = kicks
    return report

def event_identity(event):
    if event['kind'] == 'inbox': return 'inbox:' + event['ref']
    if event['kind'] == 'lane-inbox': return 'lane:' + event['ref'].split('/')[-1]
    if event['kind'] in ('hub-board', 'hub-broadcast'): return 'hub:' + event['ref']
    return event['ref']


def merge_seen(seen, events):
    """Monotone seen-set: no window truncation, hence no old-event re-consumption."""
    return sorted(set(seen) | {event_identity(e) for e in events})


def load_open_item_closures():
    raw, _ = get_file('ci/si3/OPEN-ITEM-CLOSURES.json')
    if not raw: return {}
    doc = json.loads(raw)
    rows = doc if isinstance(doc, list) else doc.get('closures', [])
    closures = {}
    for row in rows:
        assert row.get('id') and row.get('evidence'), 'closure requires id and evidence'
        closures[row['id']] = row['evidence']
    return closures


def open_item_id(event):
    stem = re.sub(r'[^0-9A-Za-z]', '', event['ref'])[:24] or 'EVENT'
    digest = _hashlib_pq.sha256((event['kind'] + '\0' + event['ref']).encode()).hexdigest()[:12]
    return 'OI-' + stem + '-' + digest


def reconcile_open_items(existing_open, existing_closed, events, ts, closures):
    """Preserve every item; only evidence-bearing explicit closures move open→closed."""
    open_map = {row['id']: dict(row) for row in existing_open if row.get('id')}
    closed_map = {row['id']: dict(row) for row in existing_closed if row.get('id')}
    # 兼容升级前旧 ID：同一 ref 已登记则复用；新 ID 以 kind+ref 哈希防撞。
    existing_refs = {row.get('ref') for row in list(open_map.values()) + list(closed_map.values())}
    if events:
        for row in open_map.values():
            row['tries'] = row.get('tries', 0) + 1
            row['last_reassessed'] = ts
    for event in events:
        if event['kind'] not in ('hub-board', 'hub-broadcast', 'inbox', 'lane-inbox', 'wild-q'): continue
        if event['ref'] in existing_refs: continue
        iid = open_item_id(event)
        if iid not in open_map and iid not in closed_map:
            open_map[iid] = {'id': iid, 'ref': event['ref'], 'event_key': event_identity(event),
                             'opened': ts, 'tries': 0, 'status': 'open'}
            existing_refs.add(event['ref'])
    closed_now = []
    for iid, evidence in closures.items():
        if iid in open_map:
            row = open_map.pop(iid)
            row.update({'status': 'closed', 'closed_at': ts, 'closure_evidence': evidence})
            closed_map[iid] = row
            closed_now.append(iid)
    return list(open_map.values()), list(closed_map.values()), sorted(closed_now)


def main():
    ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stj, _ = get_file('receipts/tower/state.json')
    state = json.loads(stj) if stj else {'idle': 0}
    SEEN = set(state.get('seen', []))
    try:
        events = patrol(SEEN)
    except Exception as _e:  # 株卅七 KEEPALIVE-01: 巡崩亦成件(链不死+可见)
        events = [{'kind': 'err', 'ref': 'patrol-crash:' + _e.__class__.__name__}]
    # 野问册更检(sha比对)
    wq_excerpt = ''
    wqc, wqsha = get_file(urllib.parse.quote('讨论室/WILD-Q-MERGED-01.md'), repo=HUB) if HUB else (None, None)
    if wqsha and wqsha != state.get('wq_sha'):
        events.append({'kind': 'wild-q', 'ref': 'WILD-Q-MERGED-01更新'})
        wq_excerpt = (wqc or '')[-700:]
        state['wq_sha'] = wqsha
    NEWSEEN = merge_seen(SEEN, events)
    idle = state.get('idle', 0) + 1 if not events else 0

    # ---- SI3递归引擎: persistent open/closed registry; idle beats never erase items ----
    closures = load_open_item_closures()
    open_items, closed_items, closed_now = reconcile_open_items(
        state.get('open_items', []), state.get('closed_items', []), events, ts, closures)

    # ---- PLAN-QUEUE: watch external state; every-n advances only on real events ----
    selftest = os.environ.get('SELFTEST', '0') == '1'
    if selftest:
        pq_report = {'fired': 0, 'note': 'selftest dry-run skips all remote mutations'}
    else:
        try:
            pq_report = plan_queue_beat(state, ts, event_driven=bool(events))
        except Exception as _pqe:
            pq_report = {'fired': 0, 'err': _pqe.__class__.__name__}
    if pq_report.get('fired'):
        events.append({'kind': 'plan-queue', 'ref': 'PLAN-QUEUE拍 fired=%d kicks=%d' % (pq_report.get('fired', 0), pq_report.get('kicks', 0))})

    # Open debt alone is not a new event: no LLM call, template voice or self-dispatch.
    memo = kimi_work(events, open_items) if events and not selftest else ''
    acted = bool(events or pq_report.get('fired') or closed_now)
    receipt = {'v': 'LVLU-TOWER-02-EVENT-DRIVEN', 'ts': ts, 'idle_in': state.get('idle', 0),
               'events': events, 'open_items': open_items, 'closed_items': closed_items,
               'closed_now': closed_now, 'verdict_memo': memo[:2000], 'wq_excerpt': wq_excerpt[:300],
               'plan_queue': pq_report, 'acted': acted}
    new_state = {'ts': ts, 'idle': idle, 'events': len(events),
                 'cascade': 'DISABLED_EXTERNAL_EVENTS_ONLY', 'seen': NEWSEEN,
                 'open_items': open_items, 'closed_items': closed_items,
                 'wq_sha': state.get('wq_sha', ''), 'pq_beat_n': state.get('pq_beat_n', 0)}
    if selftest:
        print(json.dumps({'selftest': True, 'would_act': acted, 'events': len(events),
                          'open_items': len(open_items), 'closed_items': len(closed_items)}, ensure_ascii=False))
        return
    if not acted:
        print(json.dumps({'event_driven_noop': True, 'remote_writes': 0,
                          'open_items_retained': len(open_items)}, ensure_ascii=False))
        return
    old, sha = get_file('receipts/tower/QT-%s.json' % ts)
    if not put_file('receipts/tower/QT-%s.json' % ts, json.dumps(receipt, ensure_ascii=False, indent=1), sha, f'[skip ci] LVLU-TOWER beat {ts}'):
        raise RuntimeError('QT write not verified; no blind retry')
    old, sha = get_file('receipts/tower/state.json')
    if not put_file('receipts/tower/state.json', json.dumps(new_state, ensure_ascii=False), sha, '[skip ci] LVLU-TOWER state'):
        raise RuntimeError('state write not verified; QT receipt retained for reconciliation')
    print(json.dumps(new_state, ensure_ascii=False))

    if not (events or pq_report.get('fired')):
        return

    # SHADOW-REVIVAL-01 枢/PIVOT-01代铸挂接: 拍末唤公域影子(零cron·W30合规·影子未醒不阻拍)
    try:
        _sk, _ = api('POST', 'dispatches', {'event_type': 'shadow-pulse',
                     'client_payload': {'src': 'lvlu-beat', 'parent': ts}}, repo='chepin-ai/vci-inbox')
        print('shadow_kick http=%s' % _sk)
    except Exception as _e: print('shadow_kick skip: %s' % _e)

    # BOARD-VOICE(lvlu): 有件或LLM判词则鸣, 30min闸
    try:
        if HUB and memo and (events or open_items):
            _sv, _ssha = get_file('receipts/tower/state.json')
            _sjo = json.loads(_sv) if _sv else {}
            _cut = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=1800)).strftime('%Y%m%dT%H%M%SZ')
            if _sjo.get('last_voice', '') < _cut:
                title = f'lvlu-voice-{ts}.md'
                body = f'# lvlu 塔声 — {ts}\n\n{memo[:2000]}\n\n#noauto'
                if not put_file(urllib.parse.quote('公告板/' + title), body, None,
                                f'{title} [skip ci]', repo=HUB):
                    raise RuntimeError('board voice not verified; no blind retry')
                print('board_voice verified')
                _sjo['last_voice'] = ts
                if not put_file('receipts/tower/state.json', json.dumps(_sjo, ensure_ascii=False), _ssha, '[skip ci] voice-throttle'):
                    raise RuntimeError('voice-throttle state not verified; voice post retained for reconciliation')
            else:
                print('voice-throttle: 30min闸在,本拍不鸣')
    except Exception as e:
        print('board_voice skip:', e)

if __name__ == '__main__':
    main()
