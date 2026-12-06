using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;

internal static class PuzzleMarkerIcons
{
    private const float Radius = 8F;

    // Each stroke is a series of x/y pairs relative to the center of the badge.
    private static readonly Dictionary<string, GraphicsPath> Glyphs = new Dictionary<string, GraphicsPath>(StringComparer.Ordinal)
    {
        { "special_kibo", CreateGlyph(
            new[] { 0, -6, 5, 0, 0, 6, -5, 0, 0, -6 }) },
        { "tracked_kibo", CreateGlyph(
            new[] { -4, -4, 4, -4, 4, 4, -4, 4, -4, -4 }) },
        { "kibo_egg", CreateGlyph(
            new[] { 0, -6, 3, -3, 4, 0, 4, 3, 2, 5, -2, 5, -4, 3, -4, 0, -3, -3, 0, -6 }) },
        { "book", CreateGlyph(
            new[] { 0, -3, -2, -5, -5, -5, -5, 3, -2, 3, 0, 5, 2, 3, 5, 3, 5, -5, 2, -5, 0, -3, 0, 5 }) },
        { "astraxiom", CreateGlyph(
            new[] { 0, -6, 2, -2, 6, 0, 2, 2, 0, 6, -2, 2, -6, 0, -2, -2, 0, -6 }) },
        { "chest", CreateGlyph(
            new[] { -5, -1, -4, -4, 4, -4, 5, -1, 5, 4, -5, 4, -5, -1, 5, -1 },
            new[] { 0, -1, 0, 1 }) },
        { "challenge", CreateGlyph(
            new[] { -4, 5, -4, -5, 4, -5, 2, -2, 4, 1, -4, 1 }) },
        { "mount_challenge", CreateGlyph(
            new[] { -5, 5, -3, 0, 0, -3, 0, -6, 2, -4, 3, -2, 5, 0, 3, 2, 0, 1, -1, 5, -5, 5 }) },
        { "kibo_puzzle", CreateGlyph(
            new[] { -4, 3, -3, 0, 0, -1, 3, 0, 4, 3, 2, 4, 0, 3, -2, 4, -4, 3 },
            new[] { -5, -3, -4, -2 }, new[] { -2, -5, -2, -4 },
            new[] { 2, -5, 2, -4 }, new[] { 5, -3, 4, -2 }) },
        { "wumi", CreateGlyph(
            new[] { -5, -3, -3, -1, 3, -1, 5, -3 },
            new[] { -3, -1, -5, 1, -4, 4, -2, 5, 2, 5, 4, 4, 5, 1, 3, -1 },
            new[] { -2, 1, -2, 2 }, new[] { 2, 1, 2, 2 }) },
        { "repair", CreateGlyph(
            new[] { -5, 3, 0, -2, 0, -4, 2, -5, 2, -2, 5, -2, 4, 0, 2, 0, -3, 5, -5, 3 }) },
        { "mechanism", CreateGlyph(
            new[] { -2, -2, 2, -2, 2, 2, -2, 2, -2, -2 },
            new[] { 0, -2, 0, -5 }, new[] { 2, 0, 5, 0 },
            new[] { 0, 2, 0, 5 }, new[] { -2, 0, -5, 0 }) },
        { "puzzle", CreateGlyph(
            new[] { -4, -3, -1, -3, -1, -5, 2, -5, 2, -3, 4, -3, 4, 0, 6, 0, 6, 2,
                4, 2, 4, 5, -4, 5, -4, 2, -2, 2, -2, 0, -4, 0, -4, -3 }) },
        { "encounter", CreateGlyph(
            new[] { -5, -5, 4, 4 }, new[] { 5, -5, -4, 4 },
            new[] { -5, 1, -1, 5 }, new[] { 5, 1, 1, 5 }) },
        { "kibo_transform", CreateGlyph(
            new[] { -5, -1, -3, -4, 2, -4, 4, -2 }, new[] { 2, -1, 5, -1, 5, -4 },
            new[] { 5, 1, 3, 4, -2, 4, -4, 2 }, new[] { -2, 1, -5, 1, -5, 4 }) },
        { "kibo_herding", CreateGlyph(
            new[] { -5, 5, -5, -3 }, new[] { 5, 5, 5, -3 },
            new[] { -5, 0, 5, 0 }, new[] { -5, 3, 5, 3 },
            new[] { -1, -4, 0, -5, 1, -4 }) },
        { "windbell", CreateGlyph(
            new[] { -5, 2, -3, 0, -3, -3, 0, -5, 3, -3, 3, 0, 5, 2, -5, 2 },
            new[] { -1, 4, 0, 5, 1, 4 }) },
        { "torch", CreateGlyph(
            new[] { 0, -6, 3, -3, 2, 0, -2, 0, -3, -2, 0, -6 },
            new[] { -3, 1, 3, 1 }, new[] { 0, 1, 0, 6 }) },
        { "guide_plant", CreateGlyph(
            new[] { 0, 6, 0, 0, 1, -4, 5, -5, 5, -2, 3, 0, 0, 1, -3, 0, -5, -2, -5, -3, -2, -2, 0, 0 }) },
        { "combat_coffer", CreateGlyph(
            new[] { -5, 0, -4, -3, 3, -3, 4, 0, 4, 4, -5, 4, -5, 0, 4, 0 },
            new[] { -2, 2, 5, -5 }, new[] { -3, -1, 1, 3 }) },
        { "coffer_timing", CreateGlyph(
            new[] { -6, 1, 6, 1 }, new[] { -2, -2, -2, 4 }, new[] { 3, -2, 3, 4 },
            new[] { -1, -5, 1, -3, 3, -5 }) },
        { "push_box", CreateGlyph(
            new[] { -5, -4, 1, -4, 1, 4, -5, 4, -5, -4, 1, 4 },
            new[] { 3, -2, 5, 0, 3, 2 }) },
        { "altar", CreateGlyph(
            new[] { -6, 5, -6, 3, -4, 3, -4, 0, 4, 0, 4, 3, 6, 3, 6, 5, -6, 5 },
            new[] { 0, -6, 0, -2 }, new[] { -2, -4, 2, -4 }) },
        { "tower_stacking", CreateGlyph(
            new[] { -2, -3, -2, -6, 2, -6, 2, -3, -2, -3 },
            new[] { -4, 1, -4, -3, 3, -3, 3, 1, -4, 1 },
            new[] { -5, 1, 5, 1, 5, 5, -5, 5, -5, 1 }) },
        { "ruin_rotation", CreateGlyph(
            new[] { -4, -2, -2, -5, 2, -5, 5, -2, 5, 2, 2, 5, -2, 5, -5, 2 },
            new[] { -5, 5, -5, 2, -2, 2 }, new[] { -1, 0, 1, 0 }) },
        { "pneuma_song", CreateGlyph(
            new[] { -1, 3, -1, -5, 4, -4, 4, -1, -1, -2 },
            new[] { -1, 3, -3, 5, -5, 4, -4, 2, -1, 2 }) },
        { "bowling", CreateGlyph(
            new[] { -6, 2, -4, 0, -2, 1, -1, 3, -2, 5, -5, 5, -6, 2 },
            new[] { 1, 4, 1, 1, 3, -2, 3, -5, 5, -5, 5, -2, 6, 1, 6, 4, 1, 4 },
            new[] { 3, -1, 5, -1 }) },
        { "wumi_picture", CreateGlyph(
            new[] { -5, -4, 5, -4, 5, 4, -5, 4, -5, -4 },
            new[] { -5, 3, -2, 0, 0, 2, 2, -1, 5, 3 }, new[] { -2, -2, -1, -2 }) },
        { "photography", CreateGlyph(
            new[] { -6, -2, -3, -2, -2, -4, 2, -4, 3, -2, 6, -2, 6, 4, -6, 4, -6, -2 },
            new[] { -2, 1, -1, -1, 1, -1, 2, 1, 1, 3, -1, 3, -2, 1 }) },
        { "scarecrow", CreateGlyph(
            new[] { -3, -2, -2, -5, 2, -5, 3, -2, -3, -2 },
            new[] { -5, 0, 5, 0 }, new[] { 0, -2, 0, 5 }, new[] { -3, 4, 0, 2, 3, 4 }) },
        { "whack_a_mole", CreateGlyph(
            new[] { -6, -2, -2, -6, 1, -3, -3, 1, -6, -2 },
            new[] { -1, -1, 4, 4 }, new[] { -6, 5, -4, 3, -2, 3, 0, 5, -6, 5 }) },
        { "tracking", CreateGlyph(
            new[] { -4, 4, -5, 2, -4, 0, -2, 1, -2, 3, -4, 4 }, new[] { -3, -2, -2, -2 },
            new[] { 2, 0, 1, -2, 2, -4, 4, -3, 4, -1, 2, 0 }, new[] { 3, -6, 4, -6 }) },
        { "kibo_rescue", CreateGlyph(
            new[] { -4, 5, -4, -1, -2, -4, 0, -5, 2, -4, 4, -1, 4, 5, -4, 5 },
            new[] { -1, -3, -1, 5 }, new[] { 2, -3, 2, 1 }, new[] { 2, 2, 5, 1 }) },
        { "stronghold", CreateGlyph(
            new[] { -5, 5, -5, -4, -3, -4, -3, -2, -1, -2, -1, -4, 1, -4, 1, -2,
                3, -2, 3, -4, 5, -4, 5, 5, -5, 5 },
            new[] { -1, 5, -1, 2, 1, 2, 1, 5 }) },
        { "unknown", CreateGlyph(
            new[] { -3, -3, -2, -5, 2, -5, 3, -3, 2, -1, 0, 0, 0, 2 },
            new[] { 0, 4, 0, 5 }) },
    };

    public static void Draw(Graphics graphics, string category, float x, float y,
        Brush fill, Pen outline, Pen cutout, bool hollow)
    {
        GraphicsPath glyph;
        if (category == null || !Glyphs.TryGetValue(category, out glyph))
            glyph = Glyphs["unknown"];

        if (hollow)
            graphics.DrawEllipse(outline, x - Radius, y - Radius, 2 * Radius, 2 * Radius);
        else
            graphics.FillEllipse(fill, x - Radius, y - Radius, 2 * Radius, 2 * Radius);

        var state = graphics.Save();
        try
        {
            graphics.TranslateTransform(x, y);
            graphics.DrawPath(hollow ? outline : cutout, glyph);
        }
        finally
        {
            graphics.Restore(state);
        }
    }

    private static GraphicsPath CreateGlyph(params int[][] strokes)
    {
        var glyph = new GraphicsPath();
        foreach (var stroke in strokes)
        {
            var points = new Point[stroke.Length / 2];
            for (var i = 0; i < points.Length; i++)
                points[i] = new Point(stroke[2 * i], stroke[2 * i + 1]);
            glyph.StartFigure();
            glyph.AddLines(points);
        }
        return glyph;
    }
}
