//! The MSL emitter: HogNoise's `noise.wgsl` as Metal Shading Language, through naga's library, with binding `n` at
//! `[[buffer(n)]]` and the sizes buffer after the last binding.
//!
//! The contract is the Metal spec, `Docs/superpowers/specs/2026-12-17-metal-shaders.md`, S1 and S2.

#![forbid(unsafe_code)]

use std::fmt;

/// The naga version this crate is built from: the shaders' pin, `apps/hog-noise-tools/naga-version.txt`.
pub const NAGA_VERSION: &str = "29.0.2";

/// The Metal Shading Language version written, as `(major, minor)`.
pub const LANG_VERSION: (u8, u8) = (2, 1);

/// The highest buffer slot Metal has: slots 0 to 30.
pub const MAX_SLOT: u32 = 30;

/// Why a module was not written.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Refusal {
    /// The WGSL does not parse; naga's report.
    Parse(String),
    /// The module does not validate; naga's report.
    Invalid(String),
    /// A binding outside group 0.
    Group {
        /// The global's name.
        name: String,
        /// Its group.
        group: u32,
        /// Its binding.
        binding: u32,
    },
    /// A slot past Metal's last, `MAX_SLOT`.
    Slot {
        /// The global's name, or `the sizes buffer`.
        name: String,
        /// The slot it would take.
        slot: u32,
    },
    /// A runtime-sized global whose index in the module is not its binding.
    SizesOrder {
        /// The global's name.
        name: String,
        /// Its index among the module's globals.
        index: usize,
        /// Its binding.
        binding: u32,
    },
    /// naga's Metal writer failed.
    Write(String),
    /// naga left an entry point out.
    EntryPoint {
        /// The entry point.
        name: String,
        /// naga's error for it.
        message: String,
    },
    /// naga recorded another number of entry points than the module has.
    Count {
        /// The module's entry points.
        expected: usize,
        /// The entry points naga recorded.
        written: usize,
    },
}

impl fmt::Display for Refusal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Parse(report) => write!(f, "the WGSL does not parse:\n{report}"),
            Self::Invalid(report) => write!(f, "the module does not validate:\n{report}"),
            Self::Group {
                name,
                group,
                binding,
            } => write!(
                f,
                "{name} is bound at group {group}, binding {binding}: only group 0 has Metal buffer slots"
            ),
            Self::Slot { name, slot } => write!(
                f,
                "{name} would take buffer slot {slot}, past Metal's last, {MAX_SLOT}"
            ),
            Self::SizesOrder {
                name,
                index,
                binding,
            } => write!(
                f,
                "{name} is runtime-sized at binding {binding} but is global {index}: its sizes field would be \
                 size{index}, not size{binding}"
            ),
            Self::Write(message) => write!(f, "naga's Metal writer failed: {message}"),
            Self::EntryPoint { name, message } => {
                write!(f, "naga left the entry point {name} out: {message}")
            }
            Self::Count { expected, written } => write!(
                f,
                "naga recorded {written} entry points for a module of {expected}"
            ),
        }
    }
}

impl std::error::Error for Refusal {}

/// Whether a global of type `ty` gets a field in naga's sizes buffer: a runtime-sized array, or a struct whose last
/// member is one, as naga 29.0.2's `needs_array_length` (`back/msl/writer.rs` 603) decides.
fn runtime_sized(module: &naga::Module, ty: naga::Handle<naga::Type>) -> bool {
    let dynamic = |ty: naga::Handle<naga::Type>| {
        matches!(
            module.types[ty].inner,
            naga::TypeInner::Array {
                size: naga::ArraySize::Dynamic,
                ..
            }
        )
    };
    match &module.types[ty].inner {
        naga::TypeInner::Struct { members, .. } => members.last().is_some_and(|m| dynamic(m.ty)),
        _ => dynamic(ty),
    }
}

