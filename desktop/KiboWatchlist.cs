using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;

internal sealed class KiboWatchlist
{
    private readonly string path;

    public KiboWatchlist(string path)
    {
        this.path = path;
    }

    public HashSet<uint> Load()
    {
        var selected = new HashSet<uint>();
        try
        {
            foreach (var line in File.ReadAllLines(path))
            {
                uint id;
                if (UInt32.TryParse(line, NumberStyles.None, CultureInfo.InvariantCulture, out id))
                    selected.Add(id);
            }
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        return selected;
    }

    public bool Save(IEnumerable<uint> selected)
    {
        var directory = Path.GetDirectoryName(path);
        var temporary = Path.Combine(directory, Path.GetRandomFileName());
        try
        {
            Directory.CreateDirectory(directory);
            File.WriteAllLines(temporary, selected.OrderBy(id => id).Select(id => id.ToString(CultureInfo.InvariantCulture)));
            if (File.Exists(path)) File.Replace(temporary, path, null);
            else File.Move(temporary, path);
            return true;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
        finally
        {
            try { File.Delete(temporary); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
