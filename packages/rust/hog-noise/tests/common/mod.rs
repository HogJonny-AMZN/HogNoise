//! The vectors' reader and the comparisons, the crate's own (the Rust spec's R2): `vectors/README.md`, *The manifest*
//! and *How a case is compared*, as `hog_noise.conformance` reads and judges them. Proven by `tests/harness.rs`.
#![expect(
    dead_code,
    reason = "each test target uses its own part of this module"
)]
#![expect(
    clippy::neg_cmp_op_on_partial_ord,
    reason = "`!(d <= bound)` is deliberate: a NaN difference is past every bound, as `hog_noise.conformance` counts it"
)]

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

use hog_noise::{NoiseParams, ParamValue, Sampler};
use serde_json::Value;
use sha2::{Digest, Sha256};

/// The manifest format this reader reads.
pub const FORMAT: i64 = 2;

/// The outputs this build has an entry point for; a case with another is unsupported, as `output:<name>`.
pub const OUTPUTS_PORTED: &[&str] = &["noise", "warp", "gradient"];

/// The repository's `vectors/`, from the crate's folder.
pub fn vectors_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../vectors")
}

/// How a grid point set's coordinates were made (the manifest's `from`).
#[derive(Clone, Debug, PartialEq)]
pub struct Grid {
    pub start: [i64; 3],
    pub shape: [usize; 3],
    pub scales: [f64; 3],
    pub order: char,
}

#[derive(Clone, Debug, PartialEq)]
pub struct PointSet {
    pub name: String,
    pub dims: usize,
    pub count: usize,
    pub axes: Vec<Vec<f32>>,
    pub from: Option<Grid>,
}

#[derive(Clone, Debug)]
pub struct Case {
    pub id: String,
    pub set: String,
    pub params: NoiseParams,
    pub point_set: String,
    pub output: String,
    pub file: String,
    pub compare: Value,
    pub values: Vec<f32>,
}

pub struct Vectors {
    pub root: PathBuf,
    pub point_sets: BTreeMap<String, PointSet>,
    pub cases: Vec<Case>,
}

/// One case's outcome. `Unsupported` carries the capabilities it was refused for.
#[derive(Clone, Debug, PartialEq)]
pub enum Verdict {
    Pass,
    Fail(String),
    Advisory(String),
    Unsupported(Vec<String>),
}

/// A manifest path, refused before use when it is empty, uses `\`, is absolute or has a drive, or has a `..`.
fn inside(root: &Path, rel: &str) -> Result<PathBuf, String> {
    let bytes = rel.as_bytes();
    let drive = bytes.len() >= 2 && bytes[1] == b':' && bytes[0].is_ascii_alphabetic();
    if rel.is_empty() || rel.contains('\\') || rel.contains('\0') || rel.starts_with('/') || drive {
        return Err(format!(
            "{rel:?}: a manifest path is relative, uses '/', and stays inside the folder"
        ));
    }
    if rel.split('/').any(|part| part == "..") {
        return Err(format!(
            "{rel:?}: a manifest path is relative, uses '/', and stays inside the folder"
        ));
    }
    let path = root.join(rel);
    // A link that resolves outside is refused too; a path that does not exist is the reader's to report as missing
    if let (Ok(real), Ok(base)) = (path.canonicalize(), root.canonicalize())
        && !real.starts_with(&base)
    {
        return Err(format!(
            "{rel:?}: resolves outside {}, so it stays inside the folder only by name",
            base.display()
        ));
    }
    Ok(path)
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

struct Reader<'a> {
    root: &'a Path,
    digests: &'a serde_json::Map<String, Value>,
}

impl Reader<'_> {
    fn read(&self, rel: &str, count: usize) -> Result<Vec<f32>, String> {
        let Some(want) = self.digests.get(rel).and_then(Value::as_str) else {
            return Err(format!(
                "{rel} is named in the manifest but has no digest in files"
            ));
        };
        let path = inside(self.root, rel)?;
        let data = match fs::read(&path) {
            Ok(data) => data,
            Err(e) if e.kind() == ErrorKind::NotFound => return Err(format!("{rel}: missing")),
            Err(e) => return Err(format!("{rel}: cannot be read ({e})")),
        };
        if hex(&Sha256::digest(&data)) != want {
            return Err(format!("{rel}: its sha256 does not match the manifest"));
        }
        if data.len() != count * 4 {
            return Err(format!(
                "{rel}: {} float32 values, expected {count}",
                data.len() / 4
            ));
        }
        Ok(data
            .as_chunks::<4>()
            .0
            .iter()
            .map(|c| f32::from_le_bytes(*c))
            .collect())
    }
}