/// The checks of S1's step 3 on the module's bound globals, in declaration order, then the sizes slot: the highest
/// group-0 binding plus 1.
fn slots(
    module: &naga::Module,
) -> Result<(Vec<naga::ResourceBinding>, naga::back::msl::Slot), Refusal> {
    let mut bound = Vec::new();
    for (index, (handle, global)) in module.global_variables.iter().enumerate() {
        let Some(binding) = global.binding else {
            continue;
        };
        let name = global
            .name
            .clone()
            .unwrap_or_else(|| format!("global #{}", handle.index()));
        if binding.group != 0 {
            return Err(Refusal::Group {
                name,
                group: binding.group,
                binding: binding.binding,
            });
        }
        if binding.binding > MAX_SLOT {
            return Err(Refusal::Slot {
                name,
                slot: binding.binding,
            });
        }
        if runtime_sized(module, global.ty) && u32::try_from(index).ok() != Some(binding.binding) {
            return Err(Refusal::SizesOrder {
                name,
                index,
                binding: binding.binding,
            });
        }
        bound.push(binding);
    }
    let sizes = bound.iter().map(|b| b.binding + 1).max().unwrap_or(0);
    if sizes > MAX_SLOT {
        return Err(Refusal::Slot {
            name: "the sizes buffer".to_owned(),
            slot: sizes,
        });
    }
    Ok((bound, slot(sizes)?))
}

/// A slot already checked against `MAX_SLOT`, as naga's `u8`, with no cast that could truncate.
fn slot(n: u32) -> Result<naga::back::msl::Slot, Refusal> {
    naga::back::msl::Slot::try_from(n).map_err(|_| Refusal::Slot {
        name: format!("slot {n}"),
        slot: n,
    })
}

/// The module `wgsl` as Metal Shading Language: each group-0 binding `n` at `[[buffer(n)]]`, and the sizes buffer
/// at the highest binding plus 1, in every kernel (the Metal spec's S1).
///
/// # Errors
///
/// A [`Refusal`] naming the first thing that stops it, in S1's order: parse, validation, the bindings, naga's
/// writer, then an entry point naga left out.
pub fn translate(wgsl: &str) -> Result<String, Refusal> {
    use naga::back::msl;
    use naga::valid::{ValidationFlags, Validator};

    let module =
        naga::front::wgsl::parse_str(wgsl).map_err(|e| Refusal::Parse(e.emit_to_string(wgsl)))?;
    let info = Validator::new(ValidationFlags::all(), msl::supported_capabilities())
        .validate(&module)
        .map_err(|e| Refusal::Invalid(e.emit_to_string(wgsl)))?;
    let (bound, sizes) = slots(&module)?;

    let mut resources = msl::BindingMap::new();
    for binding in bound {
        resources.insert(
            binding,
            msl::BindTarget {
                buffer: Some(slot(binding.binding)?),
                ..Default::default()
            },
        );
    }
    let per_entry_point_map = module
        .entry_points
        .iter()
        .map(|ep| {
            let map = msl::EntryPointResources {
                resources: resources.clone(),
                sizes_buffer: Some(sizes),
                ..Default::default()
            };
            (ep.name.clone(), map)
        })
        .collect();
    let options = msl::Options {
        lang_version: LANG_VERSION,
        per_entry_point_map,
        fake_missing_bindings: false,
        ..Default::default()
    };

    let (text, translation) =
        msl::write_string(&module, &info, &options, &msl::PipelineOptions::default())
            .map_err(|e| Refusal::Write(e.to_string()))?;
    let names: Vec<&str> = module
        .entry_points
        .iter()
        .map(|ep| ep.name.as_str())
        .collect();
    check_translation(&names, &translation.entry_point_names)?;
    Ok(text)
}

/// Whether naga wrote every one of `entry_points`, from its `TranslationInfo.entry_point_names`.
///
/// # Errors
///
/// [`Refusal::EntryPoint`] for the first one it left out, and [`Refusal::Count`] when `names` is not one per entry
/// point.
pub fn check_translation<E: fmt::Display>(
    entry_points: &[&str],
    names: &[Result<String, E>],
) -> Result<(), Refusal> {
    for (name, written) in entry_points.iter().zip(names) {
        if let Err(e) = written {
            return Err(Refusal::EntryPoint {
                name: (*name).to_owned(),
                message: e.to_string(),
            });
        }
    }
    if names.len() != entry_points.len() {
        return Err(Refusal::Count {
            expected: entry_points.len(),
            written: names.len(),
        });
    }
    Ok(())
}
