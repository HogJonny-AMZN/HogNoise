//! The hog set as the drivers read it (the C interface's spec, S8): `vectors/manifest.json` read and each file's
//! sha256 checked, as `hog-noise`'s harness does, rewritten here and not imported (rust.md: a crate never reaches into
//! another member's files); and the files the drivers read, written per the plan's P5.

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::Value;
use sha2::{Digest, Sha256};

/// The manifest format this reader reads.
const FORMAT: i64 = 2;

/// The repository's `vectors/`, from the crate's folder.
pub fn vectors_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../vectors")
}

/// The one function a case calls, by the case list's name for it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    Points3,
    Points2,
    Grad3,
    Grad2,
    Grid,
    Warp3,
    Warp2,
}

impl Kind {
    pub fn name(self) -> &'static str {
        match self {
            Kind::Points3 => "points3",
            Kind::Points2 => "points2",
            Kind::Grad3 => "grad3",
            Kind::Grad2 => "grad2",
            Kind::Grid => "grid",
            Kind::Warp3 => "warp3",
            Kind::Warp2 => "warp2",
        }
    }

    /// The `f32`s the call writes per point: a gradient's or a warp's are the point set's axes.
    pub fn width(self, dims: usize) -> usize {
        match self {
            Kind::Points3 | Kind::Points2 | Kind::Grid => 1,
            Kind::Grad3 | Kind::Grad2 | Kind::Warp3 | Kind::Warp2 => dims,
        }
    }
}

/// A field of a case's record, by the setter that sets it.
#[derive(Clone, Debug, PartialEq)]
pub enum Field {
    Int(i64),
    Float(f64),
    Str(String),
}

/// A grid point set's coordinates, as the manifest's `from` makes them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Grid {
    pub start: [i64; 3],
    pub shape: [usize; 3],
    pub scales: [f64; 3],
}

/// One hog case, all a driver needs to run it and the test to judge it.
#[derive(Clone, Debug)]
pub struct HogCase {
    pub id: String,
    pub kind: Kind,
    pub fields: Vec<(String, Field)>,
    pub count: usize,
    pub axes: Vec<Vec<f32>>,
    pub grid: Option<Grid>,
    pub expected: Vec<f32>,
}

/// A manifest path, refused when it is not relative with `/`, or leaves the folder.
fn inside(root: &Path, rel: &str) -> Result<PathBuf, String> {
    let bytes = rel.as_bytes();
    let drive = bytes.len() >= 2 && bytes[1] == b':' && bytes[0].is_ascii_alphabetic();
    if rel.is_empty()
        || rel.contains('\\')
        || rel.contains('\0')
        || rel.starts_with('/')
        || drive
        || rel.split('/').any(|part| part == "..")
    {
        return Err(format!(
            "{rel:?}: a manifest path is relative, uses '/', and stays inside the folder"
        ));
    }
    Ok(root.join(rel))
}

/// A file's sha256 as the manifest writes it: 64 lowercase hex digits.
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

/// A manifest file's `f32`s, after its sha256 matches the manifest's and its length is `count`.
fn read_f32s(
    root: &Path,
    digests: &serde_json::Map<String, Value>,
    rel: &str,
    count: usize,
) -> Result<Vec<f32>, String> {
    let want = digests
        .get(rel)
        .and_then(Value::as_str)
        .ok_or_else(|| format!("{rel} is named in the manifest but has no digest in files"))?;
    let data = fs::read(inside(root, rel)?).map_err(|e| format!("{rel}: cannot be read ({e})"))?;
    if hex(&Sha256::digest(&data)) != want {
        return Err(format!("{rel}: its sha256 does not match the manifest"));
    }
    if data.len() != count * 4 {
        return Err(format!(
            "{rel}: {} bytes, expected {count} float32 values",
            data.len()
        ));
    }
    Ok(data
        .as_chunks::<4>()
        .0
        .iter()
        .map(|c| f32::from_le_bytes(*c))
        .collect())
}

