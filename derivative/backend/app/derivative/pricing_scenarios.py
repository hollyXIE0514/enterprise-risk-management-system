"""Synthetic futures dynamics. Only the ATM scale is fitted, all shapes are hypotheses."""
from datetime import date
from functools import lru_cache
from math import ceil, exp, expm1, log, pi, sqrt

import numpy as np

from .pricing_analytic import price_black76
from .pricing_ensemble import _check, _simulation_check, GRID_LIMIT

MODELS = ('BLACK_SMILE', 'HESTON', 'MERTON', 'BATES', 'SCHWARTZ_SMITH', 'DUPIRE')
SV = ('HESTON', 'BATES')
JUMPS = ('MERTON', 'BATES')
MIXTURE = ('BLACK_SMILE', 'DUPIRE')


def exclusion(q, model):
    if q['exercise_style'] == 'AMERICAN':
        if model not in ('SCHWARTZ_SMITH', 'DUPIRE'):
            return '该实现未处理美式提前行权'
    elif 'observation_dates' in q:
        if model == 'BLACK_SMILE':
            return '单个执行价隐波无法确定观察日之间的联合分布'
    elif model == 'DUPIRE':
        return '与微笑曲面共享欧式终值分布，不重复计数'
    elif model == 'SCHWARTZ_SMITH':
        return '同一月份匹配平值后欧式价格与平坦 Black-76 重合'
    return None


def solve(target, price, lo, hi):
    if not price(lo) <= target <= price(hi):
        raise ValueError('给定形状无法匹配该平值或行权价，停止对照')
    for _ in range(36):
        mid = (lo+hi)/2
        if price(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo+hi)/2


def ss_variance(p, start, end):
    """Integrated risk-neutral log variance for one fixed futures delivery."""
    k, delivery = p['decay'], p['delivery_years']
    a, b = p['short_vol'], p['long_vol']
    def integral(rate):
        return exp(-rate*(delivery-end))*(-expm1(-rate*(end-start)))/rate
    return (a*a*integral(2*k) + b*b*(end-start)
            + 2*p['correlation']*a*b*integral(k))


def local_var(p, x, t):
    # Dupire projection of a 50:50 lognormal mixture. x = log(F_t / F_0).
    a, b = p['low_vol'], p['high_vol']
    t = max(t, 1e-12)
    ratio = log(a/b) + .5*x*x*(1/a**2-1/b**2)/t + (a*a-b*b)*t/8
    return b*b + (a*a-b*b)/(1+np.exp(np.clip(ratio, -60, 60)))


def fourier(model, p, f, strike, right, fine=False):
    """Lewis integral for the martingale log return, with compensated lognormal jumps."""
    F, t, s = f['forward'], f['expiry_years'], p['diffusion']
    step, limit = (.0625, 420) if fine else (.125, 260)
    u = np.arange(0, limit+step, step)
    z = u-.5j
    h = z*z+1j*z
    if model in SV:
        k, eta = p['reversion'], p['vol_of_vol']
        a = k-p['rho']*eta*1j*z
        d = np.sqrt(a*a+eta*eta*h)
        g = (a-d)/(a+d)
        e = np.exp(-d*t)
        c = k*((a-d)*t-2*np.log((1-g*e)/(1-g)))
        log_phi = (s/eta)**2*(c+(a-d)*(1-e)/(1-g*e))
    else:
        log_phi = -.5*s*s*t*h
    if model in JUMPS:
        mu, v = p['jump_mean'], p['jump_sd']**2
        log_phi += p['intensity']*t*(np.exp(1j*z*mu-.5*v*z*z)-1-1j*z*expm1(mu+.5*v))
    integrand = np.exp(1j*u*log(F/strike)+log_phi).real/(u*u+.25)
    shared = sqrt(F*strike)/pi*float(np.trapezoid(integrand, dx=step))
    return exp(-f['annual_rate']*t)*((F if right=='CALL' else strike)-shared)


def black(f, strike, right, vol):
    t = f['expiry_years']
    return price_black76(f['forward'], strike, vol, t, exp(-f['annual_rate']*t), right)


def mixture(f, strike, right, p):
    return sum(black(f, strike, right, p[k]) for k in ('low_vol','high_vol'))/2


@lru_cache(maxsize=64)
def fit(model, factors, month):
    f = dict(factors)
    F, t, vol = f['forward'], f['expiry_years'], f['volatility']
    if vol <= 0 or model not in MODELS:
        raise ValueError('扩展模型需要正波动率及已登记的模型')
    target = black(f, F, 'CALL', vol)
    if model in MIXTURE:
        def shape(s):
            return dict(low_vol=.7*s, high_vol=1.3*s, low_weight=.5)
        scale = solve(target, lambda s: mixture(f,F,'CALL',shape(s)), .1*vol, 2*vol)
        p = shape(scale)
        check = mixture(f, F, 'CALL', p)
    elif model == 'SCHWARTZ_SMITH':
        # The synthetic series specifies a delivery month, not a last trading date.
        delivery = (date.fromisoformat(month+'-01')-date.fromisoformat(f.pop('as_of'))).days/365
        if delivery < t:
            raise ValueError('合约月首日早于行权日，无法使用该仿真到期假设')
        p = dict(delivery_years=delivery, decay=4., short_vol=1., long_vol=.55, correlation=.2)
        scale = vol*sqrt(t/ss_variance(p,0,t))
        p.update(short_vol=scale, long_vol=.55*scale)
        check = black(f, F, 'CALL', sqrt(ss_variance(p,0,t)/t))
    else:
        p = {}
        if model in JUMPS:
            p.update(intensity=.9, jump_mean=-.075, jump_sd=.13)
        def shape(s):
            out = dict(p, diffusion=s)
            if model in SV:
                out.update(reversion=3., rho=-.5, vol_of_vol=1.4*s, v0=s*s, theta=s*s)
            return out
        scale = solve(target, lambda s: fourier(model,shape(s),f,F,'CALL'), .001, 2*vol)
        p = shape(scale)
        check = fourier(model,p,f,F,'CALL',True)
    _check(check, target, .01)
    return {k: round(v, 12) for k,v in p.items()}, round(target, 8)