fn positive(name: &str, value: &Value, what: &str) -> Result<usize, String> {
    match value.as_u64() {
        Some(n) if n >= 1 && value.is_u64() => Ok(n as usize),
        _ => Err(format!(
            "point set {name}: {what} is {value}, not a positive integer"
        )),
    }
}

fn grid(name: &str, from: &Value, count: usize) -> Result<Option<Grid>, String> {
    if from.is_null() {
        return Ok(None);
    }
    let three = |key: &str| -> Result<Vec<Value>, String> {
        match from.get(key).and_then(Value::as_array) {
            Some(v) if v.len() == 3 => Ok(v.clone()),
            _ => Err(format!("point set {name}: from.{key} is not three numbers")),
        }
    };
    let bad = |key: &str| format!("point set {name}: from.{key} is not three numbers");
    let start = three("start")?;
    let shape = three("shape")?;
    let scales = three("scales")?;
    let start: Vec<i64> = start
        .iter()
        .map(|v| v.as_i64().ok_or_else(|| bad("start")))
        .collect::<Result<_, _>>()?;
    let shape: Vec<usize> = shape
        .iter()
        .map(|v| {
            v.as_u64()
                .filter(|n| *n >= 1)
                .map(|n| n as usize)
                .ok_or_else(|| bad("shape"))
        })
        .collect::<Result<_, _>>()?;
    let scales: Vec<f64> = scales
        .iter()
        .map(|v| v.as_f64().ok_or_else(|| bad("scales")))
        .collect::<Result<_, _>>()?;
    if shape.iter().product::<usize>() != count {
        return Err(format!(
            "point set {name}: from.shape {shape:?} is not {count} points"
        ));
    }
    let order = match from.get("order").map(|v| v.as_str()) {
        None | Some(Some("C")) => 'C',
        Some(Some("F")) => 'F',
        _ => return Err(format!("point set {name}: from.order is not 'C' or 'F'")),
    };
    Ok(Some(Grid {
        start: [start[0], start[1], start[2]],
        shape: [shape[0], shape[1], shape[2]],
        scales: [scales[0], scales[1], scales[2]],
        order,
    }))
}

/// A JSON value of a case's `params` as `from_fields` takes it.
fn param_value(value: &Value) -> Option<ParamValue> {
    match value {
        Value::Bool(b) => Some(ParamValue::Bool(*b)),
        Value::String(s) => Some(ParamValue::Str(s.clone())),
        Value::Number(n) if n.is_i64() => n.as_i64().map(ParamValue::Int),
        Value::Number(n) => n.as_f64().map(ParamValue::Float),
        _ => None,
    }
}

fn read_case(
    c: &Value,
    point_sets: &BTreeMap<String, PointSet>,
    reader: &Reader,
) -> Result<Case, String> {
    let text = |key: &str| -> Result<String, String> {
        c.get(key)
            .and_then(Value::as_str)
            .map(str::to_owned)
            .ok_or_else(|| format!("its {key:?} is not a string"))
    };
    let (id, set, point_set, output, file) = (
        text("id")?,
        text("set")?,
        text("point_set")?,
        text("output")?,
        text("file")?,
    );
    let Some(raw) = c.get("params").and_then(Value::as_object) else {
        return Err("its 'params' is not an object".into());
    };
    let mut fields = Vec::new();
    for (k, v) in raw {
        let value = param_value(v)
            .ok_or_else(|| format!("params.{k} is {v}, not a value a record holds"))?;
        fields.push((k.as_str(), value));
    }
    let params =
        NoiseParams::from_fields(&fields).map_err(|e| format!("malformed params ({e})"))?;
    let ps = point_sets
        .get(&point_set)
        .ok_or_else(|| format!("unknown point set {point_set:?}"))?;
    if !["noise", "warp", "gradient"].contains(&output.as_str()) {
        return Err(format!("unknown output {output:?}"));
    }
    let compare = c.get("compare").cloned().unwrap_or(Value::Null);
    if !["points", "shape", "advisory"]
        .contains(&compare.get("kind").and_then(Value::as_str).unwrap_or(""))
    {
        return Err(format!("unknown comparison {compare}"));
    }
    let width = if output == "noise" { 1 } else { ps.dims };
    let values = reader.read(&file, ps.count * width)?;
    Ok(Case {
        id,
        set,
        params,
        point_set,
        output,
        file,
        compare,
        values,
    })
}

