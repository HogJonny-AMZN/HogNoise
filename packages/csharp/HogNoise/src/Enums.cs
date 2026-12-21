// The record's eight enums, each member's value the schema's x-values, and their schema names (the spec's S1).
using System;
using System.Collections.Generic;

namespace HogNoise
{
    /// <summary>The base noise function. Values match <c>FastNoiseLite::NoiseType</c>, then FastNoiseSIMD's two.</summary>
    public enum NoiseType
    {
        /// <summary>OpenSimplex2, the default.</summary>
        OpenSimplex2 = 0,

        /// <summary>OpenSimplex2S, the smoother variant.</summary>
        OpenSimplex2S = 1,

        /// <summary>Cellular (Worley) noise.</summary>
        Cellular = 2,

        /// <summary>Perlin noise.</summary>
        Perlin = 3,

        /// <summary>Value noise with cubic interpolation.</summary>
        ValueCubic = 4,

        /// <summary>Value noise.</summary>
        Value = 5,

        /// <summary>FastNoiseSIMD's white noise.</summary>
        WhiteNoise = 6,

        /// <summary>FastNoiseSIMD's Simplex, with its hash.</summary>
        SimplexClassic = 7,
    }

    /// <summary>How octaves are accumulated. Values match <c>FastNoiseLite::FractalType</c>, then the additions.</summary>
    public enum FractalType
    {
        /// <summary>One sample, no octaves.</summary>
        None = 0,

        /// <summary>Fractal Brownian motion.</summary>
        Fbm = 1,

        /// <summary>Ridged.</summary>
        Ridged = 2,

        /// <summary>Ping-pong.</summary>
        PingPong = 3,

        /// <summary>The domain warp's octaves, progressive; the noise samples once.</summary>
        DomainWarpProgressive = 4,

        /// <summary>The domain warp's octaves, independent; the noise samples once.</summary>
        DomainWarpIndependent = 5,

        /// <summary>FastNoiseSIMD's billow.</summary>
        Billow = 6,

        /// <summary>FastNoiseSIMD's RigidMulti.</summary>
        RigidMulti = 7,

        /// <summary>HogNoise's slope-damped FBm.</summary>
        SlopeDamped = 8,
    }

    /// <summary>The 3D rotation. Values match <c>FastNoiseLite::RotationType3D</c>.</summary>
    public enum Rotation3D
    {
        /// <summary>None: the noise type picks its default.</summary>
        None = 0,

        /// <summary>Improve the XY planes.</summary>
        ImproveXYPlanes = 1,

        /// <summary>Improve the XZ planes.</summary>
        ImproveXZPlanes = 2,
    }

    /// <summary>The domain warp. <c>None</c> is off; the others are <c>FastNoiseLite::DomainWarpType</c> plus one.</summary>
    public enum DomainWarpType
    {
        /// <summary>Off.</summary>
        None = 0,

        /// <summary>OpenSimplex2.</summary>
        OpenSimplex2 = 1,

        /// <summary>OpenSimplex2, reduced.</summary>
        OpenSimplex2Reduced = 2,

        /// <summary>The basic grid.</summary>
        BasicGrid = 3,
    }

    /// <summary>FastNoiseSIMD's gradient perturb. Values match <c>FastNoiseSIMD::PerturbType</c>.</summary>
    public enum PerturbType
    {
        /// <summary>Off.</summary>
        None = 0,

        /// <summary>Gradient.</summary>
        Gradient = 1,

        /// <summary>Gradient, fractal.</summary>
        GradientFractal = 2,

        /// <summary>Normalise.</summary>
        Normalise = 3,

        /// <summary>Gradient, then normalise.</summary>
        GradientNormalise = 4,

        /// <summary>Gradient fractal, then normalise.</summary>
        GradientFractalNormalise = 5,
    }

