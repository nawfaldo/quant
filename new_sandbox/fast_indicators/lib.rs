//! new_sandbox/fast_indicators: the slow per-bar loops of `cfd_context`, compiled. Called through ctypes
//! from `cfd_context` (`_RUST`), which keeps the Python version as the
//! fallback and as the reference.
//!
//! EVERY FUNCTION IS BIT-IDENTICAL TO ITS PYTHON TWIN: the same operations in
//! the same order on IEEE f64, no fused multiply-add, no reordering. Python's
//! `sum()` over floats is Neumaier-compensated since 3.12, so `py_sum` below
//! reproduces CPython's loop exactly, including how the first term enters.
//! A missing value (`None` in Python) arrives as NaN; an output that Python
//! leaves as `None` comes back as NaN and is mapped back by the caller.

use std::collections::VecDeque;

/// CPython 3.12+ `sum(iterable)` with the default start 0, for an iterable of
/// floats: `0 + first` (int + float), then Neumaier's compensated loop, and the
/// compensation added at the end only if it is non-zero and finite.
struct PySum {
    started: bool,
    f: f64,
    c: f64,
}

impl PySum {
    fn new() -> Self {
        PySum { started: false, f: 0.0, c: 0.0 }
    }
    #[inline]
    fn add(&mut self, x: f64) {
        if !self.started {
            self.started = true;
            self.f = 0.0 + x;
            return;
        }
        let t = self.f + x;
        if self.f.abs() >= x.abs() {
            self.c += (self.f - t) + x;
        } else {
            self.c += (x - t) + self.f;
        }
        self.f = t;
    }
    fn total(&self) -> f64 {
        if self.c != 0.0 && self.c.is_finite() {
            self.f + self.c
        } else {
            self.f
        }
    }
}

unsafe fn slice<'a>(p: *const f64, n: usize) -> &'a [f64] {
    std::slice::from_raw_parts(p, n)
}

unsafe fn slice_mut<'a>(p: *mut f64, n: usize) -> &'a mut [f64] {
    std::slice::from_raw_parts_mut(p, n)
}

/// `cfd_context.cci` after `typical` and `means` (= `sma(typical, period)`).
#[no_mangle]
pub unsafe extern "C" fn cci(typical: *const f64, means: *const f64, n: usize,
                             period: usize, out: *mut f64) {
    let (typical, means, out) = (slice(typical, n), slice(means, n), slice_mut(out, n));
    for v in out.iter_mut() {
        *v = f64::NAN;
    }
    if period == 0 || n < period {
        return;
    }
    for index in (period - 1)..n {
        let mean = means[index];
        let mut s = PySum::new();
        for &value in &typical[index + 1 - period..=index] {
            s.add((value - mean).abs());
        }
        let deviation = s.total() / period as f64;
        if deviation > 1e-15 {
            out[index] = (typical[index] - mean) / (0.015 * deviation);
        }
    }
}

/// `cfd_context.quantile_channel`: `(upper, lower)` from one sorted window a bar.
#[no_mangle]
pub unsafe extern "C" fn quantile_channel(values: *const f64, n: usize, period: usize,
                                          quantile: f64, upper: *mut f64, lower: *mut f64,
                                          has: *mut u8) {
    let values = slice(values, n);
    let (upper, lower) = (slice_mut(upper, n), slice_mut(lower, n));
    let has = std::slice::from_raw_parts_mut(has, n);
    for i in 0..n {
        upper[i] = f64::NAN;
        lower[i] = f64::NAN;
        has[i] = 0;
    }
    if period < 5 || !(0.5 < quantile && quantile < 1.0) || n < period {
        return;
    }
    let pick = |window: &[f64], share: f64| -> f64 {
        let position = share * (window.len() - 1) as f64;
        let low = position.floor() as usize;
        let high = (window.len() - 1).min(low + 1);
        let weight = position - low as f64;
        window[low] * (1.0 - weight) + window[high] * weight
    };
    // The window's valid values kept sorted as it slides: insert the arriving
    // value, remove the departing one. The sorted contents are exactly what a
    // fresh sort of the window would give, so every pick is the same.
    let mut window: Vec<f64> = Vec::with_capacity(period);
    let place = |w: &Vec<f64>, v: f64| -> usize { w.partition_point(|&x| x < v) };
    for index in 0..n {
        let v = values[index];
        if v == v {
            let at = place(&window, v);
            window.insert(at, v);
        }
        if index >= period {
            let gone = values[index - period];
            if gone == gone {
                let at = place(&window, gone);   // first element equal to `gone`
                window.remove(at);
            }
        }
        if index + 1 < period || window.len() < period {
            continue;
        }
        upper[index] = pick(&window, quantile);
        lower[index] = pick(&window, 1.0 - quantile);
        has[index] = 1;
    }
}

