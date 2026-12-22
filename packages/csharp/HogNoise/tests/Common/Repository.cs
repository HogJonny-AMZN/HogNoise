// The repository's root, found from the test assembly's folder, so the tests read vectors/ and spec/ (the spec's S6).
using System;
using System.IO;

namespace HogNoise.Tests.Common
{
    /// <summary>Finds the repository's root.</summary>
    internal static class Repository
    {
        /// <summary>The marker files of the root: the first folder up from the tests holding both is the root.</summary>
        internal static readonly string[] Markers = { "global.json", Path.Combine("vectors", "manifest.json") };

        /// <summary>The first folder up from <paramref name="start"/> holding every marker.</summary>
        /// <exception cref="DirectoryNotFoundException">When no folder up from it holds both.</exception>
        internal static string Find(string start)
        {
            for (var folder = new DirectoryInfo(start); folder != null; folder = folder.Parent)
            {
                if (Array.TrueForAll(Markers, m => File.Exists(Path.Combine(folder.FullName, m))))
                {
                    return folder.FullName;
                }
            }
            throw new DirectoryNotFoundException(
                $"the repository's root: no folder up from {start} holds both {string.Join(" and ", Markers)}");
        }

        /// <summary>The repository's root, from the test assembly's folder.</summary>
        internal static string Root => Find(AppContext.BaseDirectory);
    }
}
