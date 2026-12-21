// The record every noise reads: the 25 fields of spec/params.schema.json, their reader, refusals and derived values.
using System;
using System.Collections.Generic;
using System.Globalization;

namespace HogNoise
{
    /// <summary>Everything a noise needs, as settable properties defaulting to the schema's defaults. <see
    /// cref="Validated"/> normalises and refuses as Python's <c>NoiseParams</c> does; a <c>Sampler</c>
    /// validates the record it is given again.</summary>
    /// <remarks>params.py: NoiseParams</remarks>
    public sealed class NoiseParams
    {
        /// <summary>The seed; wrapped to 32 bits where the noises use it, as the reference does.</summary>
        public long Seed { get; set; } = 1337;

        /// <summary>The coordinate scale applied before everything else.</summary>
        public double Frequency { get; set; } = 0.01;

        /// <summary>The base noise function.</summary>
        public NoiseType NoiseType { get; set; } = NoiseType.OpenSimplex2;

        /// <summary>How octaves are accumulated; <see cref="FractalType.None"/> samples once.</summary>
        public FractalType FractalType { get; set; } = FractalType.None;

        /// <summary>The octave count; never below 1 once validated.</summary>
        public long Octaves { get; set; } = 3;

        /// <summary>The frequency multiplier per octave.</summary>
        public double Lacunarity { get; set; } = 2.0;

        /// <summary>The amplitude multiplier per octave.</summary>
        public double Gain { get; set; } = 0.5;

        /// <summary>Octave weighting by the previous octave's value; 0 disables it.</summary>
        public double WeightedStrength { get; set; }

        /// <summary>The fold strength of <see cref="FractalType.PingPong"/>.</summary>
        public double PingPongStrength { get; set; } = 2.0;

        /// <summary>The 3D rotation; <see cref="Rotation3D.None"/> lets the noise type pick its default.</summary>
        public Rotation3D Rotation3D { get; set; } = Rotation3D.None;

        /// <summary>The cellular distance.</summary>
        public CellularDistance CellularDistance { get; set; } = CellularDistance.EuclideanSq;

        /// <summary>What a cellular sample returns.</summary>
        public CellularReturn CellularReturn { get; set; } = CellularReturn.Distance;

        /// <summary>The cell point jitter.</summary>
        public double CellularJitter { get; set; } = 1.0;

        /// <summary>The domain warp; <see cref="DomainWarpType.None"/> is off.</summary>
        public DomainWarpType DomainWarp { get; set; } = DomainWarpType.None;

        /// <summary>The warp's amplitude in coordinate units, scaled by the fractal bounding.</summary>
        public double DomainWarpAmp { get; set; } = 1.0;

        /// <summary>FastNoiseSIMD's gradient perturb; <see cref="PerturbType.None"/> is off.</summary>
        public PerturbType Perturb { get; set; } = PerturbType.None;

        /// <summary>The perturb's amplitude, in frequency-scaled units.</summary>
        public double PerturbAmp { get; set; } = 1.0;

        /// <summary>The perturb lattice's frequency relative to the noise's.</summary>
        public double PerturbFrequency { get; set; } = 0.5;

        /// <summary>The fractal perturb's octaves; never below 1 once validated.</summary>
        public long PerturbOctaves { get; set; } = 3;

        /// <summary>The fractal perturb's frequency multiplier per octave.</summary>
        public double PerturbLacunarity { get; set; } = 2.0;

        /// <summary>The fractal perturb's amplitude multiplier per octave.</summary>
        public double PerturbGain { get; set; } = 0.5;

        /// <summary>For the normalise perturbs, the point's length in coordinate units after.</summary>
        public double PerturbNormaliseLength { get; set; } = 1.0;

        /// <summary>For the noise-lookup return: the noise sampled at the nearest cell point (any but cellular).</summary>
        public NoiseType CellularLookupType { get; set; } = NoiseType.OpenSimplex2;

        /// <summary>That lookup's frequency over the cell point.</summary>
        public double CellularLookupFrequency { get; set; } = 0.2;

        /// <summary>The slope-damped fractal's strength; finite and at least 0.</summary>
        public double SlopeDamping { get; set; } = 1.0;

        /// <summary>A copy of this record.</summary>
        public NoiseParams Clone() => (NoiseParams)MemberwiseClone();

        /// <summary>The design that lifts the slope-damped fractal's refusals, as Python's messages name it.</summary>
        private const string DerivativesDesign = "Docs/design/2026-11-28-analytic-derivatives.md";