/// `cfd_context.rolling_extreme`: extreme of the `period` bars BEFORE each
/// index, by the same monotone queue (ties popped, `>=` / `<=`).
#[no_mangle]
pub unsafe extern "C" fn rolling_extreme(values: *const f64, n: usize, period: usize,
                                         maximum: u8, out: *mut f64, has: *mut u8) {
    let (values, out) = (slice(values, n), slice_mut(out, n));
    let has = std::slice::from_raw_parts_mut(has, n);
    let mut queue: VecDeque<usize> = VecDeque::new();
    for index in 0..n {
        while let Some(&front) = queue.front() {
            if (front as i64) <= index as i64 - 1 - period as i64 {
                queue.pop_front();
            } else {
                break;
            }
        }
        match queue.front() {
            Some(&front) => { out[index] = values[front]; has[index] = 1; }
            None => { out[index] = f64::NAN; has[index] = 0; }
        }
        let value = values[index];
        while let Some(&back) = queue.back() {
            let pop = if maximum != 0 { value >= values[back] } else { value <= values[back] };
            if pop { queue.pop_back(); } else { break; }
        }
        queue.push_back(index);
    }
}

/// `cfd_context.frac_diff` after `logs` (NaN = None) and `weights`.
#[no_mangle]
pub unsafe extern "C" fn frac_diff(logs: *const f64, n: usize, weights: *const f64,
                                   span: usize, out: *mut f64) {
    let (logs, weights, out) = (slice(logs, n), slice(weights, span), slice_mut(out, n));
    for v in out.iter_mut() {
        *v = f64::NAN;
    }
    if span == 0 || n < span {
        return;
    }
    for index in (span - 1)..n {
        let window = &logs[index + 1 - span..=index];
        if window.iter().any(|v| v.is_nan()) {
            continue;
        }
        let mut s = PySum::new();
        for (k, w) in weights.iter().enumerate() {
            s.add(w * window[span - 1 - k]);
        }
        out[index] = s.total();
    }
}

/// `cfd_context.mann_kendall_z` (NaN = None resets the window).
#[no_mangle]
pub unsafe extern "C" fn mann_kendall_z(values: *const f64, n: usize, period: usize,
                                        root: f64, out: *mut f64) {
    let (values, out) = (slice(values, n), slice_mut(out, n));
    for v in out.iter_mut() {
        *v = f64::NAN;
    }
    let mut window: VecDeque<f64> = VecDeque::with_capacity(period + 1);
    let mut score: i64 = 0;
    let cmp = |a: f64, b: f64| -> i64 { if a > b { 1 } else if a < b { -1 } else { 0 } };
    for index in 0..n {
        let value = values[index];
        if value.is_nan() {
            window.clear();
            score = 0;
            continue;
        }
        for &other in window.iter() {
            score += cmp(value, other);
        }
        window.push_back(value);
        if window.len() > period {
            let gone = window.pop_front().unwrap();
            for &other in window.iter() {
                score -= cmp(other, gone);
            }
        }
        if window.len() < period {
            continue;
        }
        out[index] = if score > 0 {
            (score - 1) as f64 / root
        } else if score < 0 {
            (score + 1) as f64 / root
        } else {
            0.0
        };
    }
}

/// `cfd_context.rolling_min`: Python's `min(slice)` -- the first element, then
/// replaced by any later element strictly less than it.
#[no_mangle]
pub unsafe extern "C" fn rolling_min(values: *const f64, n: usize, period: usize,
                                     out: *mut f64) {
    let (values, out) = (slice(values, n), slice_mut(out, n));
    for v in out.iter_mut() {
        *v = f64::NAN;
    }
    if period == 0 || n < period {
        return;
    }
    for index in (period - 1)..n {
        let w = &values[index + 1 - period..=index];
        let mut m = w[0];
        for &x in &w[1..] {
            if x < m {
                m = x;
            }
        }
        out[index] = m;
    }
}