/// Read a vectors folder, checking every file against the manifest's digest before reading it.
pub fn load(root: &Path) -> Result<Vectors, String> {
    let path = root.join("manifest.json");
    let text = fs::read_to_string(&path)
        .map_err(|e| format!("{}: cannot be read ({e})", path.display()))?;
    let manifest: Value =
        serde_json::from_str(&text).map_err(|e| format!("{}: not JSON ({e})", path.display()))?;
    let format = manifest.get("format").cloned().unwrap_or(Value::Null);
    if format.as_i64() != Some(FORMAT) || !format.is_i64() {
        return Err(format!(
            "{}: manifest format {format}, this reads {FORMAT}",
            root.display()
        ));
    }
    let digests = manifest
        .get("files")
        .and_then(Value::as_object)
        .ok_or("the manifest's 'files' is not an object")?;
    let reader = Reader { root, digests };
    let mut point_sets = BTreeMap::new();
    let sets = manifest
        .get("point_sets")
        .and_then(Value::as_object)
        .ok_or("the manifest's 'point_sets' is not an object")?;
    for (name, ps) in sets {
        let dims = positive(name, &ps["dims"], "dims")?;
        let count = positive(name, &ps["count"], "count")?;
        if dims != 2 && dims != 3 {
            return Err(format!(
                "point set {name}: dims is {dims}; a point set is 2 or 3 dimensional"
            ));
        }
        let axes_names = ps["axes"]
            .as_array()
            .ok_or_else(|| format!("point set {name}: no 'axes' list"))?;
        if axes_names.len() != dims {
            return Err(format!(
                "point set {name}: {} axes for {dims} dims",
                axes_names.len()
            ));
        }
        let mut axes = Vec::new();
        for a in axes_names {
            axes.push(
                reader.read(
                    a.as_str()
                        .ok_or_else(|| format!("point set {name}: an axis is not a path"))?,
                    count,
                )?,
            );
        }
        let from = grid(name, &ps["from"], count)?;
        point_sets.insert(
            name.clone(),
            PointSet {
                name: name.clone(),
                dims,
                count,
                axes,
                from,
            },
        );
    }
    let mut cases = Vec::new();
    let mut ids = BTreeSet::new();
    for c in manifest
        .get("cases")
        .and_then(Value::as_array)
        .ok_or("the manifest's 'cases' is not a list")?
    {
        let id = c
            .get("id")
            .and_then(Value::as_str)
            .unwrap_or("<no id>")
            .to_owned();
        let case = read_case(c, &point_sets, &reader).map_err(|e| format!("{id}: {e}"))?;
        if !ids.insert(case.id.clone()) {
            return Err(format!("duplicate case id {}", case.id));
        }
        cases.push(case);
    }
    Ok(Vectors {
        root: root.to_path_buf(),
        point_sets,
        cases,
    })
}

/// The capabilities a case needs, by the pending list's names: its noise, its fractal (none for `NONE`), `warp`,
/// `perturb`, and its output when it is not `noise`.
pub fn capabilities(case: &Case) -> Vec<String> {
    let p = &case.params;
    let mut out = vec![format!("noise:{}", p.noise_type.name())];
    if p.fractal_type != hog_noise::FractalType::None {
        out.push(format!("fractal:{}", p.fractal_type.name()));
    }
    if p.domain_warp != hog_noise::DomainWarpType::None {
        out.push("warp".into());
    }
    if p.perturb != hog_noise::PerturbType::None {
        out.push("perturb".into());
    }
    if case.output != "noise" {
        out.push(format!("output:{}", case.output));
    }
    out
}

/// Sample one case with the crate: through `sample_grid` with the point set's `from` when it has one (R7), else at
/// the file's points; unsupported where the crate refuses it or has no entry point for its output.
pub fn run(case: &Case, ps: &PointSet) -> Verdict {
    let mut refused: Vec<String> = Vec::new();
    if !OUTPUTS_PORTED.contains(&case.output.as_str()) {
        refused.push(format!("output:{}", case.output));
    }
    let sampler = match Sampler::new(&case.params) {
        Ok(s) => Some(s),
        Err(e) if e.kind == hog_noise::ErrorKind::Unsupported => {
            refused.extend(
                hog_noise::sampler::unported(&case.params)
                    .iter()
                    .map(|s| (*s).to_owned()),
            );
            None
        }
        Err(e) => return Verdict::Fail(format!("refused as invalid: {e}")),
    };
    let Some(sampler) = sampler.filter(|_| refused.is_empty()) else {
        return self::refused(case, refused);
    };
    match sample(case, ps, &sampler) {
        Ok(ours) => judge(case, ps, &ours),
        Err(e) => Verdict::Fail(e),
    }
}