    /// <summary>The cellular distance. Values match <c>FastNoiseLite::CellularDistanceFunction</c>, then one.</summary>
    public enum CellularDistance
    {
        /// <summary>Euclidean.</summary>
        Euclidean = 0,

        /// <summary>Euclidean, squared: the default.</summary>
        EuclideanSq = 1,

        /// <summary>Manhattan.</summary>
        Manhattan = 2,

        /// <summary>Hybrid.</summary>
        Hybrid = 3,

        /// <summary>FastNoiseSIMD's natural.</summary>
        Natural = 4,
    }

    /// <summary>What a cellular sample returns. Values match <c>FastNoiseLite::CellularReturnType</c>, then two.</summary>
    public enum CellularReturn
    {
        /// <summary>The cell's value.</summary>
        CellValue = 0,

        /// <summary>The distance: the default.</summary>
        Distance = 1,

        /// <summary>The second distance.</summary>
        Distance2 = 2,

        /// <summary>The two distances added.</summary>
        Distance2Add = 3,

        /// <summary>The two distances subtracted.</summary>
        Distance2Sub = 4,

        /// <summary>The two distances multiplied.</summary>
        Distance2Mul = 5,

        /// <summary>The two distances divided.</summary>
        Distance2Div = 6,

        /// <summary>FastNoiseSIMD's lookup noise at the nearest cell point.</summary>
        NoiseLookup = 7,

        /// <summary>FastNoiseSIMD's cave: the lesser of two Distance2Div fields.</summary>
        Distance2Cave = 8,
    }

    /// <summary>The resolved 3D transform, derived from the rotation and the noise type as the reference does.</summary>
    public enum Transform3D
    {
        /// <summary>None.</summary>
        None = 0,

        /// <summary>Improve the XY planes.</summary>
        ImproveXYPlanes = 1,

        /// <summary>Improve the XZ planes.</summary>
        ImproveXZPlanes = 2,

        /// <summary>OpenSimplex2's default.</summary>
        DefaultOpenSimplex2 = 3,
    }

    /// <summary>Why a record was refused.</summary>
    public enum ParamsErrorKind
    {
        /// <summary>A value the record never takes.</summary>
        Invalid = 0,

        /// <summary>A combination not built yet, or not ported to C# yet.</summary>
        Unsupported = 1,
    }

    /// <summary>The schema's names of the enums' members (<c>"OPEN_SIMPLEX2"</c>), and its aliases, which ignore case.
    /// The manifest's form is read and written only through these (csharp.md, <i>Names and layout</i>).</summary>
    public static class EnumNames
    {
        // Each enum's schema names in value order: every enum's values run from 0 without a gap
        private static readonly string[] NoiseTypes =
        {
            "OPEN_SIMPLEX2", "OPEN_SIMPLEX2S", "CELLULAR", "PERLIN", "VALUE_CUBIC", "VALUE", "WHITE_NOISE", "SIMPLEX_CLASSIC",
        };

        private static readonly string[] FractalTypes =
        {
            "NONE", "FBM", "RIDGED", "PING_PONG", "DOMAIN_WARP_PROGRESSIVE", "DOMAIN_WARP_INDEPENDENT", "BILLOW",
            "RIGID_MULTI", "SLOPE_DAMPED",
        };

        private static readonly string[] Rotations = { "NONE", "IMPROVE_XY_PLANES", "IMPROVE_XZ_PLANES" };

        private static readonly string[] DomainWarpTypes = { "NONE", "OPEN_SIMPLEX2", "OPEN_SIMPLEX2_REDUCED", "BASIC_GRID" };

        private static readonly string[] PerturbTypes =
        {
            "NONE", "GRADIENT", "GRADIENT_FRACTAL", "NORMALISE", "GRADIENT_NORMALISE", "GRADIENT_FRACTAL_NORMALISE",
        };

        private static readonly string[] CellularDistances = { "EUCLIDEAN", "EUCLIDEAN_SQ", "MANHATTAN", "HYBRID", "NATURAL" };

