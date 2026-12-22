// The pending list (the spec's S8): each capability the library has not ported yet, by the names Capabilities.Of uses.
// A case refused for a name not here fails; an entry no case is refused for is stale and fails, so the list only
// shrinks, to empty at increment 3.
namespace HogNoise.Tests
{
    internal static class Pending
    {
        public static readonly string[] Entries =
        {
            "noise:CELLULAR",
            "noise:WHITE_NOISE",
            "noise:SIMPLEX_CLASSIC",
            "fractal:DOMAIN_WARP_PROGRESSIVE",
            "fractal:DOMAIN_WARP_INDEPENDENT",
            "fractal:BILLOW",
            "fractal:RIGID_MULTI",
            "fractal:SLOPE_DAMPED",
            "warp",
            "perturb",
            "output:warp",
            "output:gradient",
        };
    }
}