/// The crate's values for a case's output: a warp's or a gradient's `dims` per point, row-major (a gradient's
/// `out_gradient` alone), or the noise's one per point; an error the call returns, as text.
pub fn sample(case: &Case, ps: &PointSet, sampler: &Sampler) -> Result<Vec<f32>, String> {
    let a = &ps.axes;
    Ok(match (case.output.as_str(), &ps.from, ps.dims) {
        ("warp", _, 3) => sampler
            .warp_points(&a[0], &a[1], &a[2])
            .map_err(|e| e.to_string())?,
        ("warp", _, _) => sampler
            .warp_points_2d(&a[0], &a[1])
            .map_err(|e| e.to_string())?,
        ("gradient", _, 3) => {
            let (mut out, mut gradient) = (vec![0.0f32; ps.count], vec![0.0f32; 3 * ps.count]);
            sampler
                .sample_points_with_gradient(&a[0], &a[1], &a[2], &mut out, &mut gradient)
                .map_err(|e| e.to_string())?;
            gradient
        }
        ("gradient", _, _) => {
            let (mut out, mut gradient) = (vec![0.0f32; ps.count], vec![0.0f32; 2 * ps.count]);
            sampler
                .sample_points_with_gradient_2d(&a[0], &a[1], &mut out, &mut gradient)
                .map_err(|e| e.to_string())?;
            gradient
        }
        (_, Some(g), _) => {
            let c_order = sampler.sample_grid(g.start, g.shape, g.scales);
            if g.order == 'F' {
                fortran_order(&c_order, g.shape)
            } else {
                c_order
            }
        }
        (_, None, 3) => {
            let mut out = vec![0.0f32; ps.count];
            sampler
                .sample_points(&a[0], &a[1], &a[2], &mut out)
                .map_err(|e| e.to_string())?;
            out
        }
        (_, None, _) => {
            let mut out = vec![0.0f32; ps.count];
            sampler
                .sample_points_2d(&a[0], &a[1], &mut out)
                .map_err(|e| e.to_string())?;
            out
        }
    })
}

/// A C-order grid's values raveled in Fortran order, as numpy's `ravel(order="F")`.
pub fn fortran_order(c_order: &[f32], shape: [usize; 3]) -> Vec<f32> {
    let [nx, ny, nz] = shape;
    let mut out = Vec::with_capacity(c_order.len());
    for k in 0..nz {
        for j in 0..ny {
            for i in 0..nx {
                out.push(c_order[(i * ny + j) * nz + k]);
            }
        }
    }
    out
}

fn mean(v: &[f64]) -> f64 {
    v.iter().sum::<f64>() / v.len() as f64
}

/// numpy's `std`: the population standard deviation.
fn std(v: &[f64]) -> f64 {
    let m = mean(v);
    (v.iter().map(|x| (x - m) * (x - m)).sum::<f64>() / v.len() as f64).sqrt()
}

/// `hog_noise.compare.compare_values`' correlation: Pearson's, or 1 for two identical constant arrays and 0 for any
/// other pair with a constant one.
fn correlation(a: &[f64], b: &[f64], max_abs: f64) -> f64 {
    let (sa, sb) = (std(a), std(b));
    if sa == 0.0 || sb == 0.0 {
        return if max_abs == 0.0 { 1.0 } else { 0.0 };
    }
    let (ma, mb) = (mean(a), mean(b));
    let cov = a
        .iter()
        .zip(b)
        .map(|(x, y)| (x - ma) * (y - mb))
        .sum::<f64>()
        / a.len() as f64;
    (cov / (sa * sb)).clamp(-1.0, 1.0)
}

/// Each point's allowance under a bound: `scale`, or with `coordinate_scaled` `scale * max(1, max |axis| * |frequency|)`.
fn allowances(rule: &Value, name: &str, frequency: f64, ps: &PointSet) -> Result<Vec<f64>, String> {
    let scale = number(rule, "scale", &format!("{name}.scale"))?;
    let scaled = rule
        .get("coordinate_scaled")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    Ok((0..ps.count)
        .map(|i| {
            if !scaled {
                return scale;
            }
            let magnitude = ps
                .axes
                .iter()
                .map(|axis| f64::from(axis[i]).abs())
                .fold(0.0, f64::max);
            scale * (magnitude * frequency.abs()).max(1.0)
        })
        .collect())
}

