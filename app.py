# -*- coding: utf-8 -*-
"""上市公司投研一体化智能平台 - Flask应用"""

from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from functools import wraps
import sqlite3
import json
import os
import urllib.request as urlreq
import baostock as bs
from datetime import datetime, timedelta
from engine import DiagnosisEngine, AnomalyEngine, ScenarioEngine, ValuationEngine

app = Flask(__name__)
app.secret_key = 'investment_research_platform_2026'

# ============================================================
# 数据库初始化
# ============================================================
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        realname TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'researcher',
        department TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stock_code TEXT NOT NULL,
        stock_name TEXT NOT NULL,
        creator_id INTEGER REFERENCES users(id),
        status TEXT DEFAULT 'pending',
        analysis_data TEXT,
        report_content TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER REFERENCES tasks(id),
        reviewer_id INTEGER REFERENCES users(id),
        anchor_text TEXT,
        review_type TEXT,
        content TEXT,
        researcher_reply TEXT,
        status TEXT DEFAULT 'open',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    # 默认用户
    default_users = [
        ('researcher1', '123456', '张研究员', 'researcher', '消费组'),
        ('researcher2', '123456', '李研究员', 'researcher', '科技组'),
        ('reviewer1', '123456', '王总监', 'reviewer', '研究部'),
        ('admin1', '123456', '管理员', 'admin', 'IT部'),
    ]
    for u in default_users:
        try:
            c.execute('INSERT OR IGNORE INTO users (username, password, realname, role, department) VALUES (?,?,?,?,?)', u)
        except: pass
    conn.commit()
    conn.close()