        /// <summary>The fields' schema names, in the schema's <c>x-field-order</c>.</summary>
        internal static readonly string[] FieldOrder =
        {
            "seed", "frequency", "noise_type", "fractal_type", "octaves", "lacunarity", "gain", "weighted_strength",
            "ping_pong_strength", "rotation_3d", "cellular_distance", "cellular_return", "cellular_jitter", "domain_warp",
            "domain_warp_amp", "perturb", "perturb_amp", "perturb_frequency", "perturb_octaves", "perturb_lacunarity",
            "perturb_gain", "perturb_normalise_length", "cellular_lookup_type", "cellular_lookup_frequency",
            "slope_damping",
        };

        /// <summary>A normalised copy: the octave counts raised to at least 1, and the record refused where Python's
        /// <c>NoiseParams</c> refuses it, in its order. This record is unchanged.</summary>
        /// <exception cref="NoiseParamsException">When the record is refused, naming the field.</exception>
        /// <remarks>params.py: NoiseParams.__post_init__</remarks>
        public NoiseParams Validated()
        {
            NoiseParams p = Clone();
            // Python's construction makes each enum from its value first, refusing one that is no member
            Member(NoiseType, "noise_type");
            Member(FractalType, "fractal_type");
            Member(DomainWarp, "domain_warp");
            Member(Perturb, "perturb");
            // NaN fails the comparison too, as in Python
            if (!(p.SlopeDamping >= 0.0 && p.SlopeDamping < double.PositiveInfinity))
            {
                throw Invalid("slope_damping", $"must be finite and at least 0; got {Show(p.SlopeDamping)}");
            }
            if (p.FractalType == FractalType.SlopeDamped)
            {
                SlopeDampedRefusal(p.NoiseType, p.DomainWarp, p.Perturb);
            }
            Member(Rotation3D, "rotation_3d");
            p.PerturbOctaves = p.PerturbOctaves < 1 ? 1 : p.PerturbOctaves;
            Member(CellularDistance, "cellular_distance");
            Member(CellularReturn, "cellular_return");
            Member(CellularLookupType, "cellular_lookup_type");
            if (p.CellularLookupType == NoiseType.Cellular)
            {
                throw Invalid("cellular_lookup_type", "cannot be cellular itself");
            }
            p.Octaves = p.Octaves < 1 ? 1 : p.Octaves;
            return p;
        }

        /// <summary>A validated record from the manifest's form, as Python's <c>from_dict</c> reads it: a missing field
        /// takes its default; a value is an integer if it is a <c>long</c> or <c>int</c>, a float if a <c>double</c> or
        /// <c>float</c>, a name if a <c>string</c>; a boolean, a string for a number, a float for an integer field, a
        /// name that is no member's, and anything else, null included, are refused; an integer for a float field
        /// becomes a float. A field given twice keeps its last value.</summary>
        /// <exception cref="NoiseParamsException">For an unknown key (naming no field), or a value refused above
        /// (naming its field); and whatever <see cref="Validated"/> refuses.</exception>
        /// <remarks>params.py: NoiseParams.from_dict</remarks>
        public static NoiseParams FromFields(IEnumerable<KeyValuePair<string, object?>> fields)
        {
            if (fields == null)
            {
                throw new ArgumentNullException(nameof(fields));
            }
            var given = new List<KeyValuePair<string, object?>>(fields);
            var unknown = new SortedSet<string>(StringComparer.Ordinal);
            foreach (var field in given)
            {
                if (Array.IndexOf(FieldOrder, field.Key) < 0)
                {
                    unknown.Add(field.Key);
                }
            }
            if (unknown.Count > 0)
            {
                throw new NoiseParamsException(
                    ParamsErrorKind.Invalid, null, $"unknown NoiseParams field(s): {string.Join(", ", unknown)}");
            }
            var p = new NoiseParams();
            foreach (var field in given)
            {
                p.Set(field.Key, field.Value);
            }
            return p.Validated();
        }

