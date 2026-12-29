"""Local browser entry point for the existing Derivative simulation."""

import argparse
from datetime import datetime
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
import os
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock, Thread
from urllib.parse import parse_qs
from uuid import uuid4


FRONTEND = Path(__file__).resolve().parent
ROOT = FRONTEND.parent
if __package__ == 'derivative.frontend':
    from ..backend.app.derivative.decision_view import decision_view, positions
else:
    if not __package__:
        sys.path.insert(0, str(ROOT))
    from backend.app.derivative.decision_view import decision_view, positions

ASSETS = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/decision.js': ('decision.js', 'text/javascript; charset=utf-8'),
}
PROGRESS = re.compile(r'^\[(\d+)/(\d+)\] (.+?) · (开始|完成|跳过|停估) · (.+)$')
EXCERPT_FROM = '2026-06-26'
EXCERPT_TO = '2026-07-06'


def historical_excerpt(replay, contract):
    legs = contract['legs']
    daily = replay.get('daily', [])
    if replay['status'] != 'COMPLETE' or not daily or not legs:
        return None

    anchor = daily[0]['observed_continuous_cny_per_tonne']
    selected = legs[0]
    forward = selected['valuation_inputs']['forward']
    selected_legs = [leg for leg in legs if leg['offer_id'] == selected['offer_id']]
    points = [
        {'date': day['date'], 'price': forward * (day['observed_continuous_cny_per_tonne'] / anchor)}
        for day in daily if EXCERPT_FROM <= day['date'] <= EXCERPT_TO
    ]
    if not points or points[0]['date'] != EXCERPT_FROM or points[-1]['date'] != EXCERPT_TO:
        return None

    return {
        'product': selected['product'],
        'expiry': selected['expiry'],
        'exercise_style': selected.get('exercise_style'),
        'call_strike': next((leg['strike_cny_per_tonne'] for leg in selected_legs
                             if leg['right'] == 'CALL' and leg['side'] == 'LONG'), None),
        'put_strike': next((leg['strike_cny_per_tonne'] for leg in selected_legs
                            if leg['right'] == 'PUT' and leg['side'] == 'SHORT'), None),
        'points': points,
    }


