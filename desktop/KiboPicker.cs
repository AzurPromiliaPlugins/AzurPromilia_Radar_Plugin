using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Windows.Forms;

internal sealed class KiboPicker : Form
{
    private static readonly string[] Elements =
        { "Neutral", "Fire", "Wind", "Earth", "Wood", "Ice", "Water", "Lightning", "Light", "Dark" };

    private readonly TextBox search;
    private readonly ComboBox element;
    private readonly ListView results;
    private readonly Label selectedCount;
    private bool populating;

    public HashSet<uint> SelectedSpecies { get; private set; }

    public KiboPicker(IEnumerable<uint> selected)
    {
        SelectedSpecies = new HashSet<uint>(selected);

        Text = LocalText.Text("Track Kibos");
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        ClientSize = new Size(520, 490);
        MinimumSize = new Size(350, 360);
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 10F);

        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4, Padding = new Padding(12),
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60F));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40F));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Controls.Add(layout);

        var nameLabel = LocalText.Text("Search by name");
        var elementLabel = LocalText.Text("Element");
        layout.Controls.Add(new Label { AutoSize = true, Text = nameLabel, Anchor = AnchorStyles.Left }, 0, 0);
        layout.Controls.Add(new Label { AutoSize = true, Text = elementLabel, Anchor = AnchorStyles.Left }, 1, 0);
        search = new TextBox { AccessibleName = nameLabel, Dock = DockStyle.Fill };
        element = new ComboBox { AccessibleName = elementLabel, Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList };
        element.Items.Add(LocalText.Text("All elements"));
        element.Items.AddRange(Elements.Select(LocalText.Text).ToArray());
        element.SelectedIndex = 0;
        layout.Controls.Add(search, 0, 1);
        layout.Controls.Add(element, 1, 1);

        results = new ListView
        {
            AccessibleName = LocalText.Text("Kibo species"), Dock = DockStyle.Fill, View = View.Details,
            CheckBoxes = true, FullRowSelect = true, MultiSelect = false, HideSelection = false,
            HeaderStyle = ColumnHeaderStyle.Nonclickable,
        };
        results.Columns.Add(LocalText.Text("Name"), 220);
        results.Columns.Add(elementLabel, 140);
        results.ListViewItemSorter = Comparer<ListViewItem>.Create(CompareResults);
        results.ClientSizeChanged += delegate { ResizeResultColumns(); };
        layout.Controls.Add(results, 0, 2);
        layout.SetColumnSpan(results, 2);

        selectedCount = new Label { AutoSize = true, Anchor = AnchorStyles.Left };
        layout.Controls.Add(selectedCount, 0, 3);
        var buttons = new FlowLayoutPanel { AutoSize = true, Anchor = AnchorStyles.Right, WrapContents = false };
        var apply = new Button { AutoSize = true, Text = LocalText.Text("Apply"), DialogResult = DialogResult.OK };
        var cancel = new Button { AutoSize = true, Text = LocalText.Text("Cancel"), DialogResult = DialogResult.Cancel };
        buttons.Controls.Add(apply);
        buttons.Controls.Add(cancel);
        layout.Controls.Add(buttons, 1, 3);
        AcceptButton = apply;
        CancelButton = cancel;
        ActiveControl = search;

        search.TextChanged += delegate { RefreshResults(); };
        element.SelectedIndexChanged += delegate { RefreshResults(); };
        results.ItemCheck += ChangeSelection;
        RefreshResults();
    }

    private void RefreshResults()
    {
        var query = search.Text.Trim();
        var selectedElement = element.SelectedIndex - 1;
        populating = true;
        results.BeginUpdate();
        try
        {
            results.Items.Clear();
            foreach (var kibo in KiboSpecies.All)
            {
                if (selectedElement >= 0 && !kibo.Elements.Contains(selectedElement)) continue;
                if (query.Length != 0 && !kibo.Names.Values.Any(name => MatchesName(name, query))) continue;
                var row = new ListViewItem(kibo.Name) { Tag = kibo.Id, Checked = SelectedSpecies.Contains(kibo.Id) };
                row.SubItems.Add(String.Join(" / ", kibo.Elements.Select(value => LocalText.Text(Elements[value]))));
                results.Items.Add(row);
            }
        }
        finally
        {
            results.EndUpdate();
            populating = false;
        }
        ResizeResultColumns();
        UpdateSelectedCount();
    }

    private static bool MatchesName(string name, string query)
    {
        const CompareOptions options = CompareOptions.IgnoreCase | CompareOptions.IgnoreNonSpace |
                                       CompareOptions.IgnoreKanaType | CompareOptions.IgnoreWidth;
        return CultureInfo.CurrentCulture.CompareInfo.IndexOf(name, query, options) >= 0;
    }

    private void ResizeResultColumns()
    {
        var width = Math.Max(0, results.ClientSize.Width - SystemInformation.VerticalScrollBarWidth);
        results.Columns[0].Width = width * 3 / 5;
        results.Columns[1].Width = width - results.Columns[0].Width;
    }

    private void ChangeSelection(object sender, ItemCheckEventArgs args)
    {
        if (populating) return;
        var id = (uint)results.Items[args.Index].Tag;
        if (args.NewValue == CheckState.Checked) SelectedSpecies.Add(id);
        else SelectedSpecies.Remove(id);
        UpdateSelectedCount();
        // Finish the native checkbox update before moving the row.
        results.BeginInvoke((MethodInvoker)results.Sort);
    }

    private int CompareResults(ListViewItem left, ListViewItem right)
    {
        var leftId = (uint)left.Tag;
        var rightId = (uint)right.Tag;
        var selectionOrder = SelectedSpecies.Contains(rightId).CompareTo(SelectedSpecies.Contains(leftId));
        if (selectionOrder != 0) return selectionOrder;
        var nameOrder = StringComparer.CurrentCultureIgnoreCase.Compare(left.Text, right.Text);
        return nameOrder != 0 ? nameOrder : leftId.CompareTo(rightId);
    }

    private void UpdateSelectedCount()
    {
        selectedCount.Text = LocalText.Format("{0} selected", SelectedSpecies.Count);
    }
}

[DataContract]
internal sealed class KiboSpecies
{
    public static readonly KiboSpecies[] All = ReadCatalog();

    [DataMember(Name = "id")] public uint Id { get; set; }
    [DataMember(Name = "names")] public Dictionary<string, string> Names { get; set; }
    [DataMember(Name = "elements")] public int[] Elements { get; set; }

    public string Name
    {
        get
        {
            string localized;
            return Names.TryGetValue(LocalText.Language, out localized) ? localized : Names["zh-CN"];
        }
    }

    private static KiboSpecies[] ReadCatalog()
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("kibo-catalog.json"))
        {
            var serializer = new DataContractJsonSerializer(typeof(KiboCatalog),
                new DataContractJsonSerializerSettings { UseSimpleDictionaryFormat = true });
            return ((KiboCatalog)serializer.ReadObject(stream)).Species;
        }
    }

    [DataContract]
    private sealed class KiboCatalog
    {
        [DataMember(Name = "species")] public KiboSpecies[] Species { get; set; }
    }
}