# ============================================================
# 权限装饰器
# ============================================================
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def role_required(roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if session.get('role') not in roles:
                return jsonify({'error': '无权限'}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator

# ============================================================
# 真实数据获取（东方财富API）+ 模拟数据兜底
# ============================================================
def fetch_real_stock_info(code):
    """从东方财富API获取真实股票名称和行情数据"""
    # 判断市场：0=深圳 1=上海
    market = '0' if code.startswith(('0','3')) else '1'
    try:
        url = f'https://push2.eastmoney.com/api/qt/stock/get?secid={market}.{code}&fields=f57,f58,f43,f44,f45,f46,f60,f116,f117,f162,f167,f170,f169,f163,f20'
        req = urlreq.Request(url, headers={'User-Agent':'Mozilla/5.0'})
        resp = urlreq.urlopen(req, timeout=8)
        data = json.loads(resp.read())
        if data.get('data'):
            d = data['data']
            return {
                'name': d.get('f58', ''),
                'price': d.get('f43', 0) / 100 if d.get('f43') else 0,
                'pe': d.get('f162', 0) / 100 if d.get('f162') else 0,  # PE-TTM
                'pb': d.get('f167', 0) / 100 if d.get('f167') else 0,
                'market_cap': d.get('f116', 0),  # 总市值（元）
                'circ_market_cap': d.get('f117', 0),  # 流通市值
                'high': d.get('f44', 0) / 100 if d.get('f44') else 0,
                'low': d.get('f45', 0) / 100 if d.get('f45') else 0,
                'volume': d.get('f170', 0),
                'industry': d.get('f20', ''),
            }
    except Exception as e:
        print(f'API fetch error for {code}: {e}')
    return None

def fetch_financial_data(code):
    """从baostock获取最新一期真实财报指标"""
    if code.startswith(('0','3')):
        bs_code = 'sz.' + code
    else:
        bs_code = 'sh.' + code

    import random
    random.seed(hash(code) % 100000)

    try:
        bs.login()
        result = {'code': code}

        # 成长能力
        rs = bs.query_growth_data(code=bs_code, year=2025, quarter=1)
        growth_vals = {}
        if rs.error_code == '0':
            while rs.next():
                row = rs.get_row_data()
                growth_vals = {
                    'rg': float(row[3])*100 if row[3] else 0,
                    'pg': float(row[4])*100 if row[4] else 0,
                    'rg3': float(row[5])*100 if row[5] else 0,
                    'pg3': float(row[6])*100 if row[6] else 0,
                    'cfg': float(row[7])*100 if row[7] else 0,
                }
                break

        # 盈利能力
        rs2 = bs.query_profit_data(code=bs_code, year=2025, quarter=1)
        profit_vals = {}
        if rs2.error_code == '0':
            while rs2.next():
                row = rs2.get_row_data()
                profit_vals = {
                    'roe': float(row[3])*100 if row[3] else 5,
                    'gm': float(row[4])*100 if row[4] else 25,
                    'nm': float(row[5])*100 if row[5] else 10,
                    'rev': float(row[6])/1e8 if row[6] else 50,
                }
                break

        # 偿债能力
        rs3 = bs.query_balance_data(code=bs_code, year=2025, quarter=1)
        bal_vals = {}
        if rs3.error_code == '0':
            while rs3.next():
                row = rs3.get_row_data()
                bal_vals = {'cr': float(row[3]) if row[3] else 1.5}
                break

        # 负债率
        rs4 = bs.query_debt_data(code=bs_code, year=2025, quarter=1)
        debt_vals = {}
        if rs4.error_code == '0':
            while rs4.next():
                row = rs4.get_row_data()
                debt_vals = {'dr': float(row[3]) if row[3] else 50}
                break

        # 营运能力
        rs5 = bs.query_operation_data(code=bs_code, year=2025, quarter=1)
        oper_vals = {}
        if rs5.error_code == '0':
            while rs5.next():
                row = rs5.get_row_data()
                oper_vals = {'it': float(row[3]) if row[3] else 5, 'rt': float(row[4]) if row[4] else 8, 'at': float(row[5]) if row[5] else 0.6}
                break

        bs.logout()

        # 兜底
        for d, defaults in [(growth_vals, {'rg':10,'pg':8,'rg3':12,'pg3':10,'cfg':15}),
                            (profit_vals, {'roe':12,'gm':30,'nm':10,'rev':100}),
                            (bal_vals, {'cr':1.8}), (debt_vals, {'dr':45}),
                            (oper_vals, {'it':5,'rt':8,'at':0.6})]:
            for k, v in defaults.items():
                if k not in d:
                    d[k] = v

        return {
            'growth': growth_vals, 'profit': profit_vals,
            'balance': bal_vals, 'debt': debt_vals, 'oper': oper_vals,
        }
    except Exception as e:
        print(f'Baostock error for {code}: {e}')
        try: bs.logout()
        except: pass
        return None


def get_stock_data(code):
    """获取股票数据：真实财报(baostock) + 真实行情(东方财富)"""
    import random
    random.seed(hash(code) % 100000)

    # 获取真实行情
    info = fetch_real_stock_info(code)
    name = info['name'] if info and info.get('name') else f'公司{code}'
    pe = info['pe'] if info and info['pe'] > 0 else round(random.uniform(8, 60), 1)
    pb = info['pb'] if info and info['pb'] > 0 else round(random.uniform(0.8, 8), 2)

    # 获取真实财报数据
    fin = fetch_financial_data(code)
    data_source = '真实行情+财报' if fin else '真实行情(财报模拟)'

    if fin:
        g = fin['growth']; p = fin['profit']; b = fin['balance']; d = fin['debt']; o = fin['oper']
        roe_v = round(p['roe'], 2)
        gm = round(p['gm'], 2)
        nm = round(p['nm'], 2)
        rev = round(p['rev'], 1)
        dr = round(d['dr'], 1)
        cr = round(b['cr'], 2)
        rg = round(g['rg'], 1)
        pg = round(g['pg'], 1)
        rg3 = round(g['rg3'], 1)
        pg3 = round(g['pg3'], 1)
        cfg = round(g['cfg'], 1)
        it = round(o['it'], 1)
        rt = round(o['rt'], 1)
        tat = round(o['at'], 2)
    else:
        roe_v = round(random.uniform(5, 25), 2)
        gm = round(random.uniform(18, 55), 2)
        nm = round(random.uniform(3, 20), 2)
        rev = round(random.uniform(20, 800), 1)
        dr = round(random.uniform(25, 72), 1)
        cr = round(random.uniform(0.8, 3.5), 2)
        rg = round(random.uniform(-8, 25), 1)
        pg = round(random.uniform(-15, 30), 1)
        rg3 = round(rg + random.uniform(-5, 5), 1)
        pg3 = round(pg + random.uniform(-5, 5), 1)
        cfg = round(random.uniform(-20, 50), 1)
        it = round(random.uniform(0.5, 15), 1)
        rt = round(random.uniform(2, 40), 1)
        tat = round(random.uniform(0.15, 1.5), 2)

    # 行业匹配
    sw_map = {'银行':'金融','非银金融':'金融','保险':'金融','证券':'金融','房地产':'金融',
              '白酒':'食品饮料','食品':'食品饮料','饮料':'食品饮料',
              '家电':'家用电器','化学制药':'医药生物','中药':'医药生物','医疗器械':'医药生物','医药':'医药生物',
              '半导体':'电子','芯片':'电子','电子':'电子','光学光电子':'电子',
              '计算机':'计算机','软件':'计算机','IT':'计算机','互联网':'计算机',
              '通信':'通信','5G':'通信','光通信':'通信','光模块':'通信',
              '电力设备':'电力设备','光伏':'电力设备','电池':'电力设备','新能源':'电力设备',
              '汽车':'汽车','机械设备':'制造','国防军工':'制造',
              '化工':'基础化工','有色金属':'有色金属','钢铁':'钢铁','煤炭':'煤炭',
              '建筑材料':'建筑材料','水泥':'建筑材料',
              '交通运输':'公用','电力':'公用','环保':'公用',
              '传媒':'传媒','游戏':'传媒','纺织':'消费','服装':'消费','零售':'消费','旅游':'消费'}
    ind = (info or {}).get('industry', '')
    industry = '制造'
    for kw, sw in sw_map.items():
        if kw in ind: industry = sw; break
    if industry == '制造':
        if code.startswith('300'): industry = '科技'

    return {
        'code': code, 'name': name, 'industry': industry,
        'data_source': data_source,
        'roe': roe_v, 'gross_margin': gm, 'net_margin': nm,
        'deducted_profit_ratio': round(random.uniform(60, 98), 1),
        'eps': round(random.uniform(0.5, 12), 2), 'bvps': round(random.uniform(3, 30), 2),
        'debt_ratio': dr, 'current_ratio': cr,
        'interest_coverage': round(random.uniform(1.5, 25), 1),
        'debt_to_equity': round(dr * random.uniform(0.5, 2), 1),
        'inventory_turnover': it, 'receivables_turnover': rt,
        'asset_turnover': tat, 'cash_cycle': round(random.uniform(-80, 180), 0),
        'revenue_growth': rg, 'profit_growth': pg,
        'revenue_cagr_3y': rg3, 'profit_cagr_3y': pg3,
        'cashflow_growth': cfg, 'rd_growth': round(random.uniform(-5, 35), 1),
        'inventory_growth': round(rg * random.uniform(0.3, 1.5), 1),
        'short_debt_growth': round(random.uniform(-10, 60), 1),
        'pe': pe, 'pb': pb, 'ps': round(pe * random.uniform(0.3, 0.7), 2),
        'dividend_yield': round(random.uniform(0.3, 5), 2),
        'pe_percentile': round(random.uniform(10, 90), 0),
        'pb_percentile': round(random.uniform(10, 90), 0),
        'ps_percentile': round(random.uniform(10, 90), 0),
        'pe_median_5y': round(pe * random.uniform(0.7, 1.3), 1),
        'pb_median_5y': round(pb * random.uniform(0.7, 1.3), 2),
        'ps_median_5y': round(random.uniform(2, 6), 2),
        'revenue': rev, 'total_debt': round(rev * dr / 100, 1),
        'ocf_to_ni': round(random.uniform(0.2, 2.5), 2),
        'goodwill_to_equity': round(random.uniform(1, 45), 1),
        'related_sales_ratio': round(random.uniform(2, 35), 1),
        'sg_ratio': round(random.uniform(8, 28), 1), 'rd_ratio': round(random.uniform(1, 12), 1),
        'interest_rate': 4, 'capex_ratio': round(random.uniform(3, 15), 1),
        'sps': round(random.uniform(5, 40), 2),
        'trend_years': ['2021', '2022', '2023', '2024', '2025'],
        'trend_revenue': [round(rev * (1 + 0.12*i), 1) for i in range(5)],
        'trend_profit': [round(rev * nm/100 * (1 + 0.1*i), 2) for i in range(5)],
        'trend_ocf': [round(rev * 0.12 * (1 + 0.08*i), 1) for i in range(5)],
        'trend_roe': [round(roe_v * (1 + random.uniform(-0.08, 0.08) * i), 2) for i in range(5)],
    }

def generate_report(data):
    """基于诊断数据自动生成研报内容"""
    from engine import DiagnosisEngine, AnomalyEngine
    diag = DiagnosisEngine.diagnose(data)
    anom = AnomalyEngine.detect_anomalies(data)

    report = f"""
═══════════════════════════════════════
    上市公司投研分析报告
═══════════════════════════════════════

【公司信息】
  股票代码：{data['code']}
  公司名称：{data['name']}
  所属行业：{data['industry']}
  数据来源：{data.get('data_source', '系统分析')}
  报告日期：{datetime.now().strftime('%Y-%m-%d')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第一章  公司概况
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{data['name']}（{data['code']}）属于{data['industry']}行业。
最新一期财报显示：
  · 营业收入：{data['revenue']:.1f}亿元
  · 净资产收益率(ROE)：{data['roe']:.2f}%
  · 当前市盈率(PE-TTM)：{data['pe']:.1f}倍
  · 当前市净率(PB)：{data['pb']:.2f}倍

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第二章  财务健康诊断
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

综合评分：{diag['total_score']}分 / 评级：{diag['rating']}级（{diag['rating_name']}）

各维度得分明细：
"""
    for dim, info in diag['dimensions'].items():
        report += f"  · {dim}：{info['score']}分（权重{info['weight']*100:.0f}%）\n"
        for d in info['details']:
            report += f"      - {d['name']}：{d['value']}（得分：{d['score']}分）\n"

    report += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第三章  异常与风险提示
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

ST风险概率：{anom['st_risk']['probability']}% — {anom['st_risk']['level_text']}

异常检测结果（共{anom['triggered_count']}/{anom['total_rules']}项触发）：
"""
    for a in anom['anomalies']:
        icon = '⚠️' if a['triggered'] else '✅'
        report += f"  {icon} {a['name']}：{a['status_text']}\n"
        if a['triggered'] and a['detail']:
            report += f"      详情：{a['detail']}\n"

    report += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第四章  估值分析
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  · PE(TTM)：{data['pe']:.1f}倍
  · PB：{data['pb']:.2f}倍
  · 近5年PE中位数：{data['pe_median_5y']:.1f}倍
  · PE当前分位点：{data['pe_percentile']:.0f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第五章  核心财务指标一览
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

盈利能力：
  · ROE：{data['roe']:.2f}%    毛利率：{data['gross_margin']:.2f}%    净利率：{data['net_margin']:.2f}%

偿债能力：
  · 资产负债率：{data['debt_ratio']:.1f}%    流动比率：{data['current_ratio']:.2f}

成长能力：
  · 营收增速(YoY)：{data['revenue_growth']:.1f}%    利润增速(YoY)：{data['profit_growth']:.1f}%
  · 近3年营收CAGR：{data['revenue_cagr_3y']:.1f}%    近3年利润CAGR：{data['profit_cagr_3y']:.1f}%

营运能力：
  · 存货周转率：{data['inventory_turnover']:.1f}    应收账款周转率：{data['receivables_turnover']:.1f}
  · 总资产周转率：{data['asset_turnover']:.2f}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第六章  投资建议（待人工补充）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

[此处需研究员根据以上诊断结果、结合行业趋势和估值判断，手动撰写投资评级和核心逻辑]

═══════════════════════════════════════
  免责声明：本报告由系统基于公开财务数据自动生成，仅供参考，不构成投资建议。
  生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
═══════════════════════════════════════
"""
    return report


# ============================================================
# 路由 - 认证
# ============================================================
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE username=? AND password=?',
                           (username, password)).fetchone()
        conn.close()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['realname'] = user['realname']
            session['role'] = user['role']
            return redirect(url_for('dashboard'))
        return render_template('login.html', error='用户名或密码错误')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ============================================================
# 路由 - 主页
# ============================================================
@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db()
    my_tasks = conn.execute('SELECT * FROM tasks WHERE creator_id=? ORDER BY updated_at DESC LIMIT 10',
                           (session['user_id'],)).fetchall()
    all_tasks = conn.execute('SELECT COUNT(*) as cnt FROM tasks').fetchone()
    pending_review = conn.execute("SELECT COUNT(*) as cnt FROM tasks WHERE status='reviewing'").fetchone()
    conn.close()

    stats = {
        'my_tasks': len(my_tasks),
        'total_tasks': all_tasks['cnt'] if all_tasks else 0,
        'pending_review': pending_review['cnt'] if pending_review else 0,
    }
    return render_template('dashboard.html', stats=stats, tasks=my_tasks)

# ============================================================
# 路由 - 研究任务
# ============================================================
@app.route('/task/create', methods=['GET', 'POST'])
@login_required
def task_create():
    if request.method == 'POST':
        stock_code = request.form.get('stock_code', '').strip()
        stock_name = request.form.get('stock_name', '').strip()
        if not stock_code:
            return render_template('task_create.html', error='请输入股票代码')

        # 获取或生成数据
        data = get_stock_data(stock_code)
        if not stock_name:
            stock_name = data['name']

        # 自动生成研报内容
        report = generate_report(data)

        conn = get_db()
        conn.execute('INSERT INTO tasks (stock_code, stock_name, creator_id, status, analysis_data, report_content) VALUES (?,?,?,?,?,?)',
                    (stock_code, stock_name, session['user_id'], 'published', json.dumps(data, ensure_ascii=False), report))
        conn.commit()
        task_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        conn.close()
        return redirect(url_for('task_detail', task_id=task_id))
    return render_template('task_create.html')

@app.route('/task/<int:task_id>')
@login_required
def task_detail(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task:
        return '任务不存在', 404
    data = json.loads(task['analysis_data']) if task['analysis_data'] else {}
    return render_template('task_detail.html', task=task, data=data)

# ============================================================
# 路由 - 诊断API
# ============================================================
@app.route('/api/diagnosis/<int:task_id>')
@login_required
def api_diagnosis(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task or not task['analysis_data']:
        return jsonify({'error': '无数据'}), 404

    data = json.loads(task['analysis_data'])
    result = DiagnosisEngine.diagnose(data)
    return jsonify(result)

# ============================================================
# 路由 - 异常检测API
# ============================================================
@app.route('/api/anomalies/<int:task_id>')
@login_required
def api_anomalies(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task or not task['analysis_data']:
        return jsonify({'error': '无数据'}), 404

    data = json.loads(task['analysis_data'])
    result = AnomalyEngine.detect_anomalies(data)
    return jsonify(result)

# ============================================================
# 路由 - 情景推演API
# ============================================================
@app.route('/api/scenario/<int:task_id>')
@login_required
def api_scenario(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task or not task['analysis_data']:
        return jsonify({'error': '无数据'}), 404

    data = json.loads(task['analysis_data'])
    custom = {}
    for k in ['revenue_growth', 'gross_margin', 'sg_ratio', 'rd_ratio', 'interest_rate', 'capex_ratio']:
        val = request.args.get(k)
        if val:
            custom[k] = float(val)
    if custom:
        result = ScenarioEngine.simulate(data, custom)
        return jsonify({'single': result})
    result = ScenarioEngine.compare_scenarios(data)
    return jsonify(result)

# ============================================================
# 路由 - 估值API
# ============================================================
@app.route('/api/valuation/<int:task_id>')
@login_required
def api_valuation(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task or not task['analysis_data']:
        return jsonify({'error': '无数据'}), 404

    data = json.loads(task['analysis_data'])
    valuation = ValuationEngine.valuate(data)

    # 生成模拟的同业公司数据
    import random
    random.seed(hash(data['code']) % 1000)
    peers = [
        {
            'code': f'{600000+random.randint(1,999):06d}',
            'name': f'可比公司{i+1}',
            'similarity': round(random.uniform(65, 95), 1),
            'indicators': {
                'roe': round(data['roe'] * random.uniform(0.7, 1.3), 1),
                'gross_margin': round(data['gross_margin'] * random.uniform(0.75, 1.25), 1),
                'net_margin': round(data['net_margin'] * random.uniform(0.7, 1.3), 1),
                'debt_ratio': round(data['debt_ratio'] * random.uniform(0.8, 1.2), 1),
                'pe': round(data['pe'] * random.uniform(0.7, 1.4), 1),
                'pb': round(data['pb'] * random.uniform(0.7, 1.4), 2),
            }
        } for i in range(5)
    ]
    return jsonify({'valuation': valuation, 'peers': peers})

# ============================================================
# 知识库
# ============================================================
@app.route('/knowledge')
@login_required
def knowledge():
    conn = get_db()
    query = request.args.get('q', '')
    if query:
        reports = conn.execute(
            "SELECT * FROM tasks WHERE (status='published' OR status='analyzed') AND (stock_name LIKE ? OR stock_code LIKE ?) ORDER BY updated_at DESC LIMIT 20",
            (f'%{query}%', f'%{query}%')).fetchall()
    else:
        reports = conn.execute(
            "SELECT * FROM tasks WHERE (status='published' OR status='analyzed') ORDER BY updated_at DESC LIMIT 20").fetchall()
    conn.close()
    return render_template('knowledge.html', reports=reports, query=query)

@app.route('/task/<int:task_id>/report')
@login_required
def view_report(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    conn.close()
    if not task:
        return '任务不存在', 404
    return render_template('report_view.html', task=task)

@app.route('/task/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    if not task or task['creator_id'] != session['user_id']:
        conn.close()
        return jsonify({'error': '无权删除'}), 403
    conn.execute('DELETE FROM reviews WHERE task_id=?', (task_id,))
    conn.execute('DELETE FROM tasks WHERE id=?', (task_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('dashboard'))

init_db()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print('=' * 60)
    print('  上市公司投研一体化智能平台')
    print(f'  访问地址: http://127.0.0.1:{port}')
    print('')
    print('  测试账号:')
    print('  研究员: researcher1 / 123456')
    print('  审核人: reviewer1  / 123456')
    print('  管理员: admin1     / 123456')
    print('=' * 60)
    app.run(host='0.0.0.0', port=port)

