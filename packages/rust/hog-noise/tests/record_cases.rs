//! Every record case of `spec/params.cases.json`, and the schema's defaults, values and aliases (the Rust spec's
//! *The proof*; the plan's Task 3). All 56 cases run, not some.

use std::fs;
use std::path::PathBuf;

use hog_noise::{
    CellularDistance, CellularReturn, DomainWarpType, ErrorKind, FractalType, NoiseParams,
    NoiseType, Number, ParamValue, PerturbType, Rotation3D, Transform3D,
};
use serde_json::Value;

fn spec_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../spec")
}

fn read_json(name: &str) -> Value {
    let path = spec_dir().join(name);
    let text = fs::read_to_string(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("{}: {e}", path.display()))
}

/// A JSON value as `from_fields` takes it, a non-finite string decoded where the case's `nonfinite` names the field.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn param_value(field: &str, value: &Value, nonfinite: &[String]) -> ParamValue {
    if nonfinite.iter().any(|f| f == field) {
        let text = value
            .as_str()
            .unwrap_or_else(|| panic!("{field}: a nonfinite field is a string"));
        return ParamValue::Float(match text {
            "NaN" => f64::NAN,
            "Infinity" => f64::INFINITY,
            "-Infinity" => f64::NEG_INFINITY,
            other => panic!("{field}: {other:?} is no non-finite spelling"),
        });
    }
    match value {
        Value::Bool(b) => ParamValue::Bool(*b),
        Value::String(s) => ParamValue::Str(s.clone()),
        Value::Number(n) if n.is_i64() => ParamValue::Int(n.as_i64().unwrap()),
        Value::Number(n) if n.is_f64() => ParamValue::Float(n.as_f64().unwrap()),
        other => panic!("{field}: {other} is not a value the record cases use"),
    }
}

/// Whether our value is the JSON value exactly: an integer is an integer, a float equal bit for bit, a name the name.
fn same(json: &Value, ours: &ParamValue) -> bool {
    match (json, ours) {
        (Value::Number(n), ParamValue::Int(i)) => n.is_i64() && n.as_i64() == Some(*i),
        (Value::Number(n), ParamValue::Float(f)) => {
            n.is_f64() && n.as_f64().map(f64::to_bits) == Some(f.to_bits())
        }
        (Value::String(s), ParamValue::Str(t)) => s == t,
        _ => false,
    }
}

fn same_number(json: &Value, ours: &Number) -> bool {
    match ours {
        Number::Int(i) => same(json, &ParamValue::Int(*i)),
        Number::Float(f) => same(json, &ParamValue::Float(*f)),
    }
}

#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn case_input(case: &Value) -> Vec<(String, ParamValue)> {
    let nonfinite: Vec<String> = case["nonfinite"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap().to_owned())
        .collect();
    case["input"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(k, v)| (k.clone(), param_value(k, v, &nonfinite)))
        .collect()
}

fn from_case(case: &Value) -> Result<NoiseParams, hog_noise::ParamsError> {
    let input = case_input(case);
    let fields: Vec<(&str, ParamValue)> =
        input.iter().map(|(k, v)| (k.as_str(), v.clone())).collect();
    NoiseParams::from_fields(&fields)
}

#[test]
fn every_accepted_case_gives_its_normalised_record_and_derived_values() {
    let cases = read_json("params.cases.json");
    let accepted = cases["accepted"].as_array().unwrap();
    assert_eq!(accepted.len(), 41, "the spec's accepted record cases");
    let mut failures = Vec::new();
    for case in accepted {
        let id = case["id"].as_str().unwrap();
        let params = match from_case(case) {
            Ok(p) => p,
            Err(e) => {
                failures.push(format!("{id}: refused ({e})"));
                continue;
            }
        };
        let ours = params.to_fields();
        let normalised = case["normalised"].as_object().unwrap();
        assert_eq!(ours.len(), normalised.len(), "{id}: every field");
        for (name, value) in &ours {
            let want = &normalised[*name];
            if !same(want, value) {
                failures.push(format!("{id}: {name} is {value:?}, the case says {want}"));
            }
        }
        let derived = &case["derived"];
        let checks: [(&str, ParamValue); 5] = [
            (
                "fractal_bounding",
                ParamValue::Float(params.fractal_bounding()),
            ),
            (
                "transform_3d",
                ParamValue::Str(params.transform_3d().name().to_owned()),
            ),
            (
                "warp_transform_3d",
                ParamValue::Str(params.warp_transform_3d().name().to_owned()),
            ),
            (
                "noise_fractal_type",
                ParamValue::Str(params.noise_fractal_type().name().to_owned()),
            ),
            (
                "warp_fractal",
                ParamValue::Int(params.warp_fractal().into()),
            ),
        ];
        for (name, value) in &checks {
            if !same(&derived[*name], value) {
                failures.push(format!(
                    "{id}: {name} is {value:?}, the case says {}",
                    derived[*name]
                ));
            }
        }
        let want = derived["kernel_args"].as_array().unwrap();
        let args = params.kernel_args();
        if args.len() != want.len() {
            failures.push(format!(
                "{id}: kernel_args has {} values, the case {}",
                args.len(),
                want.len()
            ));
        } else {
            for (i, (w, a)) in want.iter().zip(&args).enumerate() {
                if !same_number(w, a) {
                    failures.push(format!(
                        "{id}: kernel_args[{i}] is {a:?}, the case says {w}"
                    ));
                }
            }
        }
    }
    assert!(
        failures.is_empty(),
        "{} mismatches:\n{}",
        failures.len(),
        failures.join("\n")
    );
}