/// A rule's number, or the reason it is malformed.
fn number(rule: &Value, key: &str, name: &str) -> Result<f64, String> {
    rule.get(key)
        .and_then(Value::as_f64)
        .ok_or_else(|| format!("malformed rule: {name} is not a number"))
}

/// A rule's optional number: absent is `None`, present and not a number is malformed.
fn optional(rule: &Value, key: &str) -> Result<Option<f64>, String> {
    match rule.get(key) {
        None => Ok(None),
        Some(_) => number(rule, key, key).map(Some),
    }
}

/// A rule's optional pair of numbers, or the reason it is malformed.
fn pair(rule: &Value, key: &str) -> Result<Option<(f64, f64)>, String> {
    let Some(v) = rule.get(key) else {
        return Ok(None);
    };
    match v
        .as_array()
        .map(|a| a.iter().map(Value::as_f64).collect::<Vec<_>>())
    {
        Some(n) if n.len() == 2 => match (n[0], n[1]) {
            (Some(lo), Some(hi)) => Ok(Some((lo, hi))),
            _ => Err(format!("malformed rule: {key} is not two numbers")),
        },
        _ => Err(format!("malformed rule: {key} is not two numbers")),
    }
}

/// Where value `i` is, for a failure's message: its point, and its component when a point has `width` of them.
fn at(i: usize, width: usize) -> String {
    if width > 1 {
        format!("point {}, component {}", i / width, i % width)
    } else {
        format!("point {i}")
    }
}

/// Judge `ours` against a case as `vectors/README.md` says: a hog case bit for bit; an original case by its rule. A
/// rule that is malformed fails, naming what is wrong with it, as `hog_noise.conformance` refuses one.
pub fn judge(case: &Case, ps: &PointSet, ours: &[f32]) -> Verdict {
    judge_checked(case, ps, ours).unwrap_or_else(Verdict::Fail)
}

