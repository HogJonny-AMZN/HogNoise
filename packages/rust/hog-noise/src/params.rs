//! The parameter record: the enums, `NoiseParams`, its reader, its refusals and its derived values.
//!
//! A port of `hog_noise/params.py`, to the port spec's `spec/params.schema.json` and `spec/params.cases.json`. The
//! construction order and every refusal are Python's `NoiseParams.__post_init__` and `from_dict`, in their order.

use std::fmt;

/// An enum of the record: its member names (the schema's `enum`), its values (`x-values`) and its aliases
/// (`x-aliases`, the caller-facing names `params.py`'s `*_NAMES` dictionaries hold, matched ignoring case).
macro_rules! named_enum {
    (
        $(#[$doc:meta])*
        $name:ident { $($variant:ident = $value:literal => $text:literal),* $(,)? }
        aliases { $($alias:literal => $target:ident),* $(,)? }
    ) => {
        $(#[$doc])*
        #[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
        pub enum $name {
            $(
                #[doc = concat!("`", $text, "`")]
                $variant
            ),*
        }

        impl $name {
            /// Every member, in the schema's order.
            pub const ALL: &'static [Self] = &[$(Self::$variant),*];

            /// The member name, as the manifest and the schema write it (`"OPEN_SIMPLEX2"`).
            pub fn name(self) -> &'static str {
                match self {
                    $(Self::$variant => $text),*
                }
            }

            /// The member with this exact name, or `None`.
            pub fn from_name(name: &str) -> Option<Self> {
                match name {
                    $($text => Some(Self::$variant),)*
                    _ => None,
                }
            }

            /// The member a caller-facing name means (`"simplex"`), ignoring case, or `None`.
            pub fn from_alias(alias: &str) -> Option<Self> {
                #[allow(
                    clippy::match_single_binding,
                    reason = "an enum with no aliases expands to a match of the wildcard alone"
                )]
                match alias.to_lowercase().as_str() {
                    $($alias => Some(Self::$target),)*
                    _ => None,
                }
            }

            /// The integer the kernels take, the schema's `x-values`.
            pub fn value(self) -> i32 {
                match self {
                    $(Self::$variant => $value),*
                }
            }
        }
    };
}

named_enum! {
    /// The base noise function.
    NoiseType {
        OpenSimplex2 = 0 => "OPEN_SIMPLEX2",
        OpenSimplex2S = 1 => "OPEN_SIMPLEX2S",
        Cellular = 2 => "CELLULAR",
        Perlin = 3 => "PERLIN",
        ValueCubic = 4 => "VALUE_CUBIC",
        Value = 5 => "VALUE",
        WhiteNoise = 6 => "WHITE_NOISE",
        SimplexClassic = 7 => "SIMPLEX_CLASSIC",
    }
    aliases {
        "cellular" => Cellular,
        "classic_simplex" => SimplexClassic,
        "cubic" => ValueCubic,
        "fns_simplex" => SimplexClassic,
        "opensimplex2" => OpenSimplex2,
        "opensimplex2s" => OpenSimplex2S,
        "perlin" => Perlin,
        "simplex" => OpenSimplex2,
        "simplex_classic" => SimplexClassic,
        "simplex_smooth" => OpenSimplex2S,
        "value" => Value,
        "value_cubic" => ValueCubic,
        "white_noise" => WhiteNoise,
        "whitenoise" => WhiteNoise,
    }
}

named_enum! {
    /// The octave accumulation.
    FractalType {
        None = 0 => "NONE",
        Fbm = 1 => "FBM",
        Ridged = 2 => "RIDGED",
        PingPong = 3 => "PING_PONG",
        DomainWarpProgressive = 4 => "DOMAIN_WARP_PROGRESSIVE",
        DomainWarpIndependent = 5 => "DOMAIN_WARP_INDEPENDENT",
        Billow = 6 => "BILLOW",
        RigidMulti = 7 => "RIGID_MULTI",
        SlopeDamped = 8 => "SLOPE_DAMPED",
    }
    aliases {
        "billow" => Billow,
        "domain_warp_independent" => DomainWarpIndependent,
        "domain_warp_progressive" => DomainWarpProgressive,
        "fbm" => Fbm,
        "none" => None,
        "ping_pong" => PingPong,
        "pingpong" => PingPong,
        "ridged" => Ridged,
        "rigid_multi" => RigidMulti,
        "rigidmulti" => RigidMulti,
        "slope_damped" => SlopeDamped,
        "slopedamped" => SlopeDamped,
    }
}

