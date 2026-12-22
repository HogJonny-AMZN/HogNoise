// The pending list (the spec's S8): each capability the library has not ported yet, by the names Capabilities.Of uses.
// A case refused for a name not here fails; an entry no case is refused for is stale and fails, so the list only
// shrinks, to empty at increment 3.
namespace HogNoise.Tests
{
    internal static class Pending
    {
        public static readonly string[] Entries =
        {
            "fractal:SLOPE_DAMPED",
            "perturb",
            "output:gradient",
        };
    }
}