        private void Set(string field, object? value)
        {
            switch (field)
            {
                case "seed": Seed = ReadInt(field, value); break;
                case "frequency": Frequency = ReadFloat(field, value); break;
                case "noise_type": NoiseType = ReadEnum<NoiseType>(field, value, EnumNames.TryFromName); break;
                case "fractal_type": FractalType = ReadEnum<FractalType>(field, value, EnumNames.TryFromName); break;
                case "octaves": Octaves = ReadInt(field, value); break;
                case "lacunarity": Lacunarity = ReadFloat(field, value); break;
                case "gain": Gain = ReadFloat(field, value); break;
                case "weighted_strength": WeightedStrength = ReadFloat(field, value); break;
                case "ping_pong_strength": PingPongStrength = ReadFloat(field, value); break;
                case "rotation_3d": Rotation3D = ReadEnum<Rotation3D>(field, value, EnumNames.TryFromName); break;
                case "cellular_distance": CellularDistance = ReadEnum<CellularDistance>(field, value, EnumNames.TryFromName); break;
                case "cellular_return": CellularReturn = ReadEnum<CellularReturn>(field, value, EnumNames.TryFromName); break;
                case "cellular_jitter": CellularJitter = ReadFloat(field, value); break;
                case "domain_warp": DomainWarp = ReadEnum<DomainWarpType>(field, value, EnumNames.TryFromName); break;
                case "domain_warp_amp": DomainWarpAmp = ReadFloat(field, value); break;
                case "perturb": Perturb = ReadEnum<PerturbType>(field, value, EnumNames.TryFromName); break;
                case "perturb_amp": PerturbAmp = ReadFloat(field, value); break;
                case "perturb_frequency": PerturbFrequency = ReadFloat(field, value); break;
                case "perturb_octaves": PerturbOctaves = ReadInt(field, value); break;
                case "perturb_lacunarity": PerturbLacunarity = ReadFloat(field, value); break;
                case "perturb_gain": PerturbGain = ReadFloat(field, value); break;
                case "perturb_normalise_length": PerturbNormaliseLength = ReadFloat(field, value); break;
                case "cellular_lookup_type": CellularLookupType = ReadEnum<NoiseType>(field, value, EnumNames.TryFromName); break;
                case "cellular_lookup_frequency": CellularLookupFrequency = ReadFloat(field, value); break;
                case "slope_damping": SlopeDamping = ReadFloat(field, value); break;
                default: throw new NoiseParamsException(ParamsErrorKind.Invalid, null, $"unknown NoiseParams field(s): {field}");
            }
        }

        private delegate bool TryName<T>(string name, out T value);

        private static T ReadEnum<T>(string field, object? value, TryName<T> fromName)
            where T : struct, Enum
        {
            if (value is string name && fromName(name, out T member))
            {
                return member;
            }
            throw Invalid(field, $"{Show(value)} is not a {typeof(T).Name} member name");
        }

        private static long ReadInt(string field, object? value) => value switch
        {
            long l => l,
            int i => i,
            double _ or float _ => throw Invalid(field, $"{Show(value)} is not an integer"),
            _ => throw Invalid(field, $"{Show(value)} is not a number"),
        };

        private static double ReadFloat(string field, object? value) => value switch
        {
            long l => l,
            int i => i,
            double d => d,
            float f => f,
            _ => throw Invalid(field, $"{Show(value)} is not a number"),
        };

        private static void Member<T>(T value, string field)
            where T : struct, Enum
        {
            if (!Enum.IsDefined(typeof(T), value))
            {
                throw Invalid(field, $"{Convert.ToInt64(value, CultureInfo.InvariantCulture)} is not a {typeof(T).Name} value");
            }
        }

        /// <remarks>params.py: slope_damped_refusal</remarks>
        private static void SlopeDampedRefusal(NoiseType noise, DomainWarpType warp, PerturbType perturb)
        {
            if (noise == NoiseType.WhiteNoise)
            {
                throw Invalid("noise_type", "the slope-damped fractal cannot take white noise, and never will: white noise has no derivative");
            }
            if (warp != DomainWarpType.None)
            {
                throw Unsupported("domain_warp", $"the slope-damped fractal under a domain warp comes in stage 3 of {DerivativesDesign}");
            }
            if (perturb != PerturbType.None)
            {
                throw Unsupported("perturb", $"the slope-damped fractal under a perturb comes in stage 3 of {DerivativesDesign}");
            }
            if (noise == NoiseType.Cellular)
            {
                throw Unsupported("noise_type", $"the slope-damped fractal over cellular noise comes in stage 4 of {DerivativesDesign}");
            }
        }

        private static NoiseParamsException Invalid(string field, string reason) =>
            new NoiseParamsException(ParamsErrorKind.Invalid, field, $"{field}: {reason}");

        private static NoiseParamsException Unsupported(string field, string reason) =>
            new NoiseParamsException(ParamsErrorKind.Unsupported, field, $"{field}: {reason}");

        /// <summary>A value as a message shows it, numbers in the invariant culture.</summary>
        private static string Show(object? value) => value switch
        {
            null => "null",
            string s => $"\"{s}\"",
            bool b => b ? "true" : "false",
            double d => d.ToString("R", CultureInfo.InvariantCulture),
            float f => f.ToString("R", CultureInfo.InvariantCulture),
            IFormattable n => n.ToString(null, CultureInfo.InvariantCulture),
            _ => $"a {value.GetType().Name}",
        };