def american(model, p, f, strike, right, n):
    """Explicit log-space obstacle solver, positive time-step weights."""
    F, t, r = f['forward'], f['expiry_years'], f['annual_rate']
    width = max(1., 7*f['volatility']*sqrt(t), abs(log(strike/F))+.6)
    dx = width/n
    x = np.arange(-n,n+1)*dx
    intrinsic = np.maximum((F*np.exp(x)-strike)*(1 if right=='CALL' else -1), 0.)
    values = intrinsic.copy()
    bound = p['high_vol']**2 if model=='DUPIRE' else (p['short_vol']+p['long_vol'])**2
    steps = max(40, ceil(t*bound/(.9*dx*dx)))
    if steps > 12000 or dx >= 2 or r < 0:
        raise ValueError('超出美式网格的仿真适用范围')
    dt = t/steps
    for j in range(steps-1, -1, -1):
        var = (local_var(p,x[1:-1],(j+.5)*dt)*dt if model=='DUPIRE'
               else ss_variance(p,j*dt,(j+1)*dt))
        w = var/(dx*dx)
        hold = exp(-r*dt)*((1-w)*values[1:-1] +
                w*((.5+dx/4)*values[:-2]+(.5-dx/4)*values[2:]))
        values[1:-1] = np.maximum(intrinsic[1:-1], hold)
    return float(values[n])


@lru_cache(maxsize=256)
def vanilla(model, factors, params, right, strike, early):
    f, p = dict(factors), dict(params)
    if early:
        fine, ref, coarse = (american(model,p,f,strike,right,n) for n in (320,200,128))
        return _check(fine, ref, GRID_LIMIT, coarse=coarse, method='AMERICAN_FD_320',
                      reference_method='AMERICAN_FD_200_128')
    if model=='BLACK_SMILE':
        ref = mixture(f,strike,right,p)
        iv = solve(ref, lambda s: black(f,strike,right,s), .5*p['low_vol'], 2*p['high_vol'])
        return _check(black(f,strike,right,iv), ref, .01, strike_iv=iv,
                      method='BLACK76_SMILE', reference_method='LOGNORMAL_MIXTURE')
    return _check(fourier(model,p,f,strike,right,True), fourier(model,p,f,strike,right),
                  .05, method='FOURIER_420', reference_method='FOURIER_260')


def paths(model, p, t, times, count, steps, seed):
    """Fix only on the contract schedule. Stream independent Gaussian and jump shocks."""
    rng = np.random.default_rng(seed)
    x = np.zeros(count)
    variance = np.full(count, p.get('v0',0.))
    levels = []
    start = 0.
    for end in times:
        n = max(1, ceil((end-start)*steps/t)) if model in (*SV,'DUPIRE') else 1
        dt = (end-start)/n
        for j in range(n):
            now = start+j*dt
            z = rng.standard_normal(count)
            if model in SV:
                v = np.maximum(variance, 0.)
                dv = v*dt
                rho = p['rho']
                variance += (p['reversion']*(p['theta']-v)*dt + p['vol_of_vol']*
                             np.sqrt(dv)*(rho*z+sqrt(1-rho*rho)*rng.standard_normal(count)))
            elif model=='DUPIRE':
                dv = local_var(p,x,now)*dt
            elif model=='SCHWARTZ_SMITH':
                dv = ss_variance(p,now,now+dt)
            else:
                dv = p['diffusion']**2*dt
            x += np.sqrt(dv)*z-.5*dv
            if model in JUMPS:
                m, s, lam = p['jump_mean'], p['jump_sd'], p['intensity']
                k = rng.poisson(lam*dt,count)
                x += k*m+s*np.sqrt(k)*rng.standard_normal(count)-lam*dt*expm1(m+.5*s*s)
        levels.append(np.exp(x))
        start = end
    return np.array(levels)


def path_check(q, f, samples, target):
    F, t = f['forward'], f['expiry_years']
    df = exp(-f['annual_rate']*t)
    sign = 1 if q['right']=='CALL' else -1
    def mark(levels):
        control = df*F*np.maximum(sign*(levels[-1]-1),0.)
        strike = q['strike_cny_per_tonne']
        if 'barrier_type' in q:
            hit = (sign*(levels*F-q['barrier_cny_per_tonne'])>=0).any(axis=0)
            payoff = df*np.maximum(sign*(levels[-1]*F-strike),0.)*hit
        else:
            payoff = df*np.maximum(sign*(levels.mean(axis=0)*F-strike),0.)
        # Fixed coefficients avoid estimating a regression on the pricing sample.
        adjusted = payoff - (1. if 'barrier_type' in q else .6)*(control-target)
        return float(adjusted.mean()), float(adjusted.std(ddof=1)/sqrt(len(control)))
    (v,se), (ref,err) = map(mark,samples)
    return _simulation_check(f,v,ref,se,err,method='FIXING_MC_CV',reference_method='INDEPENDENT_MC_CV',
                             paths=24576, seed=7919, reference_paths=12288, reference_seed=104729)