named_enum! {
    /// The 3D coordinate rotation; `None` lets the noise type pick its default.
    Rotation3D {
        None = 0 => "NONE",
        ImproveXyPlanes = 1 => "IMPROVE_XY_PLANES",
        ImproveXzPlanes = 2 => "IMPROVE_XZ_PLANES",
    }
    aliases {}
}

named_enum! {
    /// The domain warp function; `None` is off.
    DomainWarpType {
        None = 0 => "NONE",
        OpenSimplex2 = 1 => "OPEN_SIMPLEX2",
        OpenSimplex2Reduced = 2 => "OPEN_SIMPLEX2_REDUCED",
        BasicGrid = 3 => "BASIC_GRID",
    }
    aliases {
        "basic_grid" => BasicGrid,
        "basicgrid" => BasicGrid,
        "none" => None,
        "off" => None,
        "opensimplex2" => OpenSimplex2,
        "opensimplex2_reduced" => OpenSimplex2Reduced,
        "opensimplex2reduced" => OpenSimplex2Reduced,
        "simplex" => OpenSimplex2,
        "simplex_reduced" => OpenSimplex2Reduced,
    }
}

named_enum! {
    /// FastNoiseSIMD's gradient perturb on the frequency-scaled point; `None` is off.
    PerturbType {
        None = 0 => "NONE",
        Gradient = 1 => "GRADIENT",
        GradientFractal = 2 => "GRADIENT_FRACTAL",
        Normalise = 3 => "NORMALISE",
        GradientNormalise = 4 => "GRADIENT_NORMALISE",
        GradientFractalNormalise = 5 => "GRADIENT_FRACTAL_NORMALISE",
    }
    aliases {
        "gradient" => Gradient,
        "gradient_fractal" => GradientFractal,
        "gradient_fractal_normalise" => GradientFractalNormalise,
        "gradient_normalise" => GradientNormalise,
        "gradientfractal" => GradientFractal,
        "gradientfractal_normalise" => GradientFractalNormalise,
        "none" => None,
        "normalise" => Normalise,
        "normalize" => Normalise,
        "off" => None,
    }
}

named_enum! {
    /// The cellular distance metric.
    CellularDistance {
        Euclidean = 0 => "EUCLIDEAN",
        EuclideanSq = 1 => "EUCLIDEAN_SQ",
        Manhattan = 2 => "MANHATTAN",
        Hybrid = 3 => "HYBRID",
        Natural = 4 => "NATURAL",
    }
    aliases {
        "euclidean" => Euclidean,
        "euclidean_sq" => EuclideanSq,
        "euclideansq" => EuclideanSq,
        "hybrid" => Hybrid,
        "manhattan" => Manhattan,
        "natural" => Natural,
    }
}

named_enum! {
    /// What a cellular sample returns.
    CellularReturn {
        CellValue = 0 => "CELL_VALUE",
        Distance = 1 => "DISTANCE",
        Distance2 = 2 => "DISTANCE2",
        Distance2Add = 3 => "DISTANCE2_ADD",
        Distance2Sub = 4 => "DISTANCE2_SUB",
        Distance2Mul = 5 => "DISTANCE2_MUL",
        Distance2Div = 6 => "DISTANCE2_DIV",
        NoiseLookup = 7 => "NOISE_LOOKUP",
        Distance2Cave = 8 => "DISTANCE2_CAVE",
    }
    aliases {
        "cell_value" => CellValue,
        "cellvalue" => CellValue,
        "distance" => Distance,
        "distance2" => Distance2,
        "distance2add" => Distance2Add,
        "distance2cave" => Distance2Cave,
        "distance2div" => Distance2Div,
        "distance2mul" => Distance2Mul,
        "distance2sub" => Distance2Sub,
        "noise_lookup" => NoiseLookup,
        "noiselookup" => NoiseLookup,
    }
}