        private static readonly string[] CellularReturns =
        {
            "CELL_VALUE", "DISTANCE", "DISTANCE2", "DISTANCE2_ADD", "DISTANCE2_SUB", "DISTANCE2_MUL", "DISTANCE2_DIV",
            "NOISE_LOOKUP", "DISTANCE2_CAVE",
        };

        private static readonly string[] Transforms = { "NONE", "IMPROVE_XY_PLANES", "IMPROVE_XZ_PLANES", "DEFAULT_OPEN_SIMPLEX2" };

        // The schema's x-aliases, lowercase, to the member's schema name
        private static readonly Dictionary<string, string> NoiseTypeAliases = Aliases(
            "simplex", "OPEN_SIMPLEX2", "opensimplex2", "OPEN_SIMPLEX2", "simplex_smooth", "OPEN_SIMPLEX2S",
            "opensimplex2s", "OPEN_SIMPLEX2S", "perlin", "PERLIN", "value", "VALUE", "cubic", "VALUE_CUBIC",
            "value_cubic", "VALUE_CUBIC", "cellular", "CELLULAR", "whitenoise", "WHITE_NOISE", "white_noise", "WHITE_NOISE",
            "simplex_classic", "SIMPLEX_CLASSIC", "classic_simplex", "SIMPLEX_CLASSIC", "fns_simplex", "SIMPLEX_CLASSIC");

        private static readonly Dictionary<string, string> FractalTypeAliases = Aliases(
            "none", "NONE", "fbm", "FBM", "ridged", "RIDGED", "rigidmulti", "RIGID_MULTI", "rigid_multi", "RIGID_MULTI",
            "pingpong", "PING_PONG", "ping_pong", "PING_PONG", "billow", "BILLOW",
            "domain_warp_progressive", "DOMAIN_WARP_PROGRESSIVE", "domain_warp_independent", "DOMAIN_WARP_INDEPENDENT",
            "slope_damped", "SLOPE_DAMPED", "slopedamped", "SLOPE_DAMPED");

        private static readonly Dictionary<string, string> DomainWarpTypeAliases = Aliases(
            "none", "NONE", "off", "NONE", "opensimplex2", "OPEN_SIMPLEX2", "simplex", "OPEN_SIMPLEX2",
            "opensimplex2reduced", "OPEN_SIMPLEX2_REDUCED", "opensimplex2_reduced", "OPEN_SIMPLEX2_REDUCED",
            "simplex_reduced", "OPEN_SIMPLEX2_REDUCED", "basicgrid", "BASIC_GRID", "basic_grid", "BASIC_GRID");

        private static readonly Dictionary<string, string> PerturbTypeAliases = Aliases(
            "none", "NONE", "off", "NONE", "gradient", "GRADIENT", "gradientfractal", "GRADIENT_FRACTAL",
            "gradient_fractal", "GRADIENT_FRACTAL", "normalise", "NORMALISE", "normalize", "NORMALISE",
            "gradient_normalise", "GRADIENT_NORMALISE", "gradientfractal_normalise", "GRADIENT_FRACTAL_NORMALISE",
            "gradient_fractal_normalise", "GRADIENT_FRACTAL_NORMALISE");

        private static readonly Dictionary<string, string> CellularDistanceAliases = Aliases(
            "euclidean", "EUCLIDEAN", "euclideansq", "EUCLIDEAN_SQ", "euclidean_sq", "EUCLIDEAN_SQ",
            "manhattan", "MANHATTAN", "hybrid", "HYBRID", "natural", "NATURAL");

