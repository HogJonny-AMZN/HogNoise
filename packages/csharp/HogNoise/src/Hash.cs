// The reference's 32-bit integer emulation, hashes and interpolation helpers (scalar.py's first section).
//
// Integers are long and reduced with Wrap32 at the places scalar.py reduces them; every step that may wrap is written
// inside unchecked, since Debug builds check overflow. Floats are double, in scalar.py's order of operations.
namespace HogNoise
{
    /// <summary>The 32-bit integer emulation and the helpers every noise uses.</summary>
    internal static class Hash
    {
        /// <summary>Reduce a <c>long</c> to the <c>int</c> the reference would hold, two's complement.</summary>
        /// <remarks>scalar.py: _wrap32</remarks>
        internal static long Wrap32(long v) => unchecked((int)v);
    }
}