named_enum! {
    /// The resolved 3D transform, derived from `Rotation3D` and the noise or warp type.
    Transform3D {
        None = 0 => "NONE",
        ImproveXyPlanes = 1 => "IMPROVE_XY_PLANES",
        ImproveXzPlanes = 2 => "IMPROVE_XZ_PLANES",
        DefaultOpenSimplex2 = 3 => "DEFAULT_OPEN_SIMPLEX2",
    }
    aliases {}
}

/// A value of the manifest's form, as `from_fields` reads it: JSON's integer, number, string and boolean.
#[derive(Clone, Debug, PartialEq)]
pub enum ParamValue {
    /// A JSON integer.
    Int(i64),
    /// A JSON number that is not an integer, or a non-finite value decoded from its string spelling.
    Float(f64),
    /// A JSON string: an enum's member name.
    Str(String),
    /// A JSON boolean, refused for every field.
    Bool(bool),
}

/// One of `kernel_args`: an integer or a float, as Python's tuple holds them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Number {
    /// An integer argument.
    Int(i64),
    /// A float argument.
    Float(f64),
}

/// The record cases' two kinds of refusal: Python's `ValueError` and `NotImplementedError`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ErrorKind {
    /// A value that never makes sense (Python's `ValueError`).
    Invalid,
    /// A combination not built yet (Python's `NotImplementedError`), or a capability this crate has not ported.
    Unsupported,
}

/// A refused record: its kind, the field it names (`None` for an unknown key) and why.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ParamsError {
    /// Which of Python's two errors it is.
    pub kind: ErrorKind,
    /// The field refused, or `None` for an unknown key or a refusal that names no single field.
    pub field: Option<String>,
    /// Why: Python's message where Python refuses the record too.
    pub message: String,
}

impl ParamsError {
    pub(crate) fn invalid(field: &str, message: String) -> Self {
        Self {
            kind: ErrorKind::Invalid,
            field: Some(field.to_owned()),
            message,
        }
    }

    pub(crate) fn unsupported(field: Option<&str>, message: String) -> Self {
        Self {
            kind: ErrorKind::Unsupported,
            field: field.map(str::to_owned),
            message,
        }
    }
}

impl fmt::Display for ParamsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match &self.field {
            Some(field) => write!(f, "{field}: {}", self.message),
            None => f.write_str(&self.message),
        }
    }
}

impl std::error::Error for ParamsError {}

/// The fields, in the schema's `x-field-order` (the dataclass's).
pub const FIELD_ORDER: [&str; 25] = [
    "seed",
    "frequency",
    "noise_type",
    "fractal_type",
    "octaves",
    "lacunarity",
    "gain",
    "weighted_strength",
    "ping_pong_strength",
    "rotation_3d",
    "cellular_distance",
    "cellular_return",
    "cellular_jitter",
    "domain_warp",
    "domain_warp_amp",
    "perturb",
    "perturb_amp",
    "perturb_frequency",
    "perturb_octaves",
    "perturb_lacunarity",
    "perturb_gain",
    "perturb_normalise_length",
    "cellular_lookup_type",
    "cellular_lookup_frequency",
    "slope_damping",
];

const DERIVATIVES_DESIGN: &str = "Docs/design/2026-11-28-analytic-derivatives.md";

