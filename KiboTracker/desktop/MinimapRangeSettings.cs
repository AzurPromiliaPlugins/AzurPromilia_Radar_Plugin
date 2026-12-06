using System;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

internal sealed class MinimapRangeSettings
{
    public const int Minimum = 150;
    public const int Maximum = 500;

    private readonly string path;

    public MinimapRangeSettings(string path)
    {
        this.path = path;
    }

    public int Load()
    {
        try
        {
            // Earlier settings stored display and detection ranges in this order.
            return ParseRange(File.ReadAllText(path).Split(',')[0]);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        return Minimum;
    }

    public bool Save(int display)
    {
        var directory = Path.GetDirectoryName(path);
        var temporary = Path.Combine(directory, Path.GetRandomFileName());
        try
        {
            Directory.CreateDirectory(directory);
            File.WriteAllText(temporary, display.ToString(CultureInfo.InvariantCulture));
            return MoveFileEx(temporary, path, ReplaceExisting);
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

    private static int ParseRange(string value)
    {
        int meters;
        return Int32.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out meters)
            ? Math.Min(Maximum, Math.Max(Minimum, meters))
            : Minimum;
    }

    private const int ReplaceExisting = 1;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool MoveFileEx(string source, string destination, int flags);
}