fn judge_checked(case: &Case, ps: &PointSet, ours: &[f32]) -> Result<Verdict, String> {
    if ours.len() != case.values.len() {
        return Err(format!(
            "{} values, expected {}",
            ours.len(),
            case.values.len()
        ));
    }
    let a: Vec<f64> = ours.iter().map(|&v| f64::from(v)).collect();
    let r: Vec<f64> = case.values.iter().map(|&v| f64::from(v)).collect();
    let width = ours.len() / ps.count.max(1);
    // Each point's difference: the largest of its components for a warp or a gradient
    let diff: Vec<f64> = (0..ps.count)
        .map(|i| {
            (0..width)
                .map(|k| (a[i * width + k] - r[i * width + k]).abs())
                .fold(0.0, |m, d| if d > m || d.is_nan() { d } else { m })
        })
        .collect();
    let max_abs = diff.iter().copied().fold(0.0, f64::max);
    if case.set == "hog" {
        let off: Vec<usize> = (0..ours.len())
            .filter(|&i| ours[i].to_bits() != case.values[i].to_bits())
            .collect();
        return match off.first() {
            None => Ok(Verdict::Pass),
            Some(&i) => Err(format!(
                "{} of {} values differ in their bits; the first, at {}, is {:e}, the file's {:e}",
                off.len(),
                ours.len(),
                at(i, width),
                ours[i],
                case.values[i]
            )),
        };
    }
    let rule = &case.compare;
    let mut failures = Vec::new();
    match rule["kind"].as_str() {
        Some("points") => {
            let frequency = case.params.frequency;
            let allowed = allowances(&rule["bound"], "bound", frequency, ps)?;
            let past: Vec<usize> = (0..diff.len())
                .filter(|&i| !(diff[i] <= allowed[i]))
                .collect();
            if let Some(&i) = past.first() {
                failures.push(format!(
                    "{} of {} points past the bound; the first, point {i}, is off by {:e} against {:e}",
                    past.len(),
                    diff.len(),
                    diff[i],
                    allowed[i]
                ));
            }
            if let Some(min) = optional(rule, "min_correlation")? {
                let corr = correlation(&a, &r, max_abs);
                if !(corr >= min) {
                    failures.push(format!("correlation {corr:.6} below {min}"));
                }
            }
            if let Some(within) = rule.get("within") {
                let tight = allowances(within, "within", frequency, ps)?;
                let want = number(within, "fraction", "within.fraction")?;
                let past_tight = diff.iter().zip(&tight).filter(|(d, t)| !(*d <= *t)).count();
                let fraction = 1.0 - past_tight as f64 / diff.len() as f64;
                if !(fraction >= want) {
                    failures.push(format!(
                        "{past_tight} of {} points past the tight bound {} ({fraction:.6} within), below a fraction of {want}",
                        diff.len(),
                        within["scale"]
                    ));
                }
            }
        }
        Some("shape") => {
            if rule.get("finite").and_then(Value::as_bool) == Some(true)
                && !a.iter().all(|v| v.is_finite())
            {
                failures.push("not finite".to_owned());
            }
            if let Some((lo, hi)) = pair(rule, "range")? {
                let (min, max) = (
                    a.iter().copied().fold(f64::INFINITY, f64::min),
                    a.iter().copied().fold(f64::NEG_INFINITY, f64::max),
                );
                if !(min >= lo && max <= hi) {
                    failures.push(format!("range [{min:.4}, {max:.4}] outside [{lo}, {hi}]"));
                }
            }
            if let Some(m) = optional(rule, "mean_within")?
                && !((mean(&a) - mean(&r)).abs() <= m)
            {
                failures.push(format!("mean {:.4} vs {:.4}", mean(&a), mean(&r)));
            }
            if let Some(s) = optional(rule, "std_within")?
                && !((std(&a) - std(&r)).abs() <= s)
            {
                failures.push(format!("std {:.4} vs {:.4}", std(&a), std(&r)));
            }
            if let Some((lo, hi)) = pair(rule, "std_ratio")? {
                let ratio = std(&a) / std(&r).max(1e-6);
                if !(lo <= ratio && ratio <= hi) {
                    failures.push(format!("std ratio {ratio:.3} outside [{lo}, {hi}]"));
                }
            }
        }
        _ => {
            return Ok(Verdict::Advisory(format!(
                "max abs {max_abs:.2e}, correlation {:.6}",
                correlation(&a, &r, max_abs)
            )));
        }
    }
    if failures.is_empty() {
        Ok(Verdict::Pass)
    } else {
        Err(failures.join("; "))
    }
}
/// A refusal judged by the harness, not by the crate: each capability the crate names must be one the case needs
/// (`capabilities`), so a wrong refusal fails rather than hiding a case behind an entry `pending.rs` lists.
pub fn refused(case: &Case, names: Vec<String>) -> Verdict {
    let needs = capabilities(case);
    match names.iter().find(|n| !needs.contains(n)) {
        Some(n) => Verdict::Fail(format!("refused for {n}, which it does not need")),
        None => Verdict::Unsupported(names),
    }
}
/// A run's counts per verdict and its failures, the pending list's two among them.
#[derive(Debug, Default)]
pub struct Summary {
    pub pass: usize,
    pub fail: usize,
    pub advisory: usize,
    pub unsupported: usize,
    pub failures: Vec<String>,
}

impl Summary {
    pub fn line(&self) -> String {
        format!(
            "{} pass, {} fail, {} advisory, {} unsupported",
            self.pass, self.fail, self.advisory, self.unsupported
        )
    }
}

/// Count the verdicts and list every failure: a failed case; an unsupported one refused for a capability `pending`
/// does not list, or for none; and a `pending` entry no case is refused for (stale), so the list can only shrink.
pub fn summarise(results: &[(String, Verdict)], pending: &[&str]) -> Summary {
    let mut summary = Summary::default();
    let mut refused_for = BTreeSet::new();
    for (id, verdict) in results {
        match verdict {
            Verdict::Pass => summary.pass += 1,
            Verdict::Advisory(_) => summary.advisory += 1,
            Verdict::Fail(why) => {
                summary.fail += 1;
                summary.failures.push(format!("{id}: {why}"));
            }
            Verdict::Unsupported(names) => {
                summary.unsupported += 1;
                if names.is_empty() {
                    summary.failures.push(format!(
                        "{id}: refused as unsupported, naming no capability"
                    ));
                }
                for name in names {
                    refused_for.insert(name.as_str());
                    if !pending.contains(&name.as_str()) {
                        summary.failures.push(format!(
                            "{id}: refused for {name}, which pending.rs does not list"
                        ));
                    }
                }
            }
        }
    }
    for entry in pending {
        if !refused_for.contains(entry) {
            summary.failures.push(format!(
                "pending.rs lists {entry}, and no case is refused for it: remove it"
            ));
        }
    }
    summary
}
