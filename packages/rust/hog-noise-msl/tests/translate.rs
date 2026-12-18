//! S2.1 to S2.6: `translate` binds each group-0 binding `n` at `[[buffer(n)]]` and the sizes buffer after the last,
//! and refuses what it cannot bind.

use hog_noise_msl::{Refusal, check_translation, translate};

/// S2.1's module: a uniform at 0, and a read-write runtime-sized array at 1 that `arrayLength` reads.
const TWO_BINDINGS: &str = "
struct P { n: u32 }
@group(0) @binding(0) var<uniform> p: P;
@group(0) @binding(1) var<storage, read_write> out: array<f32>;
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) {
    if (id.x < arrayLength(&out)) { out[id.x] = f32(p.n); }
}
";

/// A module whose one storage binding is `decl`, read by its one entry point.
fn one_storage(decl: &str, name: &str) -> String {
    format!(
        "{decl}
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) {{
    if (id.x < arrayLength(&{name})) {{ {name}[id.x] = 1.0; }}
}}
"
    )
}

/// The `[[buffer(n)]]` slots in kernel `name`'s parameter list, from `kernel void <name>(` to the first `) {`
/// (S3's bound), each with the text before it on its line.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: digits that do not parse are the test's failure"
)]
fn kernel_slots(msl: &str, name: &str) -> Vec<(String, u32)> {
    let start = msl
        .find(&format!("kernel void {name}("))
        .unwrap_or_else(|| panic!("no kernel {name} in:\n{msl}"));
    let rest = &msl[start..];
    let params = &rest[..rest
        .find(") {")
        .unwrap_or_else(|| panic!("kernel {name} never closes"))];
    params
        .lines()
        .filter_map(|line| {
            let at = line.find("[[buffer(")?;
            let digits: String = line[at + 9..]
                .chars()
                .take_while(char::is_ascii_digit)
                .collect();
            Some((line[..at].trim().to_owned(), digits.parse().unwrap()))
        })
        .collect()
}

#[test]
fn two_bindings_are_at_their_binding_and_the_sizes_buffer_after_them() {
    let msl = translate(TWO_BINDINGS).unwrap();
    assert_eq!(msl.lines().next(), Some("// language: metal2.1"), "{msl}");
    let slots = kernel_slots(&msl, "run");
    let at = |suffix: &str| {
        slots
            .iter()
            .find(|(text, _)| text.ends_with(suffix))
            .map(|s| s.1)
    };
    assert_eq!(at(" p"), Some(0), "{slots:?}");
    assert_eq!(at(" out"), Some(1), "{slots:?}");
    assert_eq!(at(" _buffer_sizes"), Some(2), "{slots:?}");
    assert!(!msl.contains("[[user("), "{msl}");
}

#[test]
fn a_group_1_binding_is_refused_whether_or_not_an_entry_point_reads_it() {
    let read = one_storage(
        "@group(1) @binding(0) var<storage, read_write> a: array<f32>;",
        "a",
    );
    let unread = format!("{TWO_BINDINGS}\n@group(1) @binding(3) var<uniform> q: P;\n");
    for (wgsl, name, binding) in [(read, "a", 0), (unread, "q", 3)] {
        match translate(&wgsl) {
            Err(Refusal::Group {
                name: n,
                group: 1,
                binding: b,
            }) => {
                assert_eq!((n.as_str(), b), (name, binding));
            }
            other => panic!("{name}: expected Refusal::Group, got {other:?}"),
        }
    }
}

#[test]
fn binding_31_is_past_metals_slots() {
    let wgsl = one_storage(
        "@group(0) @binding(31) var<storage, read_write> a: array<f32>;",
        "a",
    );
    match translate(&wgsl) {
        Err(Refusal::Slot { name, slot: 31 }) => assert_eq!(name, "a"),
        other => panic!("expected Refusal::Slot for a at 31, got {other:?}"),
    }
}

#[test]
fn binding_30_puts_the_sizes_buffer_past_metals_slots() {
    // A uniform, so the sizes-order check (a runtime-sized global at index 0) does not refuse it first
    let wgsl = "
struct P { n: u32 }
@group(0) @binding(30) var<uniform> p: P;
@group(0) @binding(29) var<storage, read_write> out: array<u32, 64>;
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) { out[id.x % 64u] = p.n; }
";
    match translate(wgsl) {
        Err(Refusal::Slot { name, slot: 31 }) => assert_eq!(name, "the sizes buffer"),
        other => panic!("expected Refusal::Slot for the sizes buffer at 31, got {other:?}"),
    }
}

#[test]
fn a_runtime_sized_array_whose_index_is_not_its_binding_is_refused() {
    let wgsl = "
struct P { n: u32 }
@group(0) @binding(1) var<uniform> p: P;
@group(0) @binding(0) var<storage, read_write> a: array<f32>;
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) {
    if (id.x < arrayLength(&a)) { a[id.x] = f32(p.n); }
}
";
    match translate(wgsl) {
        Err(Refusal::SizesOrder {
            name,
            index: 1,
            binding: 0,
        }) => assert_eq!(name, "a"),
        other => panic!("expected Refusal::SizesOrder for a, got {other:?}"),
    }
}

