# -*- coding: utf-8 -*-
"""上市公司投研一体化智能平台 - 分析引擎"""

import numpy as np
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings('ignore')

# ============================================================
# 财务健康诊断引擎
# ============================================================
class DiagnosisEngine:
    """五大维度财务健康评分"""

    # 申万行业分类简表
    INDUSTRIES = {
        '银行': '金融', '非银金融': '金融', '房地产': '金融',
        '食品饮料': '消费', '家用电器': '消费', '纺织服饰': '消费', '商贸零售': '消费',
        '医药生物': '医药', '电子': '科技', '计算机': '科技', '通信': '科技',
        '电力设备': '制造', '机械设备': '制造', '国防军工': '制造', '汽车': '制造',
        '基础化工': '周期', '有色金属': '周期', '钢铁': '周期', '煤炭': '周期', '石油石化': '周期',
        '公用事业': '公用', '交通运输': '公用', '建筑装饰': '公用',
        '传媒': '传媒', '社会服务': '传媒', '美容护理': '传媒',
    }

    # 各维度指标配置
    DIMENSIONS = {
        '盈利能力': {
            'weight': 0.30,
            'indicators': ['roe', 'gross_margin', 'net_margin', 'deducted_profit_ratio'],
            'names': ['ROE(%)', '毛利率(%)', '净利率(%)', '扣非利润占比(%)'],
            'higher_better': [True, True, True, True],
        },
        '偿债能力': {
            'weight': 0.20,
            'indicators': ['debt_ratio', 'current_ratio', 'interest_coverage', 'debt_to_equity'],
            'names': ['资产负债率(%)', '流动比率', '利息保障倍数', '有息负债/净资产(%)'],
            'higher_better': [False, True, True, False],
        },
        '营运能力': {
            'weight': 0.15,
            'indicators': ['inventory_turnover', 'receivables_turnover', 'asset_turnover', 'cash_cycle'],
            'names': ['存货周转率', '应收账款周转率', '总资产周转率', '现金周转周期(天)'],
            'higher_better': [True, True, True, False],
        },
        '成长能力': {
            'weight': 0.20,
            'indicators': ['revenue_cagr_3y', 'profit_cagr_3y', 'cashflow_growth', 'rd_growth'],
            'names': ['近3年营收CAGR(%)', '近3年利润CAGR(%)', '经营现金流增速(%)', '研发投入增速(%)'],
            'higher_better': [True, True, True, True],
        },
        '估值合理性': {
            'weight': 0.15,
            'indicators': ['pe_percentile', 'pb_percentile', 'ps_percentile', 'dividend_yield'],
            'names': ['PE分位点(%)', 'PB分位点(%)', 'PS分位点(%)', '股息率(%)'],
            'higher_better': [False, False, False, True],
        },
    }

    # 行业基准值（用于百分位标准化）
    INDUSTRY_BENCHMARKS = {
        '金融': {'roe': (8,18), 'gross_margin': (30,65), 'net_margin': (15,35), 'deducted_profit_ratio': (70,98),
                 'debt_ratio': (70,93), 'current_ratio': (0.5,2.0), 'interest_coverage': (1.5,5),
                 'debt_to_equity': (50,200), 'inventory_turnover': (0,5), 'receivables_turnover': (2,20),
                 'asset_turnover': (0.02,0.15), 'cash_cycle': (-300,100),
                 'revenue_cagr_3y': (-5,20), 'profit_cagr_3y': (-10,25), 'cashflow_growth': (-20,50),
                 'rd_growth': (-10,30), 'pe_percentile': (10,90), 'pb_percentile': (15,85),
                 'ps_percentile': (15,85), 'dividend_yield': (1,6)},
        '消费': {'roe': (5,30), 'gross_margin': (25,60), 'net_margin': (5,25), 'deducted_profit_ratio': (65,98),
                 'debt_ratio': (25,60), 'current_ratio': (1.0,3.5), 'interest_coverage': (3,20),
                 'debt_to_equity': (5,80), 'inventory_turnover': (2,15), 'receivables_turnover': (5,50),
                 'asset_turnover': (0.3,1.5), 'cash_cycle': (-50,150),
                 'revenue_cagr_3y': (-5,25), 'profit_cagr_3y': (-10,30), 'cashflow_growth': (-15,60),
                 'rd_growth': (-5,35), 'pe_percentile': (15,85), 'pb_percentile': (15,85),
                 'ps_percentile': (15,85), 'dividend_yield': (0.5,4)},
    }

    # 默认基准（通用）
    DEFAULT_BENCHMARK = {
        'roe': (3,25), 'gross_margin': (20,55), 'net_margin': (3,22), 'deducted_profit_ratio': (60,98),
        'debt_ratio': (25,65), 'current_ratio': (1.0,3.0), 'interest_coverage': (2,15),
        'debt_to_equity': (10,100), 'inventory_turnover': (1,12), 'receivables_turnover': (3,30),
        'asset_turnover': (0.2,1.2), 'cash_cycle': (-100,200),
        'revenue_cagr_3y': (-8,25), 'profit_cagr_3y': (-12,28), 'cashflow_growth': (-20,50),
        'rd_growth': (-10,30), 'pe_percentile': (15,85), 'pb_percentile': (15,85),
        'ps_percentile': (15,85), 'dividend_yield': (0.3,5),
    }

    @classmethod
    def _get_benchmark(cls, industry, indicator):
        industry_group = cls.INDUSTRIES.get(industry, '制造')
        benchmarks = cls.INDUSTRY_BENCHMARKS.get(industry_group, cls.DEFAULT_BENCHMARK)
        return benchmarks.get(indicator, cls.DEFAULT_BENCHMARK.get(indicator, (5, 80)))

    @classmethod
    def _score_indicator(cls, value, benchmark, higher_better):
        """将指标值映射到0-100分"""
        low, high = benchmark
        if high == low:
            return 50
        pct = (value - low) / (high - low)
        pct = max(0, min(1, pct))
        if higher_better:
            pct = 1 - pct  # 对于越低越好的指标，反转
        # 使用非线性映射让分数更有区分度
        if pct <= 0.3:
            score = pct / 0.3 * 40
        elif pct <= 0.7:
            score = 40 + (pct - 0.3) / 0.4 * 40
        else:
            score = 80 + (pct - 0.7) / 0.3 * 20
        return round(score, 1)

    @classmethod
    def diagnose(cls, company_data):
        """
        执行诊断
        company_data: {indicator_name: value, ...} + 'industry': str
        返回: {dimension_scores: {}, total_score: float, rating: str, details: {}}
        """
        industry = company_data.get('industry', '制造')
        dimension_results = {}
        total_score = 0

        for dim_name, dim_config in cls.DIMENSIONS.items():
            dim_score = 0
            indicator_details = []
            for i, indicator in enumerate(dim_config['indicators']):
                value = company_data.get(indicator, 0)
                benchmark = cls._get_benchmark(industry, indicator)
                score = cls._score_indicator(value, benchmark, dim_config['higher_better'][i])
                dim_score += score
                indicator_details.append({
                    'name': dim_config['names'][i],
                    'value': value,
                    'score': score,
                    'benchmark_low': benchmark[0],
                    'benchmark_high': benchmark[1],
                })
            # 维度内等权平均
            n = len(dim_config['indicators'])
            dim_avg = round(dim_score / n, 1) if n > 0 else 0
            dimension_results[dim_name] = {
                'score': dim_avg,
                'weight': dim_config['weight'],
                'details': indicator_details,
            }
            total_score += dim_avg * dim_config['weight']

        total_score = round(total_score, 1)

        # 评级
        if total_score >= 85: rating = 'A'
        elif total_score >= 70: rating = 'B'
        elif total_score >= 55: rating = 'C'
        elif total_score >= 40: rating = 'D'
        else: rating = 'E'

        rating_names = {'A': '优秀', 'B': '健康', 'C': '关注', 'D': '谨慎', 'E': '高危'}
        rating_colors = {'A': '#10B981', 'B': '#84CC16', 'C': '#F59E0B', 'D': '#F97316', 'E': '#EF4444'}

        return {
            'dimensions': dimension_results,
            'total_score': total_score,
            'rating': rating,
            'rating_name': rating_names[rating],
            'rating_color': rating_colors[rating],
            'industry': industry,
            'diagnosis_time': datetime.now().strftime('%Y-%m-%d %H:%M'),
        }