/// Everything a noise kernel needs. Build it with a struct literal over `NoiseParams::default()` and `new`, or
/// read it with `from_fields`; each normalises and refuses as Python's construction does.
#[derive(Clone, Debug, PartialEq)]
pub struct NoiseParams {
    /// The integer seed, wrapped to int32 as the reference does (`Sampler::new` wraps it once).
    pub seed: i64,
    /// The coordinate scale, applied before everything else.
    pub frequency: f64,
    /// The base noise function.
    pub noise_type: NoiseType,
    /// The octave accumulation; `None` samples once.
    pub fractal_type: FractalType,
    /// The octave count, ignored when `fractal_type` is `None`. `new` raises it to at least 1.
    pub octaves: i64,
    /// The frequency multiplier per octave.
    pub lacunarity: f64,
    /// The amplitude multiplier per octave.
    pub gain: f64,
    /// The octave weighting by the previous octave's value; 0 disables it.
    pub weighted_strength: f64,
    /// The fold strength for `PingPong`.
    pub ping_pong_strength: f64,
    /// The 3D rotation; `None` lets the noise type pick its default.
    pub rotation_3d: Rotation3D,
    /// The metric for cellular noise.
    pub cellular_distance: CellularDistance,
    /// What cellular noise returns.
    pub cellular_return: CellularReturn,
    /// The cell point jitter for cellular noise; 1.0 is the reference's default.
    pub cellular_jitter: f64,
    /// The warp of the raw coordinates before the noise; `None` is off. It shares the noise's frequency, seed,
    /// octaves, gain and lacunarity, as in the reference. Under the `DomainWarpProgressive` or
    /// `DomainWarpIndependent` fractal the warp runs the octaves and the noise samples once, the reference's split;
    /// under any other fractal the warp is a single step and the noise keeps its octaves.
    pub domain_warp: DomainWarpType,
    /// The warp amplitude in coordinate units, scaled by the fractal bounding as the reference does.
    pub domain_warp_amp: f64,
    /// FastNoiseSIMD's gradient perturb of the frequency-scaled point; `None` is off.
    pub perturb: PerturbType,
    /// The perturb's amplitude in frequency-scaled units (1.0 is one lattice cell of the noise).
    pub perturb_amp: f64,
    /// The perturb lattice's frequency relative to the noise's; 0.5 is FastNoiseSIMD's default.
    pub perturb_frequency: f64,
    /// The octaves of the fractal perturb modes. `new` raises it to at least 1.
    pub perturb_octaves: i64,
    /// The fractal perturb's frequency multiplier per octave.
    pub perturb_lacunarity: f64,
    /// The fractal perturb's amplitude multiplier per octave.
    pub perturb_gain: f64,
    /// For the normalise perturb modes, the point's length in coordinate units afterwards.
    pub perturb_normalise_length: f64,
    /// For the `NoiseLookup` return, the noise sampled at the nearest cell point (any type but cellular).
    pub cellular_lookup_type: NoiseType,
    /// That lookup's frequency over the cell point; 0.2 is FastNoiseSIMD's default.
    pub cellular_lookup_frequency: f64,
    /// The slope-damped fractal's strength `k` in `amp * n / (1 + k |d|^2)`, where `d` is the sum of the octaves' own
    /// gradients so far; 0 is FBm. Read only by that fractal, and refused by `new` unless finite and at least 0,
    /// whatever the fractal.
    pub slope_damping: f64,
}

impl Default for NoiseParams {
    /// The schema's defaults.
    fn default() -> Self {
        Self {
            seed: 1337,
            frequency: 0.01,
            noise_type: NoiseType::OpenSimplex2,
            fractal_type: FractalType::None,
            octaves: 3,
            lacunarity: 2.0,
            gain: 0.5,
            weighted_strength: 0.0,
            ping_pong_strength: 2.0,
            rotation_3d: Rotation3D::None,
            cellular_distance: CellularDistance::EuclideanSq,
            cellular_return: CellularReturn::Distance,
            cellular_jitter: 1.0,
            domain_warp: DomainWarpType::None,
            domain_warp_amp: 1.0,
            perturb: PerturbType::None,
            perturb_amp: 1.0,
            perturb_frequency: 0.5,
            perturb_octaves: 3,
            perturb_lacunarity: 2.0,
            perturb_gain: 0.5,
            perturb_normalise_length: 1.0,
            cellular_lookup_type: NoiseType::OpenSimplex2,
            cellular_lookup_frequency: 0.2,
            slope_damping: 1.0,
        }
    }
}

/// params.py: slope_damped_refusal, in `gradient_refusal`'s order.
fn slope_damped_refusal(
    noise: NoiseType,
    warp: DomainWarpType,
    perturb: PerturbType,
) -> Option<ParamsError> {
    if noise == NoiseType::WhiteNoise {
        return Some(ParamsError::invalid(
            "noise_type",
            "the slope-damped fractal cannot take white noise, and never will: white noise has no derivative".into(),
        ));
    }
    if warp != DomainWarpType::None {
        return Some(ParamsError::unsupported(
            Some("domain_warp"),
            format!(
                "the slope-damped fractal under a domain warp comes in stage 3 of {DERIVATIVES_DESIGN}"
            ),
        ));
    }
    if perturb != PerturbType::None {
        return Some(ParamsError::unsupported(
            Some("perturb"),
            format!(
                "the slope-damped fractal under a perturb comes in stage 3 of {DERIVATIVES_DESIGN}"
            ),
        ));
    }
    if noise == NoiseType::Cellular {
        return Some(ParamsError::unsupported(
            Some("noise_type"),
            format!(
                "the slope-damped fractal over cellular noise comes in stage 4 of {DERIVATIVES_DESIGN}"
            ),
        ));
    }
    None
}