        private static readonly Dictionary<string, string> CellularReturnAliases = Aliases(
            "cellvalue", "CELL_VALUE", "cell_value", "CELL_VALUE", "distance", "DISTANCE", "distance2", "DISTANCE2",
            "distance2add", "DISTANCE2_ADD", "distance2sub", "DISTANCE2_SUB", "distance2mul", "DISTANCE2_MUL",
            "distance2div", "DISTANCE2_DIV", "noiselookup", "NOISE_LOOKUP", "noise_lookup", "NOISE_LOOKUP",
            "distance2cave", "DISTANCE2_CAVE");

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this NoiseType value) => NameOf(NoiseTypes, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this FractalType value) => NameOf(FractalTypes, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this Rotation3D value) => NameOf(Rotations, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this DomainWarpType value) => NameOf(DomainWarpTypes, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this PerturbType value) => NameOf(PerturbTypes, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this CellularDistance value) => NameOf(CellularDistances, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this CellularReturn value) => NameOf(CellularReturns, (int)value, value);

        /// <summary>The schema's name of <paramref name="value"/>.</summary>
        /// <exception cref="ArgumentOutOfRangeException">When the value is no member.</exception>
        public static string Name(this Transform3D value) => NameOf(Transforms, (int)value, value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out NoiseType value) => TryIndex(NoiseTypes, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out FractalType value) => TryIndex(FractalTypes, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out Rotation3D value) => TryIndex(Rotations, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out DomainWarpType value) => TryIndex(DomainWarpTypes, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out PerturbType value) => TryIndex(PerturbTypes, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out CellularDistance value) => TryIndex(CellularDistances, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out CellularReturn value) => TryIndex(CellularReturns, name, out value);

        /// <summary>The member the schema names <paramref name="name"/>, exactly (case counts).</summary>
        public static bool TryFromName(string name, out Transform3D value) => TryIndex(Transforms, name, out value);

        /// <summary>The member a caller-facing alias names (<c>"simplex"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out NoiseType value) => TryAlias(NoiseTypeAliases, NoiseTypes, alias, out value);

        /// <summary>The member a caller-facing alias names (<c>"fbm"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out FractalType value) => TryAlias(FractalTypeAliases, FractalTypes, alias, out value);

        /// <summary>The member a caller-facing alias names (<c>"basic_grid"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out DomainWarpType value) => TryAlias(DomainWarpTypeAliases, DomainWarpTypes, alias, out value);

        /// <summary>The member a caller-facing alias names (<c>"gradient"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out PerturbType value) => TryAlias(PerturbTypeAliases, PerturbTypes, alias, out value);

        /// <summary>The member a caller-facing alias names (<c>"euclidean"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out CellularDistance value) => TryAlias(CellularDistanceAliases, CellularDistances, alias, out value);

        /// <summary>The member a caller-facing alias names (<c>"distance2div"</c>), case ignored.</summary>
        public static bool TryFromAlias(string alias, out CellularReturn value) => TryAlias(CellularReturnAliases, CellularReturns, alias, out value);

        private static Dictionary<string, string> Aliases(params string[] pairs)
        {
            var map = new Dictionary<string, string>(StringComparer.Ordinal);
            for (int i = 0; i < pairs.Length; i += 2)
            {
                map.Add(pairs[i], pairs[i + 1]);
            }
            return map;
        }

        private static string NameOf<T>(string[] names, int index, T value)
            where T : struct, Enum
        {
            if (index < 0 || index >= names.Length)
            {
                throw new ArgumentOutOfRangeException(nameof(value), value, $"{typeof(T).Name}: {index} is no member");
            }
            return names[index];
        }

        private static bool TryIndex<T>(string[] names, string name, out T value)
            where T : struct, Enum
        {
            int index = Array.IndexOf(names, name);
            // every enum here is an int from 0 without a gap, so its index is its value
            value = (T)Enum.ToObject(typeof(T), index < 0 ? 0 : index);
            return index >= 0;
        }

        private static bool TryAlias<T>(Dictionary<string, string> aliases, string[] names, string alias, out T value)
            where T : struct, Enum
        {
            if (alias != null && aliases.TryGetValue(alias.ToLowerInvariant(), out string? name))
            {
                return TryIndex(names, name, out value);
            }
            value = default;
            return false;
        }
    }
}