#[test]
fn every_refused_case_is_refused_with_its_kind_and_field() {
    let cases = read_json("params.cases.json");
    let refused = cases["refused"].as_array().unwrap();
    assert_eq!(refused.len(), 15, "the spec's refused record cases");
    let mut failures = Vec::new();
    for case in refused {
        let id = case["id"].as_str().unwrap();
        let kind = match case["kind"].as_str().unwrap() {
            "invalid" => ErrorKind::Invalid,
            "unsupported" => ErrorKind::Unsupported,
            other => panic!("{id}: {other} is no kind"),
        };
        let field = case["field"].as_str().map(str::to_owned);
        match from_case(case) {
            Ok(_) => failures.push(format!("{id}: accepted")),
            Err(e) if e.kind != kind || e.field != field => failures.push(format!(
                "{id}: refused as {:?} on {:?} ({e}); the case says {kind:?} on {field:?}",
                e.kind, e.field
            )),
            Err(_) => {}
        }
    }
    assert!(
        failures.is_empty(),
        "{} mismatches:\n{}",
        failures.len(),
        failures.join("\n")
    );
}

#[test]
fn the_default_record_is_the_schemas_defaults_in_its_field_order() {
    let schema = read_json("params.schema.json");
    let order: Vec<&str> = schema["x-field-order"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    let ours = NoiseParams::default().to_fields();
    let names: Vec<&str> = ours.iter().map(|(n, _)| *n).collect();
    assert_eq!(
        names, order,
        "to_fields gives the fields in the schema's x-field-order"
    );
    for (name, value) in &ours {
        let want = &schema["properties"][*name]["default"];
        assert!(
            same(want, value),
            "{name}: the default is {value:?}, the schema says {want}"
        );
    }
}

/// Each enum against its `$defs` entry: member names in order, `value` equal to `x-values`, `from_name` and
/// `from_alias` agreeing with the names and `x-aliases`.
macro_rules! check_enum {
    ($schema:expr, $ty:ident) => {{
        let def = &$schema["$defs"][stringify!($ty)];
        let names: Vec<&str> = def["enum"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap())
            .collect();
        let ours: Vec<&str> = $ty::ALL.iter().map(|m| m.name()).collect();
        assert_eq!(ours, names, "{}: the member names", stringify!($ty));
        for member in $ty::ALL {
            let want = def["x-values"][member.name()].as_i64().unwrap();
            assert_eq!(
                i64::from(member.value()),
                want,
                "{}::{}: x-values",
                stringify!($ty),
                member.name()
            );
            assert_eq!(
                $ty::from_name(member.name()),
                Some(*member),
                "{}: from_name",
                stringify!($ty)
            );
        }
        assert_eq!($ty::from_name("NOT_A_MEMBER"), None);
        let aliases = def.get("x-aliases").and_then(Value::as_object);
        for (alias, name) in aliases.into_iter().flatten() {
            let want = $ty::from_name(name.as_str().unwrap());
            assert_eq!(
                $ty::from_alias(alias),
                want,
                "{}: from_alias({alias:?})",
                stringify!($ty)
            );
            assert_eq!(
                $ty::from_alias(&alias.to_uppercase()),
                want,
                "{}: aliases ignore case",
                stringify!($ty)
            );
        }
        assert_eq!($ty::from_alias("not_an_alias"), None);
        if aliases.is_none() {
            for member in $ty::ALL {
                assert_eq!(
                    $ty::from_alias(member.name()),
                    None,
                    "{} has no aliases",
                    stringify!($ty)
                );
            }
        }
    }};
}

#[test]
fn every_enum_matches_its_schema_definition() {
    let schema = read_json("params.schema.json");
    check_enum!(schema, NoiseType);
    check_enum!(schema, FractalType);
    check_enum!(schema, Rotation3D);
    check_enum!(schema, DomainWarpType);
    check_enum!(schema, PerturbType);
    check_enum!(schema, CellularDistance);
    check_enum!(schema, CellularReturn);
    check_enum!(schema, Transform3D);
}

#[test]
fn an_int_for_a_float_field_becomes_a_float_and_new_normalises_octaves() {
    let p = NoiseParams::from_fields(&[
        ("frequency", ParamValue::Int(2)),
        ("octaves", ParamValue::Int(0)),
    ])
    .unwrap();
    assert_eq!(p.frequency.to_bits(), 2.0f64.to_bits());
    assert_eq!(p.octaves, 1, "octaves never below 1");
    let q = NoiseParams {
        perturb_octaves: -4,
        ..NoiseParams::default()
    }
    .new()
    .unwrap();
    assert_eq!(q.perturb_octaves, 1, "perturb_octaves never below 1");
}