/// A point set's dims, count, axes and grid, read once and shared by its cases.
struct PointSet {
    dims: usize,
    count: usize,
    axes: Vec<Vec<f32>>,
    grid: Option<Grid>,
}

fn grid(name: &str, from: &Value) -> Result<Option<Grid>, String> {
    if from.is_null() {
        return Ok(None);
    }
    let bad = |key: &str| format!("point set {name}: from.{key} is not three numbers");
    let three = |key: &str| -> Result<Vec<Value>, String> {
        match from.get(key).and_then(Value::as_array) {
            Some(v) if v.len() == 3 => Ok(v.clone()),
            _ => Err(bad(key)),
        }
    };
    let start = three("start")?
        .iter()
        .map(|v| v.as_i64().ok_or_else(|| bad("start")))
        .collect::<Result<Vec<_>, _>>()?;
    let shape = three("shape")?
        .iter()
        .map(|v| {
            v.as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or_else(|| bad("shape"))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let scales = three("scales")?
        .iter()
        .map(|v| v.as_f64().ok_or_else(|| bad("scales")))
        .collect::<Result<Vec<_>, _>>()?;
    // S8.1: the drivers write C order, so an F-order hog grid would need a reorder this test does not have
    match from.get("order").map(Value::as_str) {
        None | Some(Some("C")) => {}
        _ => {
            return Err(format!(
                "point set {name}: a hog grid that is not C order; the drivers write C order and nothing reorders it"
            ));
        }
    }
    Ok(Some(Grid {
        start: [start[0], start[1], start[2]],
        shape: [shape[0], shape[1], shape[2]],
        scales: [scales[0], scales[1], scales[2]],
    }))
}

fn point_set(
    root: &Path,
    digests: &serde_json::Map<String, Value>,
    name: &str,
    ps: &Value,
) -> Result<PointSet, String> {
    let number = |key: &str| {
        ps.get(key)
            .and_then(Value::as_u64)
            .and_then(|n| usize::try_from(n).ok())
            .filter(|n| *n >= 1)
            .ok_or_else(|| format!("point set {name}: {key} is not a positive integer"))
    };
    let (dims, count) = (number("dims")?, number("count")?);
    if dims != 2 && dims != 3 {
        return Err(format!("point set {name}: dims is {dims}, not 2 or 3"));
    }
    let names = ps
        .get("axes")
        .and_then(Value::as_array)
        .filter(|a| a.len() == dims)
        .ok_or_else(|| format!("point set {name}: its axes are not {dims} paths"))?;
    let mut axes = Vec::new();
    for a in names {
        let rel = a
            .as_str()
            .ok_or_else(|| format!("point set {name}: an axis is not a path"))?;
        axes.push(read_f32s(root, digests, rel, count)?);
    }
    Ok(PointSet {
        dims,
        count,
        axes,
        grid: grid(name, ps.get("from").unwrap_or(&Value::Null))?,
    })
}

fn field(name: &str, value: &Value) -> Result<Field, String> {
    match value {
        Value::String(s) => Ok(Field::Str(s.clone())),
        Value::Number(n) if n.is_u64() && !n.is_i64() => Err(format!(
            "params.{name} is {value}, past INT64_MAX, which set_int cannot take"
        )),
        Value::Number(n) if n.is_i64() => n
            .as_i64()
            .map(Field::Int)
            .ok_or_else(|| format!("params.{name} is {value}")),
        Value::Number(n) => n
            .as_f64()
            .map(Field::Float)
            .ok_or_else(|| format!("params.{name} is {value}")),
        _ => Err(format!(
            "params.{name} is {value}, which no setter takes; the drivers cannot run it"
        )),
    }
}

/// Every `hog` case of `<root>/manifest.json` (the repository's is `vectors_dir()`), each file's sha256 checked
/// before it is read.
pub fn hog_cases(root: &Path) -> Result<Vec<HogCase>, String> {
    let root = root.to_path_buf();
    let path = root.join("manifest.json");
    let text = fs::read_to_string(&path)
        .map_err(|e| format!("{}: cannot be read ({e})", path.display()))?;
    let manifest: Value =
        serde_json::from_str(&text).map_err(|e| format!("{}: not JSON ({e})", path.display()))?;
    let format = manifest.get("format").and_then(Value::as_i64);
    if format != Some(FORMAT) {
        return Err(format!("manifest format {format:?}, this reads {FORMAT}"));
    }
    let digests = manifest
        .get("files")
        .and_then(Value::as_object)
        .ok_or("the manifest's 'files' is not an object")?;
    let sets = manifest
        .get("point_sets")
        .and_then(Value::as_object)
        .ok_or("the manifest's 'point_sets' is not an object")?;
    let mut point_sets: BTreeMap<String, PointSet> = BTreeMap::new();
    let mut cases = Vec::new();
    for c in manifest
        .get("cases")
        .and_then(Value::as_array)
        .ok_or("the manifest's 'cases' is not a list")?
    {
        if c.get("set").and_then(Value::as_str) != Some("hog") {
            continue;
        }
        let text = |key: &str| {
            c.get(key)
                .and_then(Value::as_str)
                .ok_or_else(|| format!("a hog case's {key:?} is not a string"))
        };
        let (id, ps_name, output, file) = (
            text("id")?,
            text("point_set")?,
            text("output")?,
            text("file")?,
        );
        if !point_sets.contains_key(ps_name) {
            let ps = sets
                .get(ps_name)
                .ok_or_else(|| format!("{id}: unknown point set {ps_name:?}"))?;
            point_sets.insert(ps_name.to_owned(), point_set(&root, digests, ps_name, ps)?);
        }
        let ps = &point_sets[ps_name];
        let kind = match (output, ps.dims, ps.grid.is_some()) {
            ("noise", _, true) => Kind::Grid,
            ("noise", 3, false) => Kind::Points3,
            ("noise", _, false) => Kind::Points2,
            ("gradient", 3, _) => Kind::Grad3,
            ("gradient", _, _) => Kind::Grad2,
            ("warp", 3, _) => Kind::Warp3,
            ("warp", _, _) => Kind::Warp2,
            _ => return Err(format!("{id}: unknown output {output:?}")),
        };
        let params = c
            .get("params")
            .and_then(Value::as_object)
            .ok_or_else(|| format!("{id}: its 'params' is not an object"))?;
        let fields = params
            .iter()
            .map(|(k, v)| field(k, v).map(|f| (k.clone(), f)))
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("{id}: {e}"))?;
        let expected = read_f32s(&root, digests, file, ps.count * kind.width(ps.dims))?;
        cases.push(HogCase {
            id: id.to_owned(),
            kind,
            fields,
            count: ps.count,
            axes: ps.axes.clone(),
            grid: ps.grid,
            expected,
        });
    }
    Ok(cases)
}

/// The text of a path a driver reads, refused if it holds whitespace (the case list's words are space-separated).
fn word(path: &Path) -> Result<String, String> {
    let text = path
        .to_str()
        .ok_or_else(|| format!("{}: not UTF-8", path.display()))?;
    if text.chars().any(char::is_whitespace) {
        return Err(format!(
            "{text}: holds whitespace, and the case list's words are separated by spaces"
        ));
    }
    Ok(text.to_owned())
}

/// The hex word of an `f64` the drivers read: its 16 lowercase hex digits.
pub fn hex_f64(value: f64) -> String {
    format!("{:016x}", value.to_bits())
}

/// The file of case `n`'s points: its axes one after another, little-endian `f32`.
pub fn points_path(dir: &Path, n: usize) -> PathBuf {
    dir.join("cases").join(format!("{n}.f32"))
}

/// Where build `build` writes case `n`'s output.
pub fn output_path(dir: &Path, build: &str, n: usize) -> PathBuf {
    dir.join("out").join(build).join(format!("{n}.f32"))
}

/// Write each point case's points under `<dir>/cases/` (a grid's are its `grid` line).
pub fn write_points(dir: &Path, cases: &[HogCase]) -> Result<(), String> {
    fs::create_dir_all(dir.join("cases")).map_err(|e| format!("{}: {e}", dir.display()))?;
    for (n, case) in cases.iter().enumerate() {
        if case.kind == Kind::Grid {
            continue;
        }
        let path = points_path(dir, n);
        word(&path)?;
        let bytes: Vec<u8> = case
            .axes
            .iter()
            .flatten()
            .flat_map(|v| v.to_le_bytes())
            .collect();
        fs::write(&path, bytes).map_err(|e| format!("{}: {e}", path.display()))?;
    }
    Ok(())
}

/// One case's block of the case list, as S8.2's grammar says.
pub fn case_block(dir: &Path, build: &str, n: usize, case: &HogCase) -> Result<String, String> {
    if case.id.is_empty() || case.id.contains(char::is_whitespace) {
        return Err(format!(
            "{:?}: a case id is one word in the case list",
            case.id
        ));
    }
    for (name, value) in &case.fields {
        let text = match value {
            Field::Str(v) => v.as_str(),
            Field::Int(_) | Field::Float(_) => "",
        };
        let empty_text = matches!(value, Field::Str(v) if v.is_empty());
        if name.is_empty()
            || name.contains(char::is_whitespace)
            || text.contains(char::is_whitespace)
            || empty_text
        {
            return Err(format!(
                "{}: field {name:?} = {text:?}: a name and a text value are one word in the case list",
                case.id
            ));
        }
    }
    let mut s = String::new();
    let out = word(&output_path(dir, build, n))?;
    let _ = writeln!(
        s,
        "case {} {} {} {out}",
        case.id,
        case.kind.name(),
        case.count
    );
    for (name, value) in &case.fields {
        let _ = match value {
            Field::Int(v) => writeln!(s, "field {name} int {v}"),
            Field::Float(v) => writeln!(s, "field {name} float {}", hex_f64(*v)),
            Field::Str(v) => writeln!(s, "field {name} str {v}"),
        };
    }
    match (case.kind, case.grid) {
        (Kind::Grid, Some(g)) => {
            let _ = writeln!(
                s,
                "grid {} {} {} {} {} {} {} {} {}",
                g.start[0],
                g.start[1],
                g.start[2],
                g.shape[0],
                g.shape[1],
                g.shape[2],
                hex_f64(g.scales[0]),
                hex_f64(g.scales[1]),
                hex_f64(g.scales[2])
            );
        }
        (Kind::Grid, None) => return Err(format!("{}: a grid case with no grid", case.id)),
        _ => {
            let _ = writeln!(s, "points {}", word(&points_path(dir, n))?);
        }
    }
    s.push_str("end\n");
    Ok(s)
}

/// Write build `build`'s case list, `<dir>/<build>.cases`, and make its output folder.
pub fn write_case_list(dir: &Path, build: &str, cases: &[HogCase]) -> Result<PathBuf, String> {
    let out = dir.join("out").join(build);
    // A stale output from an earlier run must not pass for this one's
    if out.exists() {
        fs::remove_dir_all(&out).map_err(|e| format!("{}: {e}", out.display()))?;
    }
    fs::create_dir_all(&out).map_err(|e| format!("{}: {e}", out.display()))?;
    let mut text = String::new();
    for (n, case) in cases.iter().enumerate() {
        text.push_str(&case_block(dir, build, n, case)?);
    }
    let path = dir.join(format!("{build}.cases"));
    word(&path)?;
    fs::write(&path, text).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(path)
}