        /// <summary>Every field in the schema's <c>x-field-order</c>: a <c>long</c>, a <c>double</c>, or an enum's
        /// schema name, the manifest's form.</summary>
        /// <remarks>params.py: NoiseParams.to_dict</remarks>
        internal IReadOnlyList<KeyValuePair<string, object>> ToFields()
        {
            object[] values =
            {
                Seed, Frequency, NoiseType.Name(), FractalType.Name(), Octaves, Lacunarity, Gain, WeightedStrength,
                PingPongStrength, Rotation3D.Name(), CellularDistance.Name(), CellularReturn.Name(), CellularJitter,
                DomainWarp.Name(), DomainWarpAmp, Perturb.Name(), PerturbAmp, PerturbFrequency, PerturbOctaves,
                PerturbLacunarity, PerturbGain, PerturbNormaliseLength, CellularLookupType.Name(),
                CellularLookupFrequency, SlopeDamping,
            };
            var fields = new List<KeyValuePair<string, object>>(values.Length);
            for (int i = 0; i < values.Length; i++)
            {
                fields.Add(new KeyValuePair<string, object>(FieldOrder[i], values[i]));
            }
            return fields;
        }

        /// <summary>The reference's <c>mFractalBounding</c>: normalises an octave sum back to about [-1, 1].</summary>
        /// <remarks>params.py: fractal_bounding</remarks>
        internal double FractalBounding()
        {
            double gain = Math.Abs(Gain);
            double amp = gain;
            double ampFractal = 1.0;
            for (long i = 1; i < Octaves; i++)
            {
                ampFractal += amp;
                amp *= gain;
            }
            return 1.0 / ampFractal;
        }

        /// <summary>The noise's 3D transform, the reference's <c>UpdateTransformType3D</c>. Not <c>Transform3D()</c>,
        /// which would hide the enum's name inside this class (CS0119).</summary>
        /// <remarks>params.py: transform_3d</remarks>
        internal Transform3D NoiseTransform3D()
        {
            if (Rotation3D == Rotation3D.ImproveXYPlanes)
            {
                return Transform3D.ImproveXYPlanes;
            }
            if (Rotation3D == Rotation3D.ImproveXZPlanes)
            {
                return Transform3D.ImproveXZPlanes;
            }
            return NoiseType == NoiseType.OpenSimplex2 || NoiseType == NoiseType.OpenSimplex2S
                ? Transform3D.DefaultOpenSimplex2
                : Transform3D.None;
        }

        /// <summary>The warp's 3D transform, the reference's <c>UpdateWarpTransformType3D</c>: the rotation if set,
        /// else by warp type.</summary>
        /// <remarks>params.py: warp_transform_3d</remarks>
        internal Transform3D WarpTransform3D()
        {
            if (Rotation3D == Rotation3D.ImproveXYPlanes)
            {
                return Transform3D.ImproveXYPlanes;
            }
            if (Rotation3D == Rotation3D.ImproveXZPlanes)
            {
                return Transform3D.ImproveXZPlanes;
            }
            return DomainWarp == DomainWarpType.OpenSimplex2 || DomainWarp == DomainWarpType.OpenSimplex2Reduced
                ? Transform3D.DefaultOpenSimplex2
                : Transform3D.None;
        }

        /// <summary>What the noise itself accumulates: the domain-warp fractals leave it one octave.</summary>
        /// <remarks>params.py: noise_fractal_type</remarks>
        internal FractalType NoiseFractalType() =>
            FractalType == FractalType.DomainWarpProgressive || FractalType == FractalType.DomainWarpIndependent
                ? FractalType.None
                : FractalType;

        /// <summary>How the warp applies its octaves: 0 single, 1 progressive, 2 independent.</summary>
        /// <remarks>params.py: warp_fractal</remarks>
        internal long WarpFractal() => FractalType switch
        {
            FractalType.DomainWarpProgressive => 1,
            FractalType.DomainWarpIndependent => 2,
            _ => 0,
        };

        /// <summary>The 28 scalars every kernel takes, in Python's order, each a <c>long</c> or a <c>double</c>, enums
        /// as their values; <c>fractal_type</c> is the noise's, and the warp's amplitude is scaled by the bounding.</summary>
        /// <remarks>params.py: kernel_args</remarks>
        internal IReadOnlyList<object> KernelArgs()
        {
            double bounding = FractalBounding();
            return new object[]
            {
                Seed, Frequency, (long)NoiseType, (long)NoiseFractalType(), Octaves, Lacunarity, Gain, WeightedStrength,
                PingPongStrength, bounding, (long)CellularDistance, (long)CellularReturn, CellularJitter,
                (long)NoiseTransform3D(), (long)DomainWarp, DomainWarpAmp * bounding, WarpFractal(),
                (long)WarpTransform3D(), (long)CellularLookupType, CellularLookupFrequency, (long)Perturb, PerturbAmp,
                PerturbFrequency, PerturbOctaves, PerturbLacunarity, PerturbGain, PerturbNormaliseLength, SlopeDamping,
            };
        }
    }
}
