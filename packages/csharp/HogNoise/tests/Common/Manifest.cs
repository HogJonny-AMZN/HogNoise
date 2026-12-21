// The readers of the repository's records: the port spec under spec/, each file checked against its manifest's sha256
// before it is read (the spec's *The proof*).
using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;

namespace HogNoise.Tests.Common
{
    /// <summary>The port spec under <c>spec/</c>: its manifest, and its files read only after their sha256 is checked.</summary>
    internal static class PortSpec
    {
        /// <summary>The <c>spec/</c> folder.</summary>
        internal static string Folder => Path.Combine(Repository.Root, "spec");

        /// <summary>The parsed <c>spec/manifest.json</c>.</summary>
        internal static JsonElement Manifest()
        {
            using var doc = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(Folder, "manifest.json")));
            return doc.RootElement.Clone();
        }

        /// <summary>The bytes of <paramref name="relative"/> under <c>spec/</c>, after their sha256 is the manifest's.</summary>
        /// <exception cref="InvalidDataException">When the manifest has no digest for it, or the digest differs.</exception>
        internal static byte[] Verified(string relative)
        {
            JsonElement files = Manifest().GetProperty("files");
            if (!files.TryGetProperty(relative, out JsonElement digest))
            {
                throw new InvalidDataException($"spec/{relative}: spec/manifest.json lists no sha256 for it");
            }
            byte[] data = File.ReadAllBytes(Path.Combine(Folder, relative));
            string found = Sha256(data);
            if (!string.Equals(found, digest.GetString(), StringComparison.Ordinal))
            {
                throw new InvalidDataException($"spec/{relative}: sha256 {found} is not spec/manifest.json's {digest.GetString()}");
            }
            return data;
        }

        /// <summary>The lowercase hex sha256 of <paramref name="data"/>.</summary>
        internal static string Sha256(byte[] data)
        {
            byte[] hash = SHA256.HashData(data);
            return Convert.ToHexString(hash).ToLowerInvariant();
        }

        /// <summary>Each value of a little-endian float32 file, as its bit pattern.</summary>
        internal static IReadOnlyList<uint> Bits(byte[] data)
        {
            var bits = new uint[data.Length / 4];
            for (int i = 0; i < bits.Length; i++)
            {
                bits[i] = BitConverter.ToUInt32(data, 4 * i);
            }
            return bits;
        }
    }
}