fn read_enum<E>(
    field: &str,
    enum_name: &str,
    value: &ParamValue,
    from_name: fn(&str) -> Option<E>,
) -> Result<E, ParamsError> {
    if let ParamValue::Str(name) = value
        && let Some(member) = from_name(name)
    {
        return Ok(member);
    }
    Err(ParamsError::invalid(
        field,
        format!("{value:?} is not a {enum_name} member name"),
    ))
}

fn read_int(field: &str, value: &ParamValue) -> Result<i64, ParamsError> {
    match value {
        ParamValue::Int(i) => Ok(*i),
        ParamValue::Float(_) => Err(ParamsError::invalid(
            field,
            format!("{value:?} is not an integer"),
        )),
        _ => Err(ParamsError::invalid(
            field,
            format!("{value:?} is not a number"),
        )),
    }
}

fn read_float(field: &str, value: &ParamValue) -> Result<f64, ParamsError> {
    match value {
        ParamValue::Int(i) => Ok(*i as f64),
        ParamValue::Float(f) => Ok(*f),
        _ => Err(ParamsError::invalid(
            field,
            format!("{value:?} is not a number"),
        )),
    }
}

impl NoiseParams {
    /// Normalise and refuse as Python's `__post_init__` does, in its order: `slope_damping` finite and at least 0;
    /// the slope-damped fractal's refusals; `perturb_octaves` to at least 1; a cellular lookup refused; `octaves` to
    /// at least 1.
    ///
    /// # Errors
    ///
    /// An `Invalid` error for a `slope_damping` that is negative, infinite or NaN, for white noise under the
    /// slope-damped fractal, and for a cellular `cellular_lookup_type`. An `Unsupported` error for the slope-damped
    /// fractal under a warp or a perturb, or over cellular noise.
    pub fn new(mut self) -> Result<NoiseParams, ParamsError> {
        // NaN fails the comparison too, as in Python
        if !(0.0 <= self.slope_damping && self.slope_damping < f64::INFINITY) {
            return Err(ParamsError::invalid(
                "slope_damping",
                format!(
                    "slope_damping must be finite and at least 0; got {}",
                    self.slope_damping
                ),
            ));
        }
        if self.fractal_type == FractalType::SlopeDamped
            && let Some(refusal) =
                slope_damped_refusal(self.noise_type, self.domain_warp, self.perturb)
        {
            return Err(refusal);
        }
        self.perturb_octaves = self.perturb_octaves.max(1);
        if self.cellular_lookup_type == NoiseType::Cellular {
            return Err(ParamsError::invalid(
                "cellular_lookup_type",
                "cellular_lookup_type cannot be cellular itself".into(),
            ));
        }
        self.octaves = self.octaves.max(1);
        Ok(self)
    }

    /// Read a record in the manifest's form, as Python's `from_dict` does: a missing field takes its default; an
    /// unknown key, an enum value that is not a member name, a `Bool` or `Str` for a number, and a `Float` for an
    /// integer field are refused; an `Int` for a float field becomes a float. Then `new`.
    ///
    /// # Errors
    ///
    /// An `Invalid` error for each refusal above, naming the field (`None` for unknown keys), and whatever `new`
    /// refuses.
    pub fn from_fields(fields: &[(&str, ParamValue)]) -> Result<NoiseParams, ParamsError> {
        let mut unknown: Vec<&str> = fields
            .iter()
            .map(|(k, _)| *k)
            .filter(|k| !FIELD_ORDER.contains(k))
            .collect();
        if !unknown.is_empty() {
            unknown.sort_unstable();
            unknown.dedup();
            return Err(ParamsError {
                kind: ErrorKind::Invalid,
                field: None,
                message: format!("unknown NoiseParams field(s): {unknown:?}"),
            });
        }
        let mut p = Self::default();
        for (name, value) in fields {
            p.set(name, value)?;
        }
        p.new()
    }