# ============================================================
# 异常检测引擎
# ============================================================
class AnomalyEngine:
    """6类异常规则 + ST风险预测"""

    ANOMALY_RULES = [
        {
            'id': 1, 'name': '营收利润背离', 'type': 'rule',
            'description': '营收同比增长但扣非净利润同比下降',
            'check': lambda d: d.get('revenue_growth', 0) > 0 and d.get('profit_growth', 0) < -5,
            'severity': 'orange',
            'detail': lambda d: f"营收同比+{d.get('revenue_growth',0):.1f}%，扣非净利润同比{d.get('profit_growth',0):.1f}%，背离幅度{abs(d.get('revenue_growth',0)-d.get('profit_growth',0)):.1f}%",
        },
        {
            'id': 2, 'name': '存货异常堆积', 'type': 'rule',
            'description': '存货增速显著高于营收增速',
            'check': lambda d: d.get('inventory_growth', 0) > d.get('revenue_growth', 0) * 1.5 and d.get('inventory_growth', 0) > 10,
            'severity': 'orange',
            'detail': lambda d: f"存货增速{d.get('inventory_growth',0):.1f}% vs 营收增速{d.get('revenue_growth',0):.1f}%，比值{d.get('inventory_growth',0)/max(d.get('revenue_growth',0),1):.1f}×",
        },
        {
            'id': 3, 'name': '经营现金流恶化', 'type': 'rule',
            'description': '经营活动现金流净额持续低于净利润',
            'check': lambda d: d.get('ocf_to_ni', 2) < 0.5,
            'severity': 'orange',
            'detail': lambda d: f"经营现金流/净利润 = {d.get('ocf_to_ni',0):.2f}，连续低于0.5阈值",
        },
        {
            'id': 4, 'name': '债务结构突变', 'type': 'rule',
            'description': '短期有息负债骤增',
            'check': lambda d: d.get('short_debt_growth', 0) > 40 and d.get('debt_ratio', 0) > 55,
            'severity': 'red',
            'detail': lambda d: f"短期借款增速{d.get('short_debt_growth',0):.1f}%，资产负债率{d.get('debt_ratio',0):.1f}%",
        },
        {
            'id': 5, 'name': '关联交易异常', 'type': 'rule',
            'description': '关联销售占比显著高于同业',
            'check': lambda d: d.get('related_sales_ratio', 0) > 25,
            'severity': 'orange',
            'detail': lambda d: f"关联销售占比{d.get('related_sales_ratio',0):.1f}%，高于25%阈值",
        },
        {
            'id': 6, 'name': '商誉减值风险', 'type': 'rule',
            'description': '商誉占净资产比例过高',
            'check': lambda d: d.get('goodwill_to_equity', 0) > 25,
            'severity': 'red',
            'detail': lambda d: f"商誉/净资产 = {d.get('goodwill_to_equity',0):.1f}%，高于25%阈值",
        },
    ]

    @classmethod
    def detect_anomalies(cls, company_data):
        """检测所有异常"""
        results = []
        triggered_count = 0
        for rule in cls.ANOMALY_RULES:
            try:
                triggered = rule['check'](company_data)
                detail = rule['detail'](company_data) if triggered else ''
                if triggered:
                    triggered_count += 1
            except Exception as e:
                triggered = False
                detail = ''
            results.append({
                'id': rule['id'],
                'name': rule['name'],
                'type': rule['type'],
                'description': rule['description'],
                'triggered': triggered,
                'severity': rule['severity'] if triggered else 'gray',
                'detail': detail,
                'status_text': '已触发' if triggered else '未触发',
            })

        # ST风险概率（简化逻辑回归模拟）
        st_prob = cls._predict_st_risk(company_data)

        return {
            'anomalies': results,
            'triggered_count': triggered_count,
            'total_rules': len(cls.ANOMALY_RULES),
            'st_risk': st_prob,
        }

    @classmethod
    def _predict_st_risk(cls, d):
        """简化版ST风险预测（基于财务规则）"""
        risk_score = 0
        factors = []

        # 连续亏损
        if d.get('profit_growth', 0) < -30 and d.get('deducted_profit_ratio', 100) < 50:
            risk_score += 35
            factors.append({'name': '连续两年扣非净利润大幅下滑', 'weight': 35})

        # 高负债+低现金流
        if d.get('debt_ratio', 0) > 65 and d.get('ocf_to_ni', 2) < 0.3:
            risk_score += 25
            factors.append({'name': '高负债叠加现金流恶化', 'weight': 25})

        # 营收持续下滑
        if d.get('revenue_growth', 0) < -15:
            risk_score += 20
            factors.append({'name': '营收持续大幅下滑', 'weight': 20})

        # 应收账款异常
        if d.get('receivables_turnover', 10) < 2:
            risk_score += 12
            factors.append({'name': '应收账款周转过慢', 'weight': 12})

        # 总资产周转低+亏损
        if d.get('asset_turnover', 1) < 0.3 and d.get('roe', 0) < 0:
            risk_score += 8
            factors.append({'name': '资产运营效率低且亏损', 'weight': 8})

        risk_score = min(risk_score, 98)
        if not factors:
            risk_score = 5
            factors.append({'name': '未检测到显著风险因子', 'weight': 5})

        return {
            'probability': round(risk_score, 1),
            'level': 'low' if risk_score < 30 else ('medium' if risk_score < 60 else ('high' if risk_score < 80 else 'critical')),
            'level_text': '低风险' if risk_score < 30 else ('关注' if risk_score < 60 else ('高风险' if risk_score < 80 else '极高风险')),
            'level_color': '#10B981' if risk_score < 30 else ('#F59E0B' if risk_score < 60 else ('#F97316' if risk_score < 80 else '#EF4444')),
            'top_factors': factors[:5],
        }