#[test]
fn a_struct_ending_in_a_runtime_sized_array_is_held_to_the_same_order() {
    let wgsl = "
struct P { n: u32 }
struct Tail { count: u32, values: array<f32> }
@group(0) @binding(1) var<uniform> p: P;
@group(0) @binding(0) var<storage, read_write> t: Tail;
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) {
    if (id.x < arrayLength(&t.values)) { t.values[id.x] = f32(p.n + t.count); }
}
";
    match translate(wgsl) {
        Err(Refusal::SizesOrder {
            name,
            index: 1,
            binding: 0,
        }) => assert_eq!(name, "t"),
        other => panic!("expected Refusal::SizesOrder for t, got {other:?}"),
    }
}

#[test]
fn a_module_that_does_not_parse_is_refused_with_nagas_report() {
    let refusal = translate("fn f( {").unwrap_err();
    assert!(matches!(refusal, Refusal::Parse(_)), "{refusal:?}");
    assert!(refusal.to_string().lines().count() > 1, "{refusal}");
    assert!(
        refusal.to_string().contains("\nerror:"),
        "naga's report: {refusal}"
    );
}

#[test]
fn a_module_that_does_not_validate_is_refused_with_nagas_report() {
    let refusal = translate("fn f() -> f32 { return 1u; }").unwrap_err();
    assert!(matches!(refusal, Refusal::Invalid(_)), "{refusal:?}");
    assert!(refusal.to_string().lines().count() > 1, "{refusal}");
    assert!(
        refusal.to_string().contains("\nerror:"),
        "naga's report: {refusal}"
    );
}

#[test]
fn an_entry_point_naga_could_not_write_is_refused_naming_it() {
    let names = [Ok::<String, &str>("a".to_owned()), Err("bad")];
    match check_translation(&["a", "b"], &names) {
        Err(Refusal::EntryPoint { name, message }) => {
            assert_eq!((name.as_str(), message.as_str()), ("b", "bad"))
        }
        other => panic!("expected Refusal::EntryPoint for b, got {other:?}"),
    }
}

#[test]
fn a_short_list_of_entry_points_is_refused_with_both_counts() {
    let names = [Ok::<String, &str>("a".to_owned())];
    match check_translation(&["a", "b"], &names) {
        Err(Refusal::Count {
            expected: 2,
            written: 1,
        }) => {}
        other => panic!("expected Refusal::Count 2 and 1, got {other:?}"),
    }
}

#[test]
fn every_entry_point_written_passes() {
    let names = [Ok::<String, &str>("a".to_owned()), Ok("b".to_owned())];
    assert!(check_translation(&["a", "b"], &names).is_ok());
}

/// S2.6: the shipped shader's shape, its globals in the same order and of the same kinds as `noise.wgsl`'s.
const SEVEN_BINDINGS: &str = "
struct Params { a: u32 }
struct Grid { b: u32 }
@group(0) @binding(0) var<uniform> P: Params;
@group(0) @binding(1) var<storage, read> T: array<f32, 2048>;
@group(0) @binding(2) var<storage, read> XS: array<f32>;
@group(0) @binding(3) var<storage, read> YS: array<f32>;
@group(0) @binding(4) var<storage, read> ZS: array<f32>;
@group(0) @binding(5) var<storage, read_write> OUT: array<f32>;
@group(0) @binding(6) var<uniform> G: Grid;

@compute @workgroup_size(64)
fn points(@builtin(global_invocation_id) id: vec3<u32>) {
    let i = id.x;
    if (i >= arrayLength(&OUT)) { return; }
    OUT[i] = XS[i] + YS[i] + ZS[i] + T[i % 2048u] + f32(P.a) + f32(G.b);
}

@compute @workgroup_size(64)
fn grid(@builtin(global_invocation_id) id: vec3<u32>) {
    let i = id.x;
    if (i >= arrayLength(&OUT)) { return; }
    OUT[i] = T[i % 2048u] + f32(P.a) + f32(G.b);
}
";

#[test]
fn seven_bindings_in_the_shipped_shape_have_distinct_slots_and_the_sizes_buffer_at_7() {
    let msl = translate(SEVEN_BINDINGS).unwrap();
    for (kernel, reads) in [("points", 7), ("grid", 4)] {
        let slots = kernel_slots(&msl, kernel);
        let mut numbers: Vec<u32> = slots.iter().map(|s| s.1).collect();
        numbers.sort_unstable();
        numbers.dedup();
        assert_eq!(
            numbers.len(),
            slots.len(),
            "{kernel}: a slot twice in {slots:?}"
        );
        assert_eq!(slots.len(), reads + 1, "{kernel}: {slots:?}");
        let sizes = slots
            .iter()
            .find(|(text, _)| text.ends_with(" _buffer_sizes"));
        assert_eq!(sizes.map(|s| s.1), Some(7), "{kernel}: {slots:?}");
    }
}