    fn set(&mut self, field: &str, v: &ParamValue) -> Result<(), ParamsError> {
        match field {
            "seed" => self.seed = read_int(field, v)?,
            "frequency" => self.frequency = read_float(field, v)?,
            "noise_type" => {
                self.noise_type = read_enum(field, "NoiseType", v, NoiseType::from_name)?
            }
            "fractal_type" => {
                self.fractal_type = read_enum(field, "FractalType", v, FractalType::from_name)?
            }
            "octaves" => self.octaves = read_int(field, v)?,
            "lacunarity" => self.lacunarity = read_float(field, v)?,
            "gain" => self.gain = read_float(field, v)?,
            "weighted_strength" => self.weighted_strength = read_float(field, v)?,
            "ping_pong_strength" => self.ping_pong_strength = read_float(field, v)?,
            "rotation_3d" => {
                self.rotation_3d = read_enum(field, "Rotation3D", v, Rotation3D::from_name)?
            }
            "cellular_distance" => {
                self.cellular_distance =
                    read_enum(field, "CellularDistance", v, CellularDistance::from_name)?
            }
            "cellular_return" => {
                self.cellular_return =
                    read_enum(field, "CellularReturn", v, CellularReturn::from_name)?
            }
            "cellular_jitter" => self.cellular_jitter = read_float(field, v)?,
            "domain_warp" => {
                self.domain_warp = read_enum(field, "DomainWarpType", v, DomainWarpType::from_name)?
            }
            "domain_warp_amp" => self.domain_warp_amp = read_float(field, v)?,
            "perturb" => self.perturb = read_enum(field, "PerturbType", v, PerturbType::from_name)?,
            "perturb_amp" => self.perturb_amp = read_float(field, v)?,
            "perturb_frequency" => self.perturb_frequency = read_float(field, v)?,
            "perturb_octaves" => self.perturb_octaves = read_int(field, v)?,
            "perturb_lacunarity" => self.perturb_lacunarity = read_float(field, v)?,
            "perturb_gain" => self.perturb_gain = read_float(field, v)?,
            "perturb_normalise_length" => self.perturb_normalise_length = read_float(field, v)?,
            "cellular_lookup_type" => {
                self.cellular_lookup_type = read_enum(field, "NoiseType", v, NoiseType::from_name)?
            }
            "cellular_lookup_frequency" => self.cellular_lookup_frequency = read_float(field, v)?,
            "slope_damping" => self.slope_damping = read_float(field, v)?,
            _ => unreachable!("from_fields refused {field} as unknown"),
        }
        Ok(())
    }

    /// Every field in `FIELD_ORDER`, enums as member names: the manifest's form, the inverse of `from_fields` (Python's
    /// `to_dict`).
    pub fn to_fields(&self) -> Vec<(&'static str, ParamValue)> {
        use ParamValue::{Float, Int, Str};
        let name = |s: &str| Str(s.to_owned());
        vec![
            ("seed", Int(self.seed)),
            ("frequency", Float(self.frequency)),
            ("noise_type", name(self.noise_type.name())),
            ("fractal_type", name(self.fractal_type.name())),
            ("octaves", Int(self.octaves)),
            ("lacunarity", Float(self.lacunarity)),
            ("gain", Float(self.gain)),
            ("weighted_strength", Float(self.weighted_strength)),
            ("ping_pong_strength", Float(self.ping_pong_strength)),
            ("rotation_3d", name(self.rotation_3d.name())),
            ("cellular_distance", name(self.cellular_distance.name())),
            ("cellular_return", name(self.cellular_return.name())),
            ("cellular_jitter", Float(self.cellular_jitter)),
            ("domain_warp", name(self.domain_warp.name())),
            ("domain_warp_amp", Float(self.domain_warp_amp)),
            ("perturb", name(self.perturb.name())),
            ("perturb_amp", Float(self.perturb_amp)),
            ("perturb_frequency", Float(self.perturb_frequency)),
            ("perturb_octaves", Int(self.perturb_octaves)),
            ("perturb_lacunarity", Float(self.perturb_lacunarity)),
            ("perturb_gain", Float(self.perturb_gain)),
            (
                "perturb_normalise_length",
                Float(self.perturb_normalise_length),
            ),
            (
                "cellular_lookup_type",
                name(self.cellular_lookup_type.name()),
            ),
            (
                "cellular_lookup_frequency",
                Float(self.cellular_lookup_frequency),
            ),
            ("slope_damping", Float(self.slope_damping)),
        ]
    }