# ============================================================
# 情景推演引擎
# ============================================================
class ScenarioEngine:
    """情景推演"""

    @classmethod
    def simulate(cls, base_data, assumptions):
        """
        base_data: 当前财务数据
        assumptions: 用户调整的假设参数
        """
        # 提取基准数据
        last_revenue = base_data.get('revenue', 100)  # 亿元
        gross_margin = assumptions.get('gross_margin', base_data.get('gross_margin', 30)) / 100
        sg_ratio = assumptions.get('sg_ratio', base_data.get('sg_ratio', 15)) / 100
        rd_ratio = assumptions.get('rd_ratio', base_data.get('rd_ratio', 5)) / 100
        revenue_growth = assumptions.get('revenue_growth', base_data.get('revenue_growth', 10)) / 100
        tax_rate = 0.25
        interest_rate = assumptions.get('interest_rate', 4) / 100
        total_debt = base_data.get('total_debt', last_revenue * 0.4)
        depreciation = last_revenue * 0.03
        capex_ratio = assumptions.get('capex_ratio', 8) / 100

        # 推演
        new_revenue = last_revenue * (1 + revenue_growth)
        gross_profit = new_revenue * gross_margin
        sga = new_revenue * sg_ratio
        rd = new_revenue * rd_ratio
        ebit = gross_profit - sga - rd - depreciation
        interest = total_debt * interest_rate
        pretax = ebit - interest
        net_profit = pretax * (1 - tax_rate)
        ocf = net_profit + depreciation - new_revenue * 0.05  # 简化的营运资本变动
        capex = new_revenue * capex_ratio
        fcf = ocf - capex

        total_assets = new_revenue * 1.2  # 简化
        equity = total_assets - total_debt
        new_roe = (net_profit / equity * 100) if equity > 0 else 0
        new_debt_ratio = (total_debt / total_assets * 100) if total_assets > 0 else 0

        return {
            'income': {
                'revenue': round(new_revenue, 2),
                'gross_profit': round(gross_profit, 2),
                'ebit': round(ebit, 2),
                'net_profit': round(net_profit, 2),
            },
            'cashflow': {
                'ocf': round(ocf, 2),
                'capex': round(capex, 2),
                'fcf': round(fcf, 2),
            },
            'ratios': {
                'roe': round(new_roe, 2),
                'debt_ratio': round(new_debt_ratio, 2),
                'net_margin': round(net_profit / new_revenue * 100, 2) if new_revenue > 0 else 0,
            },
        }

    @classmethod
    def compare_scenarios(cls, base_data):
        """生成乐观/中性/悲观三情景"""
        scenarios = {
            'optimistic': {
                'name': '乐观情景',
                'assumptions': {
                    'revenue_growth': base_data.get('revenue_growth', 10) + 8,
                    'gross_margin': base_data.get('gross_margin', 30) + 3,
                    'sg_ratio': base_data.get('sg_ratio', 15) - 2,
                    'rd_ratio': base_data.get('rd_ratio', 5),
                    'interest_rate': base_data.get('interest_rate', 4),
                    'capex_ratio': base_data.get('capex_ratio', 8),
                }
            },
            'base': {
                'name': '中性情景',
                'assumptions': {
                    'revenue_growth': base_data.get('revenue_growth', 10),
                    'gross_margin': base_data.get('gross_margin', 30),
                    'sg_ratio': base_data.get('sg_ratio', 15),
                    'rd_ratio': base_data.get('rd_ratio', 5),
                    'interest_rate': base_data.get('interest_rate', 4),
                    'capex_ratio': base_data.get('capex_ratio', 8),
                }
            },
            'pessimistic': {
                'name': '悲观情景',
                'assumptions': {
                    'revenue_growth': base_data.get('revenue_growth', 10) - 10,
                    'gross_margin': base_data.get('gross_margin', 30) - 5,
                    'sg_ratio': base_data.get('sg_ratio', 15) + 3,
                    'rd_ratio': base_data.get('rd_ratio', 5) + 1,
                    'interest_rate': base_data.get('interest_rate', 4) + 2,
                    'capex_ratio': base_data.get('capex_ratio', 8),
                }
            },
        }
        results = {}
        for key, sc in scenarios.items():
            results[key] = {
                'name': sc['name'],
                'assumptions': sc['assumptions'],
                'result': cls.simulate(base_data, sc['assumptions']),
            }
        return results


