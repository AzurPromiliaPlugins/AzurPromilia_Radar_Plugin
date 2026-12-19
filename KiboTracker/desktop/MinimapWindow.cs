using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal sealed class MinimapWindow : Form
{
    private const double UnitsPerMeter = 100;
    private const double ElevationThreshold = 10 * UnitsPerMeter;
    private const int WmNcHitTest = 0x0084;
    private const int WmNcLeftButtonDown = 0x00A1;

    private enum HitTest
    {
        Client = 1, Caption = 2, Left = 10, Right = 11, Top = 12, TopLeft = 13, TopRight = 14,
        Bottom = 15, BottomLeft = 16, BottomRight = 17,
    }

    private static readonly Color Background = Color.FromArgb(17, 25, 35);
    private static readonly Color Surface = Color.FromArgb(23, 34, 47);
    private static readonly Color Ink = Color.FromArgb(232, 241, 250);
    private static readonly Color Muted = Color.FromArgb(160, 180, 199);
    private static readonly Color GridColor = Color.FromArgb(52, 72, 94);
    private static readonly Color PlayerColor = Color.FromArgb(123, 230, 207);
    private static readonly Color KiboColor = Color.FromArgb(255, 192, 112);
    private static readonly Color SpecialKiboRow = Color.FromArgb(63, 46, 33);
    private static readonly Color TrackedKiboColor = Color.FromArgb(137, 213, 246);
    private static readonly Color KiboEggColor = Color.FromArgb(161, 224, 124);
    private static readonly Color RareColor = Color.FromArgb(203, 147, 255);
    private static readonly Color HigherEggColor = Color.FromArgb(255, 215, 64);
    private static readonly Color PointOfInterestColor = Color.FromArgb(133, 187, 255);
    private static readonly Color DailyCofferColor = Color.FromArgb(198, 153, 255);
    private static readonly Color BookColor = Color.FromArgb(255, 155, 193);
    private static readonly Color HiddenLegendColor = Color.FromArgb(151, 154, 160);

    private readonly Label heading;
    private readonly Label collectibleCounts;
    private readonly Label watchlistSummary;
    private readonly Label watchlistCount;
    private readonly Label status;
    private readonly MinimapRangeSettings rangeSettings;
    private readonly KiboWatchlist watchlist;
    private readonly string positionPath;
    private readonly System.Windows.Forms.Timer positionTimer = new System.Windows.Forms.Timer { Interval = 250 };
    private readonly System.Windows.Forms.Timer refreshTimer = new System.Windows.Forms.Timer { Interval = 100 };
    private readonly TrackBar displayRange;
    private readonly MapCanvas canvas;
    private readonly DataGridView coordinates;
    private readonly List<MinimapCoordinate> rows = new List<MinimapCoordinate>();
    private Point savedPosition;
    private HashSet<uint> selectedKibos;
    private MinimapSnapshot pending;
    private MinimapSnapshot current;
    private bool showSpecialKibos = true;
    private bool showTrackedKibos = true;
    private bool showKiboEggs = true;
    private bool showPointsOfInterest = true;
    private bool showDailyCoffers = true;
    private bool showBooks = true;
    private bool rangeSettingsSaved = true;
    private int listHeight = 164;
    private int savedListHeight = 164;
    private bool watchlistSaved = true;
    private volatile bool inputClosed;

    public MinimapWindow(MinimapRangeSettings rangeSettings = null, KiboWatchlist watchlist = null)
        : this(rangeSettings, watchlist, null)
    {
    }

    internal MinimapWindow(MinimapRangeSettings rangeSettings, KiboWatchlist watchlist, string positionPath)
    {
        var settingsDirectory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData, Environment.SpecialFolderOption.DoNotVerify),
            "AzurPacketParser");
        this.rangeSettings = rangeSettings ?? new MinimapRangeSettings(Path.Combine(settingsDirectory, "puzzle-minimap-ranges.txt"));
        this.watchlist = watchlist ?? new KiboWatchlist(Path.Combine(settingsDirectory, "radar-kibo-watchlist.txt"));
        this.positionPath = positionPath ?? Path.Combine(settingsDirectory, "radar-window-position.txt");
        selectedKibos = this.watchlist.Load();
        var displayMeters = this.rangeSettings.Load();
        Text = "Radar";
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        MinimizeBox = false;
        ClientSize = new Size(540, 650);
        MinimumSize = new Size(460, 485);
        AutoScaleMode = AutoScaleMode.Dpi;
        Padding = new Padding(6);
        ResizeRedraw = true;
        BackColor = Background;
        ForeColor = Ink;
        Font = new Font("Segoe UI", 10F);

        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 5, Padding = new Padding(8)
        };
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Controls.Add(layout);

        var header = new TableLayoutPanel { Dock = DockStyle.Top, AutoSize = true, ColumnCount = 4, RowCount = 3 };
        header.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
        header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        header.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        header.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        header.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + 8));
        heading = new Label
        {
            Text = "Radar", Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, AutoEllipsis = true,
        };
        header.MouseDown += DragOverlay;
        heading.MouseDown += DragOverlay;
        var pin = new CheckBox { Text = LocalText.Text("Always on top"), AutoSize = true, Anchor = AnchorStyles.Right };
        pin.CheckedChanged += delegate { TopMost = pin.Checked; };
        header.Controls.Add(pin, 1, 0);
        var add = new Button
        {
            Text = LocalText.Text("Add"), AccessibleName = LocalText.Text("Track Kibos"),
            AutoSize = true, Anchor = AnchorStyles.Right, FlatStyle = FlatStyle.Flat,
            BackColor = Surface, ForeColor = Ink,
        };
        add.FlatAppearance.BorderColor = GridColor;
        add.Click += delegate { EditWatchlist(); };
        header.Controls.Add(add, 2, 0);
        header.Controls.Add(heading, 0, 0);
        var close = new Button
        {
            Text = "×", AccessibleName = LocalText.Text("Close Radar"), Anchor = AnchorStyles.Right,
            Size = new Size(26, 26), Margin = new Padding(3, 0, 0, 0), FlatStyle = FlatStyle.Flat,
            BackColor = Background, ForeColor = Muted,
        };
        close.FlatAppearance.BorderSize = 0;
        close.FlatAppearance.MouseOverBackColor = Surface;
        close.Click += delegate { Close(); };
        header.Controls.Add(close, 3, 0);
        collectibleCounts = new Label { AutoSize = true, Anchor = AnchorStyles.Left, Visible = false };
        header.Controls.Add(collectibleCounts, 0, 1);
        header.SetColumnSpan(collectibleCounts, 4);
        var watchlistRow = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, Margin = Padding.Empty, ColumnCount = 2, RowCount = 1,
        };
        watchlistRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
        watchlistRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        watchlistSummary = new Label
        {
            Dock = DockStyle.Fill, AutoEllipsis = true, TextAlign = ContentAlignment.MiddleLeft, UseMnemonic = false,
        };
        watchlistCount = new Label
        {
            AutoSize = true, Anchor = AnchorStyles.Right, ForeColor = TrackedKiboColor,
            Text = LocalText.Format("{0} detected", 0),
        };
        watchlistRow.Controls.Add(watchlistSummary, 0, 0);
        watchlistRow.Controls.Add(watchlistCount, 1, 0);
        header.Controls.Add(watchlistRow, 0, 2);
        header.SetColumnSpan(watchlistRow, 4);
        UpdateWatchlistSummary();
        layout.Controls.Add(header, 0, 0);

        var ranges = new TableLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, ColumnCount = 3, RowCount = 1 };
        ranges.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        ranges.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
        ranges.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        displayRange = AddRangeSlider(ranges, LocalText.Text("Display range"), displayMeters);
        layout.Controls.Add(ranges, 0, 1);

        canvas = new MapCanvas()
        {
            Dock = DockStyle.Fill, DisplayMeters = displayMeters
        };
        layout.Controls.Add(CreateLegend(), 0, 2);
        coordinates = CreateCoordinateGrid();
        coordinates.CellValueNeeded += ReadCoordinateCell;
        coordinates.CellFormatting += HighlightDetection;
        coordinates.CellToolTipTextNeeded += delegate(object sender, DataGridViewCellToolTipTextNeededEventArgs args)
        {
            if (args.ColumnIndex == 0 && args.RowIndex >= 0 && args.RowIndex < rows.Count)
                args.ToolTipText = MarkerLabel(rows[args.RowIndex]);
        };
        coordinates.SelectionChanged += delegate { SelectMarker(); };
        var split = new DetectionSplit
        {
            Orientation = Orientation.Horizontal, Dock = DockStyle.Fill, Margin = Padding.Empty,
            Size = new Size(500, 460), SplitterWidth = 10, SplitterDistance = 286,
            Panel1MinSize = 140, Panel2MinSize = 70, FixedPanel = FixedPanel.Panel2
        };
        split.Panel1.Controls.Add(canvas);
        split.Panel2.Controls.Add(coordinates);
        split.Paint += delegate(object sender, PaintEventArgs args)
        {
            var bar = split.SplitterRectangle;
            using (var grip = new Pen(Muted, 2F))
                args.Graphics.DrawLine(grip, bar.Width / 2 - 22, bar.Top + bar.Height / 2,
                    bar.Width / 2 + 22, bar.Top + bar.Height / 2);
        };
        layout.Controls.Add(split, 0, 3);
        status = new Label { Text = LocalText.Text("Waiting for parser feed"), AutoSize = true, ForeColor = Muted };
        layout.Controls.Add(status, 0, 4);
        EventHandler sizeStatus = delegate
        {
            status.MaximumSize = new Size(Math.Max(1, ClientSize.Width - Padding.Horizontal -
                layout.Padding.Horizontal - status.Margin.Horizontal), 0);
        };
        ClientSizeChanged += sizeStatus;
        sizeStatus(this, EventArgs.Empty);
        displayRange.ValueChanged += RangeChanged;

        RestorePosition();
        Load += delegate
        {
            split.SetListHeight(listHeight);
            split.SplitterMoved += delegate
            {
                if (Disposing || IsDisposed || split.AdjustingLayout) return;
                listHeight = split.Panel2.Height;
                split.PreferredListHeight = listHeight;
                positionTimer.Stop();
                positionTimer.Start();
            };
        };
        positionTimer.Tick += delegate { SavePosition(); };
        refreshTimer.Tick += delegate { RefreshFromFeed(); };
        ResizeEnd += delegate { SavePosition(); };
        Shown += delegate
        {
            savedPosition = Location;
            LocationChanged += delegate
            {
                if (Disposing || IsDisposed) return;
                positionTimer.Stop();
                if (WindowState == FormWindowState.Normal && Location != savedPosition) positionTimer.Start();
            };
            var reader = new Thread(ReadSnapshots) { IsBackground = true };
            reader.Start();
            refreshTimer.Start();
        };
    }

    protected override bool ShowWithoutActivation { get { return true; } }

    private sealed class DetectionSplit : SplitContainer
    {
        public bool AdjustingLayout { get; private set; }
        public int PreferredListHeight { get; set; }

        public void SetListHeight(int height)
        {
            PreferredListHeight = height;
            SplitterDistance = Math.Max(Panel1MinSize, ClientSize.Height - SplitterWidth - height);
        }

        protected override void OnResize(EventArgs args)
        {
            // Temporary space constraints must not overwrite the user's divider position.
            AdjustingLayout = true;
            try
            {
                base.OnResize(args);
                if (PreferredListHeight > 0) SetListHeight(PreferredListHeight);
            }
            finally { AdjustingLayout = false; }
        }
    }

    protected override void OnFormClosing(FormClosingEventArgs args)
    {
        base.OnFormClosing(args);
        if (!args.Cancel) SavePosition();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            positionTimer.Dispose();
            refreshTimer.Dispose();
        }
        base.Dispose(disposing);
    }

    private void RestorePosition()
    {
        try
        {
            var coordinates = File.ReadAllText(positionPath).Split(',');
            int x, y;
            if (coordinates.Length < 2 ||
                !Int32.TryParse(coordinates[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out x) ||
                !Int32.TryParse(coordinates[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out y)) return;

            int height;
            if (coordinates.Length == 3 &&
                Int32.TryParse(coordinates[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out height) &&
                height >= 70) savedListHeight = listHeight = height;
            var workArea = Screen.FromPoint(new Point(x, y)).WorkingArea;
            StartPosition = FormStartPosition.Manual;
            Location = new Point(
                Math.Max(workArea.Left, Math.Min(x, workArea.Right - Width)),
                Math.Max(workArea.Top, Math.Min(y, workArea.Bottom - Height)));
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private void SavePosition()
    {
        positionTimer.Stop();
        if (WindowState != FormWindowState.Normal || (Location == savedPosition && listHeight == savedListHeight)) return;

        var position = Location;
        var directory = Path.GetDirectoryName(positionPath);
        var temporary = Path.Combine(directory, Path.GetRandomFileName());
        try
        {
            Directory.CreateDirectory(directory);
            File.WriteAllText(temporary, String.Format(CultureInfo.InvariantCulture, "{0},{1},{2}", position.X, position.Y, listHeight));
            try { File.Move(temporary, positionPath); }
            catch (IOException)
            {
                if (!File.Exists(positionPath)) throw;
                File.Replace(temporary, positionPath, null);
            }
            savedPosition = position;
            savedListHeight = listHeight;
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        finally
        {
            try { File.Delete(temporary); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    protected override void OnPaint(PaintEventArgs args)
    {
        base.OnPaint(args);
        using (var border = new Pen(GridColor))
            args.Graphics.DrawRectangle(border, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);
    }

    protected override void WndProc(ref Message message)
    {
        base.WndProc(ref message);
        if (message.Msg != WmNcHitTest || message.Result.ToInt32() != (int)HitTest.Client) return;

        var packed = message.LParam.ToInt64();
        var point = PointToClient(new Point((short)(packed & 0xffff), (short)((packed >> 16) & 0xffff)));
        var left = point.X < Padding.Left;
        var right = point.X >= ClientSize.Width - Padding.Right;
        if (point.Y < Padding.Top)
            message.Result = new IntPtr((int)(left ? HitTest.TopLeft : right ? HitTest.TopRight : HitTest.Top));
        else if (point.Y >= ClientSize.Height - Padding.Bottom)
            message.Result = new IntPtr((int)(left ? HitTest.BottomLeft : right ? HitTest.BottomRight : HitTest.Bottom));
        else if (left || right)
            message.Result = new IntPtr((int)(left ? HitTest.Left : HitTest.Right));
    }

    private void DragOverlay(object sender, MouseEventArgs args)
    {
        if (args.Button != MouseButtons.Left) return;
        var point = ((Control)sender).PointToScreen(args.Location);
        var packed = ((point.Y & 0xffff) << 16) | (point.X & 0xffff);
        ReleaseCapture();
        SendMessage(Handle, WmNcLeftButtonDown, new IntPtr((int)HitTest.Caption), new IntPtr(packed));
    }

    [DllImport("user32.dll")]
    private static extern bool ReleaseCapture();

    [DllImport("user32.dll", EntryPoint = "SendMessageW")]
    private static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);

    private FlowLayoutPanel CreateLegend()
    {
        var legend = new FlowLayoutPanel
        {
            AccessibleName = LocalText.Text("Map and list filters"),
            Dock = DockStyle.Fill, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            BackColor = Surface, Margin = new Padding(0, 8, 0, 0), Padding = new Padding(6, 2, 6, 0),
        };
        legend.Controls.Add(CreateLegendToggle("●", LocalText.Text("You"), PlayerColor, visible => canvas.ShowPlayer = visible));
        legend.Controls.Add(CreateLegendToggle("◆", LocalText.Text("Special Kibo"), KiboColor, visible => showSpecialKibos = visible));
        legend.Controls.Add(CreateLegendToggle("■", LocalText.Text("Tracked Kibos"), TrackedKiboColor, visible => showTrackedKibos = visible));
        legend.Controls.Add(CreateLegendToggle("◉", LocalText.Text("Kibo eggs"), KiboEggColor, visible => showKiboEggs = visible));
        legend.Controls.Add(CreateLegendToggle("✦", LocalText.Text("Points of Interest"), PointOfInterestColor, visible => showPointsOfInterest = visible));
        legend.Controls.Add(CreateLegendToggle("▣", LocalText.Text("Daily chests"), DailyCofferColor, visible => showDailyCoffers = visible));
        legend.Controls.Add(CreateLegendToggle("▤", LocalText.Text("Books"), BookColor, visible => showBooks = visible));
        return legend;
    }

    private CheckBox CreateLegendToggle(string symbol, string label, Color color, Action<bool> changeVisibility)
    {
        var toggle = new CheckBox
        {
            AccessibleName = label, Appearance = Appearance.Button, AutoSize = true, Checked = true,
            BackColor = Surface, ForeColor = color, FlatStyle = FlatStyle.Flat, UseVisualStyleBackColor = false,
            Cursor = Cursors.Hand, Margin = new Padding(0, 0, 4, 0), Text = symbol + " " + label,
        };
        toggle.FlatAppearance.BorderSize = 0;
        toggle.FlatAppearance.CheckedBackColor = Surface;
        toggle.FlatAppearance.MouseOverBackColor = GridColor;
        toggle.FlatAppearance.MouseDownBackColor = GridColor;
        toggle.CheckedChanged += delegate
        {
            toggle.ForeColor = toggle.Checked ? color : HiddenLegendColor;
            changeVisibility(toggle.Checked);
            if (current != null) ApplySnapshot(current);
        };
        return toggle;
    }

    private static TrackBar AddRangeSlider(TableLayoutPanel layout, string name, int meters)
    {
        var label = new Label { Text = name, AutoSize = true, Anchor = AnchorStyles.Left };
        var value = new Label { AutoSize = true, Anchor = AnchorStyles.Right, ForeColor = Muted };
        var slider = new TrackBar
        {
            AccessibleName = name,
            Dock = DockStyle.Fill,
            AutoSize = false,
            Height = 26,
            Margin = new Padding(4, 0, 4, 0),
            Minimum = MinimapRangeSettings.Minimum,
            Maximum = MinimapRangeSettings.Maximum,
            Value = meters,
            SmallChange = 5,
            LargeChange = 25,
            TickStyle = TickStyle.None,
        };
        value.Text = meters.ToString(CultureInfo.CurrentCulture) + " m";
        slider.ValueChanged += delegate { value.Text = slider.Value.ToString(CultureInfo.CurrentCulture) + " m"; };
        layout.Controls.Add(label, 0, 0);
        layout.Controls.Add(slider, 1, 0);
        layout.Controls.Add(value, 2, 0);
        return slider;
    }

    private void RangeChanged(object sender, EventArgs args)
    {
        canvas.DisplayMeters = displayRange.Value;
        var previouslySaved = rangeSettingsSaved;
        rangeSettingsSaved = rangeSettings.Save(displayRange.Value);
        if (rangeSettingsSaved != previouslySaved)
        {
            if (current != null) ApplySnapshot(current);
            else status.Text = WithSettingsStatus(LocalText.Text("Waiting for parser feed"));
        }
        canvas.Invalidate();
    }

    private void EditWatchlist()
    {
        using (var picker = new KiboPicker(selectedKibos))
        {
            if (picker.ShowDialog(this) != DialogResult.OK) return;
            selectedKibos = picker.SelectedSpecies;
            watchlistSaved = watchlist.Save(selectedKibos);
        }
        UpdateWatchlistSummary();
        if (current != null) ApplySnapshot(current);
        else status.Text = WithSettingsStatus(LocalText.Text("Waiting for parser feed"));
    }

    private void UpdateWatchlistSummary()
    {
        var names = KiboSpecies.All.Where(kibo => selectedKibos.Contains(kibo.Id))
            .Select(kibo => kibo.Name).OrderBy(name => name, StringComparer.CurrentCultureIgnoreCase).ToArray();
        watchlistSummary.Text = names.Length == 0
            ? LocalText.Text("No Kibos selected")
            : LocalText.Format("Searching for {0}", String.Join(", ", names));
        watchlistSummary.ForeColor = names.Length == 0 ? Muted : TrackedKiboColor;
    }

    private DataGridView CreateCoordinateGrid()
    {
        var grid = new CoordinateGrid
        {
            AccessibleName = LocalText.Text("World coordinates in meters"),
            Dock = DockStyle.Fill,
            Margin = new Padding(0, 0, 0, 8),
            ReadOnly = true,
            VirtualMode = true,
            MultiSelect = false,
            SelectionMode = DataGridViewSelectionMode.FullRowSelect,
            ClipboardCopyMode = DataGridViewClipboardCopyMode.EnableWithoutHeaderText,
            AllowUserToAddRows = false,
            AllowUserToDeleteRows = false,
            AllowUserToResizeRows = false,
            RowHeadersVisible = false,
            BackgroundColor = Surface,
            BorderStyle = BorderStyle.None,
            GridColor = GridColor,
            EnableHeadersVisualStyles = false,
            AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill,
        };
        grid.DefaultCellStyle = new DataGridViewCellStyle
        {
            BackColor = Surface, ForeColor = Ink,
            SelectionBackColor = GridColor, SelectionForeColor = Ink,
        };
        grid.ColumnHeadersDefaultCellStyle = new DataGridViewCellStyle
        {
            BackColor = Background, ForeColor = Ink,
            SelectionBackColor = Background, SelectionForeColor = Ink,
        };
        foreach (var name in new[] { "Entity", "X", "Y", "Z", "Distance" })
        {
            var isAxis = name == "X" || name == "Y" || name == "Z";
            var column = new DataGridViewTextBoxColumn
            {
                Name = name, HeaderText = isAxis ? name + " (m)" : LocalText.Text(name),
                SortMode = DataGridViewColumnSortMode.NotSortable,
                FillWeight = name == "Entity" ? 240F : 100F,
                MinimumWidth = name == "Entity" ? 105 : name == "Distance" ? 82 : 58,
            };
            if (name != "Entity")
            {
                column.DefaultCellStyle.Alignment = DataGridViewContentAlignment.MiddleRight;
                column.HeaderCell.Style.Alignment = DataGridViewContentAlignment.MiddleRight;
            }
            grid.Columns.Add(column);
        }
        return grid;
    }

    private void ApplySnapshot(MinimapSnapshot snapshot)
    {
        var sameMap = current != null && current.MapId == snapshot.MapId;
        current = snapshot;
        var targetGroups = new HashSet<uint>();
        var targets = snapshot.Targets.Concat(snapshot.KiboCandidates.Where(kibo => selectedKibos.Contains(kibo.SpeciesId)))
            .Where(target => !target.CompletionObject.HasValue || targetGroups.Add(target.CompletionObject.Value))
            .ToArray();
        var reported = targets.Concat(snapshot.UnplacedTargets);
        var pointsOfInterest = reported.Count(target => target.IsPointOfInterest);
        var dailyCoffers = reported.Count(target => target.Category == "daily_coffer" || target.AlsoDailyCoffer);
        var specialKibos = reported.Count(target => target.Category == "special_kibo");
        var kiboEggs = reported.Count(target => target.Category == "kibo_egg");
        var books = reported.Count(target => target.Category == "book");
        heading.Text = snapshot.MapId.HasValue
            ? LocalText.Format("Map {0}  ·  POI {1}  ·  Daily chests {2}",
                snapshot.MapId.Value, pointsOfInterest, dailyCoffers)
            : "Radar";
        collectibleCounts.Text = snapshot.MapId.HasValue
            ? LocalText.Format("Special Kibo {0}  ·  Kibo eggs {1}  ·  Books {2}", specialKibos, kiboEggs, books)
            : String.Empty;
        collectibleCounts.Visible = snapshot.MapId.HasValue;
        var detectedKibos = snapshot.KiboCounts.Where(kibo => selectedKibos.Contains(kibo.SpeciesId))
            .Sum(kibo => kibo.Count);
        watchlistCount.Text = LocalText.Format("{0} detected", detectedKibos);
        var text = snapshot.Status;
        if (snapshot.Incomplete) text += "  ·  " + LocalText.Text("Packet data incomplete");
        if (!snapshot.PlayerKnown) text += "  ·  " + LocalText.Text("Waiting for player position");
        if (snapshot.MarkDataMissing) text += "  ·  " + LocalText.Text("Latest Kibo map-mark packet has no readable data");
        if (snapshot.UnplacedTargets.Length > 0)
            text += "  ·  " + LocalText.Format("{0} awaiting position", snapshot.UnplacedTargets.Length);
        var awaitingConfirmation = targets.Count(target => target.ShowUnverifiedStyle);
        if (awaitingConfirmation > 0)
            text += "  ·  " + LocalText.Format("{0} awaiting confirmation", awaitingConfirmation);
        status.Text = WithSettingsStatus(text);

        var visibleTargets = targets.Select(VisibleMarker).Where(point => point != null).ToArray();
        UpdateCoordinateRows(snapshot, visibleTargets, sameMap);
        canvas.Player = snapshot.PlayerKnown ? snapshot.Player : null;
        canvas.Targets = visibleTargets;
        SelectMarker();
    }

    private void UpdateCoordinateRows(MinimapSnapshot snapshot, MinimapCoordinate[] visibleTargets, bool sameMap)
    {
        var selection = sameMap ? canvas.SelectedTarget : null;
        var firstRow = sameMap ? coordinates.FirstDisplayedScrollingRowIndex : 0;
        var firstMarker = firstRow >= 0 && firstRow < rows.Count ? rows[firstRow].Identity : null;
        rows.Clear();
        if (canvas.ShowPlayer && snapshot.Player != null) rows.Add(snapshot.Player);
        rows.AddRange(visibleTargets
            .OrderBy(point => DistanceMeters(snapshot.Player, point) ?? Double.PositiveInfinity)
            .ThenBy(point => point.Label, StringComparer.Ordinal));
        rows.AddRange(snapshot.UnplacedTargets.Select(VisibleMarker).Where(point => point != null));
        if (coordinates.RowCount != rows.Count) coordinates.RowCount = rows.Count;
        var selectedIndex = selection != null ? rows.FindIndex(row => row.Identity == selection) : -1;
        if (selectedIndex < 0)
        {
            if (selection != null || !sameMap) coordinates.ClearSelection();
        }
        else if (!coordinates.Rows[selectedIndex].Selected)
        {
            coordinates.CurrentCell = coordinates.Rows[selectedIndex].Cells[0];
            coordinates.Rows[selectedIndex].Selected = true;
        }
        // Restoring the selection can scroll the grid to the selected row.
        if (rows.Count > 0 && coordinates.DisplayedRowCount(true) > 0)
        {
            var anchoredIndex = sameMap && firstMarker != null ? rows.FindIndex(row => row.Identity == firstMarker) : -1;
            var topIndex = anchoredIndex >= 0 ? anchoredIndex : Math.Max(0, Math.Min(firstRow, rows.Count - 1));
            if (coordinates.FirstDisplayedScrollingRowIndex != topIndex)
                coordinates.FirstDisplayedScrollingRowIndex = topIndex;
        }
        coordinates.Invalidate();
    }

    private MinimapCoordinate VisibleMarker(MinimapCoordinate point)
    {
        if (IsTargetVisible(point)) return point;
        if (point.AlsoDailyCoffer && showDailyCoffers) return point.WithCategory("daily_coffer");
        if (point.Category == "daily_coffer" && showTrackedKibos && selectedKibos.Contains(point.SpeciesId))
            return point.WithCategory("tracked_kibo");
        return null;
    }

    private bool IsTargetVisible(MinimapCoordinate point)
    {
        switch (point.Category)
        {
            case "special_kibo": return showSpecialKibos;
            case "tracked_kibo": return showTrackedKibos;
            case "kibo_egg": return showKiboEggs;
            case "daily_coffer": return showDailyCoffers;
            case "book": return showBooks;
            default: return showPointsOfInterest;
        }
    }

    private string WithSettingsStatus(string text)
    {
        if (!rangeSettingsSaved) text += "  ·  " + LocalText.Text("Range settings could not be saved");
        if (!watchlistSaved) text += "  ·  " + LocalText.Text("Kibo selections could not be saved");
        return text;
    }

    private void HighlightDetection(object sender, DataGridViewCellFormattingEventArgs args)
    {
        if (args.RowIndex < 0 || args.RowIndex >= rows.Count) return;
        var row = rows[args.RowIndex];
        Color color;
        if (row.Category == "special_kibo")
        {
            args.CellStyle.BackColor = SpecialKiboRow;
            color = row.NormalRareKibo ? RareColor : KiboColor;
        }
        else if (row.Category == "kibo_egg" && row.EggRarity == "rare")
            color = RareColor;
        else if (row.Category == "kibo_egg" && row.EggRarity == "higher")
            color = HigherEggColor;
        else return;
        args.CellStyle.ForeColor = color;
        args.CellStyle.SelectionForeColor = color;
    }

    private void ReadCoordinateCell(object sender, DataGridViewCellValueEventArgs args)
    {
        if (args.RowIndex >= rows.Count) return;
        var row = rows[args.RowIndex];
        switch (args.ColumnIndex)
        {
            case 0: args.Value = MarkerLabel(row); break;
            case 1: args.Value = FormatAxisMeters(row.X); break;
            case 2: args.Value = FormatAxisMeters(row.Y); break;
            case 3: args.Value = FormatAxisMeters(row.Z); break;
            case 4: args.Value = FormatDistance(current.Player, row); break;
        }
    }

    private static string MarkerLabel(MinimapCoordinate row)
    {
        if (row.ShowUnverifiedStyle) return LocalText.Format("{0} (unverified)", row.Label);
        return row.LastSeen ? LocalText.Format("{0} (last seen)", row.Label) : row.Label;
    }

    private static double? DistanceMeters(MinimapCoordinate player, MinimapCoordinate point)
    {
        if (player == null || point == player) return null;
        var dx = point.X - player.X;
        var dy = point.Y - player.Y;
        var dz = point.Z - player.Z;
        var squared = dx * dx + dy * dy + dz * dz;
        return squared.HasValue ? Math.Sqrt(squared.Value) / UnitsPerMeter : (double?)null;
    }

    private static string FormatDistance(MinimapCoordinate player, MinimapCoordinate point)
    {
        var distance = DistanceMeters(player, point);
        if (!distance.HasValue) return "—";
        var label = distance.Value.ToString("0.0", CultureInfo.CurrentCulture) + " m";
        var arrow = ElevationArrow(point.Y - player.Y);
        return arrow.Length == 0 ? label : label + " " + arrow;
    }

    private static string ElevationArrow(double? offset)
    {
        if (offset >= ElevationThreshold) return "↑";
        if (offset <= -ElevationThreshold) return "↓";
        return String.Empty;
    }

    private static string FormatAxisMeters(double? value)
    {
        return value.HasValue ? (value.Value / UnitsPerMeter).ToString("0.###", CultureInfo.InvariantCulture) : "—";
    }

    private void SelectMarker()
    {
        var index = coordinates.SelectedRows.Count == 0 ? -1 : coordinates.SelectedRows[0].Index;
        canvas.SelectedTarget = index >= 0 && index < rows.Count ? rows[index].Identity : null;
        canvas.Invalidate();
    }

    private void ReadSnapshots()
    {
        try
        {
            var serializer = new DataContractJsonSerializer(typeof(MinimapSnapshot));
            var input = Console.In;
            {
                for (var line = input.ReadLine(); line != null; line = input.ReadLine())
                {
                    try
                    {
                        using (var payload = new MemoryStream(Encoding.UTF8.GetBytes(line)))
                            Interlocked.Exchange(ref pending,
                                (MinimapSnapshot)serializer.ReadObject(payload));
                    }
                    catch (SerializationException)
                    {
                        // Ignore one malformed snapshot; don't stop the live feed.
                    }
                }
            }
        }
        catch (IOException) { }
        finally
        {
            inputClosed = true;
        }
    }

    private void RefreshFromFeed()
    {
        var finished = inputClosed;
        var snapshot = Interlocked.Exchange(ref pending, null);
        if (snapshot != null) ApplySnapshot(snapshot);
        if (finished)
        {
            refreshTimer.Stop();
            Close();
        }
    }

    private sealed class CoordinateGrid : DataGridView
    {
        public CoordinateGrid()
        {
            DoubleBuffered = true;
        }
    }

    private sealed class MapCanvas : Control
    {
        public MinimapCoordinate Player { get; set; }
        public MinimapCoordinate[] Targets { get; set; }
        public string SelectedTarget { get; set; }
        public int DisplayMeters { get; set; }
        public bool ShowPlayer { get; set; }

        public MapCanvas()
        {
            ShowPlayer = true;
            DoubleBuffered = true;
            ResizeRedraw = true;
            BackColor = Surface;
            AccessibleName = LocalText.Text("Player-centered minimap");
        }

        protected override void OnPaint(PaintEventArgs args)
        {
            base.OnPaint(args);
            var graphics = args.Graphics;
            graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var center = new PointF(Width / 2F, Height / 2F);
            var margin = Math.Max(48F, Font.Height + 27F);
            var radius = Math.Max(1F, Math.Min(Width, Height) / 2F - margin);
            var range = DisplayMeters * UnitsPerMeter;
            var scale = radius / range;

            using (var grid = new Pen(GridColor))
            using (var muted = new SolidBrush(Muted))
            using (var player = new SolidBrush(PlayerColor))
            using (var kibo = new SolidBrush(KiboColor))
            using (var trackedKibo = new SolidBrush(TrackedKiboColor))
            using (var egg = new SolidBrush(KiboEggColor))
            using (var interest = new SolidBrush(PointOfInterestColor))
            using (var dailyCoffer = new SolidBrush(DailyCofferColor))
            using (var book = new SolidBrush(BookColor))
            using (var lastSeen = new Pen(KiboColor, 1.5F))
            using (var trackedKiboOutline = new Pen(TrackedKiboColor, 1.5F))
            using (var eggOutline = new Pen(KiboEggColor, 1.5F))
            using (var interestOutline = new Pen(PointOfInterestColor, 1.5F))
            using (var dailyCofferOutline = new Pen(DailyCofferColor, 1.5F))
            using (var bookOutline = new Pen(BookColor, 1.5F))
            using (var iconCutout = new Pen(Surface, 1.25F))
            using (var selection = new Pen(Ink, 1.5F))
            {
                graphics.DrawLine(grid, center.X - radius, center.Y, center.X + radius, center.Y);
                graphics.DrawLine(grid, center.X, center.Y - radius, center.X, center.Y + radius);
                graphics.DrawEllipse(grid, center.X - radius, center.Y - radius, radius * 2, radius * 2);
                graphics.DrawEllipse(grid, center.X - radius / 2, center.Y - radius / 2, radius, radius);
                graphics.DrawString("+Z", Font, muted, center.X - 9, center.Y - radius - Font.Height - 21);
                graphics.DrawString("+X", Font, muted, center.X + radius + 21, center.Y - 9);

                if (Player != null)
                {
                    var markers = Targets.Select(point => new MapMarker(Player, point));
                    var selected = new PointF();
                    var hasSelection = false;
                    foreach (var marker in markers)
                    {
                        var distance = Math.Sqrt(marker.X * marker.X + marker.Z * marker.Z);
                        var atBoundary = distance > range;
                        var markerScale = atBoundary ? radius / distance : scale;
                        var x = center.X + (float)(marker.X * markerScale);
                        var y = center.Y - (float)(marker.Z * markerScale);
                        SolidBrush fill;
                        Pen outline;
                        switch (marker.Category)
                        {
                            case "special_kibo": fill = kibo; outline = lastSeen; break;
                            case "tracked_kibo": fill = trackedKibo; outline = trackedKiboOutline; break;
                            case "kibo_egg": fill = egg; outline = eggOutline; break;
                            case "daily_coffer": fill = dailyCoffer; outline = dailyCofferOutline; break;
                            case "book": fill = book; outline = bookOutline; break;
                            default: fill = interest; outline = interestOutline; break;
                        }
                        if (atBoundary)
                        {
                            var outwardX = (float)(marker.X / distance);
                            var outwardY = (float)(-marker.Z / distance);
                            // Leave space on the circle for a visible marker at the same bearing.
                            DrawBoundaryArrow(graphics, x + 17F * outwardX, y + 17F * outwardY,
                                outwardX, outwardY, fill, outline, marker.Hollow);
                            x += 11F * outwardX;
                            y += 11F * outwardY;
                        }
                        else
                            PuzzleMarkerIcons.Draw(graphics, marker.Category == "daily_coffer" ? "chest" : marker.Category,
                                x, y, fill, outline, iconCutout, marker.Hollow);
                        var arrow = ElevationArrow(marker.Y);
                        if (arrow.Length != 0)
                            graphics.DrawString(arrow, Font, fill, x + 9, y - (atBoundary ? Font.Height : Font.Height / 2F));
                        if (SelectedTarget != null && SelectedTarget == marker.Identity)
                        {
                            selected = new PointF(x, y);
                            hasSelection = true;
                        }
                    }
                    if (ShowPlayer)
                    {
                        graphics.FillEllipse(player, center.X - 4, center.Y - 4, 8, 8);
                        if (SelectedTarget == Player.Identity)
                        {
                            selected = center;
                            hasSelection = true;
                        }
                    }
                    if (hasSelection)
                    {
                        const int selectionRadius = 10;
                        graphics.DrawEllipse(selection, selected.X - selectionRadius, selected.Y - selectionRadius,
                            2 * selectionRadius, 2 * selectionRadius);
                    }
                }
            }
        }

        private static void DrawBoundaryArrow(Graphics graphics, float x, float y,
            float outwardX, float outwardY, Brush fill, Pen outline, bool hollow)
        {
            var backX = x - 12F * outwardX;
            var backY = y - 12F * outwardY;
            var points = new[]
            {
                new PointF(x, y),
                new PointF(backX - 5F * outwardY, backY + 5F * outwardX),
                new PointF(x - 9F * outwardX, y - 9F * outwardY),
                new PointF(backX + 5F * outwardY, backY - 5F * outwardX),
            };
            if (hollow)
                graphics.DrawPolygon(outline, points);
            else
                graphics.FillPolygon(fill, points);
        }

        private sealed class MapMarker
        {
            public readonly string Identity;
            public readonly string Category;
            public readonly bool Hollow;
            public readonly double X;
            public readonly double? Y;
            public readonly double Z;

            public MapMarker(MinimapCoordinate center, MinimapCoordinate point)
            {
                Identity = point.Identity;
                Category = point.Category;
                Hollow = point.GroupLocation || point.LastSeen || point.ShowUnverifiedStyle;
                X = point.OffsetX(center);
                Y = point.Y - center.Y;
                Z = point.OffsetZ(center);
            }
        }
    }
}

[DataContract]
internal sealed class MinimapSnapshot
{
    [DataMember(Name = "status")] public string Status { get; set; }
    [DataMember(Name = "mapId")] public uint? MapId { get; set; }
    [DataMember(Name = "playerKnown")] public bool PlayerKnown { get; set; }
    [DataMember(Name = "incomplete")] public bool Incomplete { get; set; }
    [DataMember(Name = "markDataMissing")] public bool MarkDataMissing { get; set; }
    [DataMember(Name = "player")] public MinimapCoordinate Player { get; set; }
    [DataMember(Name = "targets")] public MinimapCoordinate[] Targets { get; set; }
    [DataMember(Name = "unplacedTargets")] public MinimapCoordinate[] UnplacedTargets { get; set; }
    [DataMember(Name = "kiboCandidates")] public MinimapCoordinate[] KiboCandidates { get; set; }
    [DataMember(Name = "kiboCounts")] public MinimapKiboCount[] KiboCounts { get; set; }

    [OnDeserialized]
    private void NormalizeLists(StreamingContext context)
    {
        Targets = Targets ?? new MinimapCoordinate[0];
        UnplacedTargets = UnplacedTargets ?? new MinimapCoordinate[0];
        KiboCandidates = KiboCandidates ?? new MinimapCoordinate[0];
        KiboCounts = KiboCounts ?? new MinimapKiboCount[0];
    }
}

[DataContract]
internal sealed class MinimapKiboCount
{
    [DataMember(Name = "speciesId")] public uint SpeciesId { get; set; }
    [DataMember(Name = "count")] public int Count { get; set; }
}

[DataContract]
internal sealed class MinimapCoordinate
{
    private static readonly HashSet<string> RegularMarkerCategories = new HashSet<string>(StringComparer.Ordinal)
    {
        "astraxiom",
        "kibo_puzzle",
        "repair",
    };

    [DataMember(Name = "label")] public string Label { get; set; }
    [DataMember(Name = "markerId")] public string MarkerId { get; set; }
    [DataMember(Name = "speciesId")] public uint SpeciesId { get; set; }
    [DataMember(Name = "groupLocation")] public bool GroupLocation { get; set; }
    [DataMember(Name = "category")] public string Category { get; set; }
    [DataMember(Name = "eggRarity")] public string EggRarity { get; set; }
    [DataMember(Name = "normalRareKibo")] public bool NormalRareKibo { get; set; }
    [DataMember(Name = "alsoDailyCoffer")] public bool AlsoDailyCoffer { get; set; }
    [DataMember(Name = "completionObject")] public uint? CompletionObject { get; set; }
    [DataMember(Name = "x")] public double? X { get; set; }
    [DataMember(Name = "y")] public double? Y { get; set; }
    [DataMember(Name = "z")] public double? Z { get; set; }
    [DataMember(Name = "dx")] public long Dx { get; set; }
    [DataMember(Name = "dz")] public long Dz { get; set; }
    [DataMember(Name = "lastSeen")] public bool LastSeen { get; set; }
    [DataMember(Name = "unverified")] public bool Unverified { get; set; }
    [DataMember(Name = "isChallenge")] public bool IsChallenge { get; set; }

    public string Identity { get { return MarkerId ?? Label; } }
    public MinimapCoordinate WithCategory(string category)
    {
        var copy = (MinimapCoordinate)MemberwiseClone();
        copy.Category = category;
        return copy;
    }
    public bool ShowUnverifiedStyle { get { return Unverified && !IsChallenge && !RegularMarkerCategories.Contains(Category); } }
    public bool IsPointOfInterest
    {
        get
        {
            return Category != "daily_coffer" && Category != "special_kibo" && Category != "tracked_kibo"
                && Category != "kibo_egg" && Category != "book";
        }
    }
    public double OffsetX(MinimapCoordinate player) { return (X - player.X) ?? Dx; }
    public double OffsetZ(MinimapCoordinate player) { return (Z - player.Z) ?? Dz; }
}