    /// params.py: fractal_bounding, the reference's `mFractalBounding`.
    pub fn fractal_bounding(&self) -> f64 {
        let gain = self.gain.abs();
        let mut amp = gain;
        let mut amp_fractal = 1.0;
        for _ in 1..self.octaves {
            amp_fractal += amp;
            amp *= gain;
        }
        1.0 / amp_fractal
    }

    /// params.py: transform_3d, the reference's `UpdateTransformType3D`.
    pub fn transform_3d(&self) -> Transform3D {
        match self.rotation_3d {
            Rotation3D::ImproveXyPlanes => Transform3D::ImproveXyPlanes,
            Rotation3D::ImproveXzPlanes => Transform3D::ImproveXzPlanes,
            Rotation3D::None => match self.noise_type {
                NoiseType::OpenSimplex2 | NoiseType::OpenSimplex2S => {
                    Transform3D::DefaultOpenSimplex2
                }
                _ => Transform3D::None,
            },
        }
    }

    /// params.py: warp_transform_3d, the reference's `UpdateWarpTransformType3D`.
    pub fn warp_transform_3d(&self) -> Transform3D {
        match self.rotation_3d {
            Rotation3D::ImproveXyPlanes => Transform3D::ImproveXyPlanes,
            Rotation3D::ImproveXzPlanes => Transform3D::ImproveXzPlanes,
            Rotation3D::None => match self.domain_warp {
                DomainWarpType::OpenSimplex2 | DomainWarpType::OpenSimplex2Reduced => {
                    Transform3D::DefaultOpenSimplex2
                }
                _ => Transform3D::None,
            },
        }
    }

    /// params.py: noise_fractal_type: the domain-warp fractals leave the noise single-octave.
    pub fn noise_fractal_type(&self) -> FractalType {
        match self.fractal_type {
            FractalType::DomainWarpProgressive | FractalType::DomainWarpIndependent => {
                FractalType::None
            }
            other => other,
        }
    }

    /// params.py: warp_fractal: 0 single, 1 progressive, 2 independent.
    pub fn warp_fractal(&self) -> i32 {
        match self.fractal_type {
            FractalType::DomainWarpProgressive => 1,
            FractalType::DomainWarpIndependent => 2,
            _ => 0,
        }
    }

    /// params.py: kernel_args: the 28 scalars every kernel takes, in their one order, enums as their values.
    pub fn kernel_args(&self) -> Vec<Number> {
        use Number::{Float, Int};
        let bounding = self.fractal_bounding();
        vec![
            Int(self.seed),
            Float(self.frequency),
            Int(self.noise_type.value().into()),
            Int(self.noise_fractal_type().value().into()),
            Int(self.octaves),
            Float(self.lacunarity),
            Float(self.gain),
            Float(self.weighted_strength),
            Float(self.ping_pong_strength),
            Float(bounding),
            Int(self.cellular_distance.value().into()),
            Int(self.cellular_return.value().into()),
            Float(self.cellular_jitter),
            Int(self.transform_3d().value().into()),
            Int(self.domain_warp.value().into()),
            Float(self.domain_warp_amp * bounding),
            Int(self.warp_fractal().into()),
            Int(self.warp_transform_3d().value().into()),
            Int(self.cellular_lookup_type.value().into()),
            Float(self.cellular_lookup_frequency),
            Int(self.perturb.value().into()),
            Float(self.perturb_amp),
            Float(self.perturb_frequency),
            Int(self.perturb_octaves),
            Float(self.perturb_lacunarity),
            Float(self.perturb_gain),
            Float(self.perturb_normalise_length),
            Float(self.slope_damping),
        ]
    }
}
