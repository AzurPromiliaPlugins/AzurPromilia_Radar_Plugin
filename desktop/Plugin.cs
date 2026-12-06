using System.Drawing;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Azur Promilia Radar")]
[assembly: AssemblyProduct("Azur Promilia Radar")]

namespace AzurPacketPlugin
{
    public static class Entry
    {
        public static string Describe()
        {
            return PluginManifest.Describe(Assembly.GetExecutingAssembly(), "radar_plugin", true);
        }

        public static void Run(bool live)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("plugin.ico"))
            using (var icon = new Icon(stream))
            using (var window = new MinimapWindow { Icon = icon, Text = "Azur Promilia Radar" })
                Application.Run(window);
        }
    }
}