# ============================================================
# 估值引擎
# ============================================================
class ValuationEngine:
    """多模型估值 + 同业对标"""

    @classmethod
    def valuate(cls, company_data):
        """多模型估值"""
        eps = company_data.get('eps', 1.5)
        bvps = company_data.get('bvps', 8)
        current_pe = company_data.get('pe', 18)
        current_pb = company_data.get('pb', 2.5)
        current_ps = company_data.get('ps', 3.0)
        pe_median_5y = company_data.get('pe_median_5y', 20)
        pb_median_5y = company_data.get('pb_median_5y', 3.0)
        ps_median_5y = company_data.get('ps_median_5y', 3.5)

        results = {}

        # PE估值
        pe_pct = round(current_pe / pe_median_5y * 50, 1) if pe_median_5y > 0 else 50
        pe_level = '低估' if pe_pct < 35 else ('合理' if pe_pct < 65 else '高估')
        results['pe'] = {
            'name': 'PE估值',
            'current': current_pe,
            'median_5y': pe_median_5y,
            'percentile': min(pe_pct, 95),
            'level': pe_level,
            'fair_value': round(eps * pe_median_5y, 2),
        }

        # PB估值
        pb_pct = round(current_pb / pb_median_5y * 50, 1) if pb_median_5y > 0 else 50
        pb_level = '低估' if pb_pct < 35 else ('合理' if pb_pct < 65 else '高估')
        results['pb'] = {
            'name': 'PB估值',
            'current': current_pb,
            'median_5y': pb_median_5y,
            'percentile': min(pb_pct, 95),
            'level': pb_level,
            'fair_value': round(bvps * pb_median_5y, 2),
        }

        # PS估值
        sps = company_data.get('sps', eps * 4)
        ps_pct = round(current_ps / ps_median_5y * 50, 1) if ps_median_5y > 0 else 50
        ps_level = '低估' if ps_pct < 35 else ('合理' if ps_pct < 65 else '高估')
        results['ps'] = {
            'name': 'PS估值',
            'current': current_ps,
            'median_5y': ps_median_5y,
            'percentile': min(ps_pct, 95),
            'level': ps_level,
            'fair_value': round(sps * ps_median_5y, 2),
        }

        # 格雷厄姆估值
        graham_value = round(np.sqrt(22.5 * eps * bvps), 2)
        results['graham'] = {
            'name': '格雷厄姆估值',
            'fair_value': graham_value,
            'formula': '√(22.5 × EPS × BVPS)',
        }

        return results

    @classmethod
    def find_peers(cls, company_data, all_companies):
        """基于余弦相似度寻找可比公司"""
        # 特征向量
        features = ['revenue_growth', 'gross_margin', 'net_margin', 'roe',
                    'debt_ratio', 'pe', 'pb']
        target_vec = np.array([company_data.get(f, 0) for f in features], dtype=float)

        peers = []
        for c in all_companies:
            if c.get('code') == company_data.get('code'):
                continue
            c_vec = np.array([c.get(f, 0) for f in features], dtype=float)
            dot = np.dot(target_vec, c_vec)
            norm = np.linalg.norm(target_vec) * np.linalg.norm(c_vec)
            sim = dot / norm if norm > 0 else 0
            peers.append({
                'code': c.get('code', ''),
                'name': c.get('name', ''),
                'similarity': round(max(0, sim) * 100, 1),
                'indicators': {f: c.get(f, 0) for f in features},
            })

        peers.sort(key=lambda x: x['similarity'], reverse=True)
        return peers[:5]