def load_result(output):
    raw = (output / '计算结果.json').read_bytes()
    saved = json.loads(raw)
    record = json.loads((output / '运行记录.json').read_text(encoding='utf-8'))
    if record['run_id'] != output.name:
        raise ValueError('运行记录与本轮目录不一致。')

    profile = saved['profiles']['BASE']
    if record['input_snapshot_sha256'] != saved['input_file_sha256']:
        raise ValueError('运行记录与输入摘要不一致')
    review = saved.get('pricing_assessment')
    pricing = None
    if review is not None or 'pricing_hash' in saved:
        digest = sha256(json.dumps(review, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        if (not isinstance(review, dict) or digest != saved.get('pricing_hash')
                or review.get('input_hash') != saved['input_hash']
                or review.get('protocol_hash') != saved['protocol_hash']
                or review.get('version') not in ('SYNTHETIC_MODEL_REVIEW_V1','SYNTHETIC_MODEL_REVIEW_V2')):
            raise ValueError('定价复核记录与本轮输入或规则不符')
        pricing = {'records': review['by_quote'], 'trials': review['comparisons']['BASE'],
                   'market': review['market_validation']}
    dynamic = saved.get('dynamic_assessment')
    advice = saved.get('advice') or {}
    modern = advice.get('version') in ('CONSTRAINED_PORTFOLIO_V4','CONSTRAINED_PORTFOLIO_V5')
    if dynamic is not None or 'dynamic_hash' in saved or modern:
        digest = sha256(json.dumps(dynamic, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        if (not isinstance(dynamic, dict) or digest != saved.get('dynamic_hash')
                or dynamic.get('input_hash') != saved['input_hash']
                or dynamic.get('protocol_hash') != saved['protocol_hash']
                or dynamic.get('version') != 'WINDOW_SENSITIVITY_V1'
                or set(dynamic['plans']) != set(profile['comparison_ids'])
                or set(dynamic['screen']) != set(profile['ranking'])):
            raise ValueError('分期敏感性与本轮方案或输入不符')
        if modern:
            option_ids = {k for k in profile['comparison_ids'] if any(
                leg['product']!='FUTURE' for leg in profile['candidates'][k]['legs'])}
            if set(advice.get('pricing_views',{}))!=option_ids:
                raise ValueError('定价研判与展示方案不符')
            views = advice.get('dynamic_views',{})
            if set(views)!=set(dynamic['plans']) or any(v not in dynamic['plans'][k] for k,v in views.items()):
                raise ValueError('分期复核意见与展示方案不符')
        dynamic = {k:v for k,v in dynamic.items() if k!='screen'}
    options = []
    for key in profile['comparison_ids']:
        row = profile['candidates'][key]
        contract = profile['comparison_contracts'][key]
        replay = profile.get('replays', {}).get(key, profile['historical_proxy_replay'])
        if row['issues'] or contract['candidate_id'] != key or replay.get('decision_candidate', key) != key:
            raise ValueError('展示方案未通过资格或来源核对')
        options.append({
            'id': key, 'contract': contract,
            'positions': positions(row),
            'views': [name for name, value in profile['perspectives'].items() if value == key],
            'metrics': {name: row[name] for name in (
                'worst_contribution_cny', 'worst_scenario', 'peak_cny', 'net_paid_premium_budget_cny',
                'risk_status', 'stress_contributions_cny', 'stress_peak_liquidity_cny', 'tail_shortfall_cny',
                'p95_liquidity_cny', 'liquidity_over_budget_frequency', 'review_windows', 'flat_cost_cny')},
            'historical_excerpt': historical_excerpt(replay, contract),
            'neighbours': profile['quantity_sensitivity'][key],
            'holdouts': {name: values[key] for name, values in profile['holdouts'].items()},
        })
    if advice.get("version")=="CONSTRAINED_PORTFOLIO_V5":
        # Keep the raw model responses in the local audit, outside of the browser.
        advice = dict(advice,trace=[{"stage":step["stage"]} for step in advice["trace"]])
        if advice.get("explanation_source")!="VERIFIED_METRICS":
            advice.update(rationale="本次原始说明尚未核对，请以方案测算卡片为准。",
                          backup_when="请核对首备选测算结果。",exception=None,supplement=None)
    return {
        'advice': advice or None,
        'decision': decision_view(profile, saved['evaluation_protocol']),
        'pricing': pricing,
        'dynamic': dynamic,
        'snapshot_sha256': sha256(raw).hexdigest(),
        'valuation_date': saved['inputs']['as_of'], 'exposure': profile['residual_tonnes'],
        'tail_fraction': saved['inputs']['policy']['tail_fraction'],
        'rules': saved['evaluation_protocol'], 'model': saved['market_model'],
        'count': len(profile['candidates']), 'eligible': len(profile['ranking']),
        'sensitivity': profile['leave_one_out'], 'reference': profile['reference_id'],
        'recommendation': profile.get('recommendation_id'), 'backup': profile.get('backup_id'),
        'options': options, 'run_record': {
            'elapsed_ms': record['elapsed_ms'],
            'stages': [{field: stage[field] for field in ('stage', 'label', 'status', 'elapsed_ms')}
                       for stage in record['stages']],
        },
    }


def run_flags(settings):
    flags = []
    switches = {'garch': '--no-garch', 'short_options': '--no-short-options', 'path_options': '--no-path-options'}
    numbers = {'coverage': '--max-coverage', 'liquidity': '--liquidity-budget', 'premium': '--premium-budget'}
    if not isinstance(settings, dict) or set(settings) - (switches.keys() | numbers.keys() | {'objective'}):
        raise ValueError('参数格式错误')
    for name, flag in switches.items():
        value = settings.get(name, True)
        if type(value) is not bool:
            raise ValueError('开关须为布尔值')
        if not value:
            flags.append(flag)
    for name, flag in numbers.items():
        if name in settings:
            value = settings[name]
            if (type(value) not in (float, int) or not math.isfinite(value) or value < 0
                    or (name == 'coverage' and value > 1)):
                raise ValueError('请检查资金、权利金和比例范围')
            flags.extend([flag, str(value)])
    objective = settings.get('objective', 'compare')
    if objective not in ('compare', 'protection', 'liquidity', 'premium'):
        raise ValueError('未知比较目标')
    return [*flags, '--objective', objective]


def progress_path(run_id):
    return ROOT / 'runtime' / (run_id+'.progress.json')


def live_env(run_id):
    return dict(os.environ,WORKBENCH_AI_PROGRESS=str(progress_path(run_id)))


def export_result(run_id, snapshot, selected, online=False):
    base = ROOT.parent
    python = next((base / folder / 'Scripts/python.exe' for folder in ('.venv', 'runtime/verify/venv')
                   if (base / folder / 'Scripts/python.exe').is_file()), sys.executable)
    command = [str(python), '-B', '-X', 'utf8', 'run_simulation.py', '--comparison',
               '--source-run', run_id, '--expect', snapshot]
    if selected is not None:
        command.extend(['--select', selected])
    if online:
        command.append('--online')
    proc = subprocess.run(command, cwd=base, stdin=subprocess.DEVNULL, capture_output=True, timeout=2100 if online else 300,
                          encoding='utf-8', errors='replace', env=dict(live_env(run_id) if online else os.environ, PYTHONPATH='', PYTHONNOUSERSITE='1'))
    if proc.returncode:
        if online:
            hint = next((l[13:] for l in proc.stdout.splitlines() if l.startswith("ONLINE_ERROR ")),None)
            raise ValueError(hint or "在线报告核验失败，未完成交接")
        print(proc.stdout[:1000], proc.stderr[-1500:], file=sys.stderr, flush=True)
        raise ValueError('复算或核验失败，请查看本机运行日志。')
    directory = Path(proc.stdout.splitlines()[0].removeprefix('仿真输出目录').strip()).resolve()
    root = 'runtime/online-tests' if online and os.getenv('WORKBENCH_TEST_ENDPOINT') else 'runtime/simulation'
    if directory.parent != (base / root).resolve() or not directory.is_relative_to(base):
        raise ValueError('输出位置异常。')
    summary = json.loads((directory / 'summary.json').read_text(encoding='utf-8'))
    if (bool(summary.get('online')) != online or summary['source_run'] != run_id or summary['selected_id'] != selected
            or summary['classification'] != 'SYNTHETIC_TEST_ONLY' or not summary['guard']['ok']):
        raise ValueError('回执来源或方案不一致。')
    paths = {key: summary[key] for key in ('pdf', 'verify_sheet', 'audit_package')}
    paths['summary'] = 'summary.json'
    if selected not in (None, 'BASELINE'):
        paths.update(journal='journal.json', memo='会计备忘录.md')
    files = {key: (directory / name).resolve() for key, name in paths.items()}
    if (any(not path.is_relative_to(directory) or not path.is_file() for path in files.values())
            or sha256(files['pdf'].read_bytes()).hexdigest() != summary['pdf_sha256']):
        raise ValueError('报告或交接文件校验失败。')
    return summary, files


class Simulation:
    def __init__(self):
        self.latest = {'status': 'idle'}
        self.runs = {}
        self.lock = Lock()
        self.exporting = False
        self.artifacts = {}

    def export(self, request):
        if not isinstance(request, dict) or set(request) != {'id', 'selected_id'}:
            raise ValueError('请指定本轮结果。')
        selected = request['selected_id']
        with self.lock:
            state = self.latest
            if self.exporting or state['status'] != 'complete' or request['id'] != state['id']:
                raise ValueError('正在处理其他请求或本轮已失效，请刷新后重试。')
            if selected is not None and selected not in [o['id'] for o in state['result']['options']]:
                raise ValueError('该方案不在本轮比较范围。')
            self.exporting = True
            if state.get('online'):
                state['publication'] = {'status':'running'}
                Thread(target=self._publish,args=(state,selected),daemon=True).start()
                return {'pending':True}
        return self._publish(state,selected)

    def _publish(self,state,selected):
        try:
            summary, files = export_result(state['id'], state['result']['snapshot_sha256'], selected, bool(state.get('online')))
            token = uuid4().hex
            with self.lock:
                self.artifacts[token] = files
                if len(self.artifacts) > 32:
                    self.artifacts.pop(next(iter(self.artifacts)))
            response = dict(token=token, archive=None if (summary.get('online') or {}).get('test') else files['summary'].parent.name, files=list(files), anchors=summary['anchors']['valid'],
                        accounting=summary['accounting'], task=summary['task_id'])
            if state.get('online'):
                self.update(state['id'], publication={'status':'complete','receipt':response})
            return response
        except Exception as exc:
            if not state.get('online'):
                raise
            message = str(exc) if type(exc) is ValueError else '报告交接失败，请检查本机服务和核验记录'
            self.update(state['id'], publication={'status':'failed','error':message})
        finally:
            with self.lock:
                self.exporting = False

    def artifact(self, query):
        with self.lock:
            files = self.artifacts.get(query.get('token', [''])[0], {})
            return files.get(query.get('name', [''])[0])


    def snapshot(self, run_id=None):
        with self.lock:
            state = self.latest if run_id is None else self.runs.get(run_id)
            current = state.copy() if state else None
        if current and current.get('online'):
            try:
                current['usage'] = json.loads(progress_path(current['id']).read_text(encoding='utf8'))
            except (OSError,ValueError):
                pass
        return current

    def start(self, flags):
        with self.lock:
            if self.exporting or self.latest['status'] == 'running':
                return False, self.latest.copy()
            run_id = f'Derivative网页仿真_{datetime.now():%Y%m%d_%H%M%S_%f}_{uuid4().hex[:8]}'
            self.latest = self.runs[run_id] = {'id': run_id, 'status': 'running','online':'--online' in flags}
            if len(self.runs) > 32:
                self.runs.pop(next(iter(self.runs)))
            Thread(target=self.run, args=(run_id, flags), daemon=True).start()
            return True, self.latest.copy()

    def update(self, run_id, **changes):
        with self.lock:
            self.runs[run_id].update(changes)

    def run(self, run_id, flags):
        output = ROOT / 'runtime' / run_id
        runner = ROOT / '仿真数据' / 'run_multibatch_example.py'
        command = [sys.executable, '-B', str(runner), '--output-dir', str(output), '--riskcase', *flags]
        failure = None
        try:
            with subprocess.Popen(command, cwd=ROOT, env=live_env(run_id) if '--online' in flags else None, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, encoding='utf-8', errors='replace') as child:
                for line in child.stdout:
                    match = PROGRESS.match(line.rstrip())
                    if match is None:
                        continue
                    step, total, label, status, detail = match.groups()
                    done = int(step) if status in ('完成', '跳过') else int(step) - 1
                    self.update(run_id, progress={'label': label, 'done': done, 'total': int(total)})
                    if status == '停估':
                        failure = f'{label}阶段停估。{detail}'
                if child.wait() != 0:
                    raise RuntimeError(failure or '仿真程序执行失败。请从 CMD 运行同一案例，查看终端提示。')
            self.update(run_id, status='complete', result=load_result(output))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            print(f'[{run_id}] {error}', file=sys.stderr, flush=True)
            message = (str(error) if isinstance(error, RuntimeError)
                       else '本轮结果读取失败。请在网页入口的终端查看原因。')
            self.update(run_id, status='failed', error=message)


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, simulation, workbench=False, **kwargs):
        self.workbench = workbench
        self.simulation = simulation
        super().__init__(*args, **kwargs)

    def local_request(self):
        port = self.server.server_port
        host = self.headers.get('Host')
        origin = self.headers.get('Origin')
        return host in (f'127.0.0.1:{port}', f'localhost:{port}') and (
            origin is None or origin == f'http://{host}' or self.portal_request()
        )

    def portal_request(self):
        return (self.workbench and self.headers.get('Origin') == 'http://127.0.0.1:8790'
                and self.path.partition('?')[0] in ('/api/run', '/api/export','/api/online'))

    def do_OPTIONS(self):
        if self.local_request() and self.portal_request():
            self.respond(HTTPStatus.NO_CONTENT, b'', 'text/plain')
        else:
            self.json(HTTPStatus.FORBIDDEN, {'error': '请从本机工作台访问。'})

    def respond(self, status, body, media_type):
        self.send_response(status)
        if self.portal_request():
            self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1:8790')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Vary', 'Origin')
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        parent = 'http://127.0.0.1:8790' if self.workbench else "'none'"
        self.send_header('Content-Security-Policy', f"default-src 'self'; frame-ancestors {parent}; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, payload):
        self.respond(status, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                     'application/json; charset=utf-8')

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if not self.local_request():
            self.json(HTTPStatus.FORBIDDEN, {'error': '请从本机网页入口访问。'})
        elif path == '/api/online' and self.workbench:
            from simulation.online import configuration
            self.json(HTTPStatus.OK,configuration().public())
        elif path == '/api/artifact':
            file = self.simulation.artifact(parse_qs(query))
            if not file or not file.is_file() or file.resolve() != file:
                self.json(HTTPStatus.NOT_FOUND, {'error': '本轮文件不可用。'})
                return
            mime = {'.pdf':'application/pdf', '.md':'text/plain; charset=utf-8', '.json':'application/json'}
            self.respond(HTTPStatus.OK, file.read_bytes(), mime[file.suffix])
        elif path == '/api/run':
            run_id = parse_qs(query).get('id', [None])[0]
            state = self.simulation.snapshot(run_id)
            if state is None:
                self.json(HTTPStatus.NOT_FOUND, {'error': '原运行状态已不可用。请查看已保存的结果，或重新运行分析。'})
            else:
                self.json(HTTPStatus.OK, state)
        elif self.path in ASSETS:
            filename, media_type = ASSETS[self.path]
            self.respond(HTTPStatus.OK, (FRONTEND / filename).read_bytes(), media_type)
        else:
            self.json(HTTPStatus.NOT_FOUND, {'error': '页面不存在。'})

    def do_POST(self):
        if not self.local_request():
            self.json(HTTPStatus.FORBIDDEN, {'error': '请从本机网页入口运行。'})
        elif self.path not in ('/api/run', '/api/export','/api/online'):
            self.json(HTTPStatus.NOT_FOUND, {'error': '页面不存在。'})
        elif self.headers.get_content_type() != 'application/json':
            self.json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'error': '运行请求格式不正确。'})
        else:
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 <= size <= 4096:
                    raise ValueError('请求长度超限')
                request = json.loads(self.rfile.read(size) or b'{}')
                if not isinstance(request,dict):
                    raise ValueError('请求格式错误')
                if self.path == '/api/online':
                    if not self.workbench or request!={'probe':True}:
                        raise ValueError('请求格式错误')
                    from simulation.online import Session, OnlineError
                    try:
                        client = Session()
                        def probe(data):
                            if data.get("ready") is not True:
                                raise ValueError("响应错误")
                        client.ask("连接测试",'请返回 {"ready":true}',{},probe,max_tokens=64)
                        self.json(HTTPStatus.OK,client.stats())
                    except OnlineError as error:
                        self.json(HTTPStatus.BAD_REQUEST,{'error':str(error)})
                    return
                if self.path == '/api/export':
                    try:
                        response = self.simulation.export(request)
                    except ValueError as error:
                        self.json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
                    except (OSError, KeyError, IndexError, subprocess.TimeoutExpired):
                        self.json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error':'请检查系统仿真环境及本轮日志。'})
                    else:
                        self.json(HTTPStatus.OK, response)
                    return
                online = request.pop("online",False)
                if type(online) is not bool or (online and not self.workbench):
                    raise ValueError("在线分析需使用工作台")
                flags = run_flags(request)
                if online:
                    from simulation.online import configuration
                    if not configuration().key:
                        self.json(HTTPStatus.BAD_REQUEST,{'error':'未配置 DeepSeek 密钥，请配置后重启工作台'})
                        return
                    flags.append('--online')
            except (ValueError, OverflowError, RecursionError):
                self.json(HTTPStatus.BAD_REQUEST, {'error': '请检查仿真目标、金额及比例设置。'})
                return
            created, state = self.simulation.start(flags)
            self.json(HTTPStatus.ACCEPTED if created else HTTPStatus.CONFLICT, state)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description='Derivative Agent 本地演示网页')
    parser.add_argument('--workbench', action='store_true', help='允许本机 8790 工作台嵌入')
    parser.add_argument('--port', type=int, default=8765, help='本机端口，默认 8765')
    args = parser.parse_args()
    try:
        with ThreadingHTTPServer(('127.0.0.1', args.port), partial(Handler, simulation=Simulation(), workbench=args.workbench)) as server:
            print(f'http://127.0.0.1:{server.server_port}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (OSError, OverflowError) as error:
        parser.exit(1, f'无法启动本地网页。{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
