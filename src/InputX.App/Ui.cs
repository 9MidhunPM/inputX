using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace InputX.App;

internal enum Tone { Plain, Primary, Soft, Stop, Nav }

internal static class Ui
{
    public static bool Contrast { get; set; }
    public static bool High => Contrast || SystemParameters.HighContrast;
    public static Brush Color(string value) => (SolidColorBrush)new BrushConverter().ConvertFromString(value)!;
    public static Brush Base => High ? SystemColors.WindowBrush : Color("#F0F4F8");
    public static Brush Surface => High ? SystemColors.WindowBrush : Brushes.White;
    public static Brush Ink => High ? SystemColors.WindowTextBrush : Color("#152A40");
    public static Brush Muted => High ? Ink : Color("#425974");
    public static Brush Accent => High ? SystemColors.HighlightBrush : Color("#006C63");
    public static Brush Tint => High ? Surface : Color("#D4F5ED");
    public static Brush OnAccent => High ? SystemColors.HighlightTextBrush : Brushes.White;
    public static Brush Line => High ? Ink : Color("#8193A6");
    public static Brush Nav => High ? Surface : Color("#152A40");
    public static Brush OnNav => High ? Ink : Brushes.White;
    public static Brush Alert => High ? SystemColors.HighlightBrush : Color("#B2223B");

    public static readonly Dictionary<string, string> Icons = new()
    {
        ["custom"]="\uE739", ["up"]="\uE74A", ["down"]="\uE74B", ["left"]="\uE72B", ["right"]="\uE72A",
        ["forward"]="\uE76C", ["backward"]="\uE76B", ["interact"]="\uE815", ["jump"]="\uE898", ["open"]="\uE8E5",
        ["inventory"]="\uE719",
        ["undo"]="\uE7A7", ["select"]="\uE8FB", ["star"]="\uE735", ["flag"]="\uE7C1", ["heart"]="\uEB51",
        ["pin"]="\uE718", ["home"]="\uE80F", ["sun"]="\uE706", ["picture"]="\uE8B9", ["hand"]="\uE815",
        ["bell"]="\uEA8F", ["sound"]="\uE767", ["key"]="\uE765", ["more"]="\uE712", ["back"]="\uE72B",
        ["help"]="\uE897", ["stop"]="\uE71A", ["go"]="\uE768", ["add"]="\uE710", ["edit"]="\uE70F",
        ["controls"]="\uE80A", ["window"]="\uE7F4", ["settings"]="\uE713", ["mic"]="\uE720", ["check"]="\uE73E",
        ["close"]="\uE711", ["pause"]="\uE769", ["inspect"]="\uE721", ["info"]="\uE946", ["refresh"]="\uE72C"
    };

    public static string Glyph(string icon) => Icons.GetValueOrDefault(icon.Replace("arrow_", ""), Icons["custom"]);
    public static TextBlock Text(string text, double size = 18, Brush? color = null, bool bold = false) => new()
    {
        Text = text, FontSize = size, TextWrapping = TextWrapping.Wrap, Margin = new(6,4,6,6),
        Foreground = color ?? Ink, FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
        VerticalAlignment = VerticalAlignment.Center
    };
    public static TextBlock Symbol(string icon, double size = 24, Brush? color = null)
    {
        var t = Text(Glyph(icon), size, color ?? Ink);
        t.FontFamily = new("Segoe Fluent Icons, Segoe MDL2 Assets");
        t.HorizontalAlignment = HorizontalAlignment.Center;
        t.TextWrapping = TextWrapping.NoWrap;
        AutomationProperties.SetName(t, "");
        return t;
    }

    public static T Named<T>(T item, string label) where T : DependencyObject
    {
        AutomationProperties.SetName(item, label);
        return item;
    }

    public static Button Btn(string title, Action act, string? icon = null, Tone tone = Tone.Plain, bool vertical = false)
    {
        var button = Named(new Button(), title);
        Decorate(button, tone);
        var label = Text(title, 18, button.Foreground, true);
        label.Margin = new(3, 2, 3, 2);
        label.TextAlignment = TextAlignment.Center;
        if (icon == null) button.Content = label;
        else
        {
            var picture = Symbol(icon, vertical ? 36 : 22, button.Foreground);
            picture.Margin = vertical ? new(2,4,2,8) : new(0,0,8,0);
            if (vertical) button.Content = Stack(picture, label);
            else
            {
                var panel = new DockPanel();
                panel.Children.Add(picture);
                panel.Children.Add(label);
                button.Content = panel;
            }
        }
        button.Click += (_, _) => act();
        button.PreviewKeyDown += (_, e) => { if (e.IsRepeat) e.Handled = true; };
        return button;
    }

    public static void Decorate(Button b, Tone tone)
    {
        b.Background = tone switch { Tone.Primary => Accent, Tone.Stop => Alert, Tone.Soft => Tint, Tone.Nav => Nav, _ => Surface };
        b.Foreground = tone switch { Tone.Primary or Tone.Stop => OnAccent, Tone.Nav => OnNav, _ => Ink };
        b.BorderBrush = tone is Tone.Primary or Tone.Stop or Tone.Nav ? b.Background : Line;
    }

    public static StackPanel Stack(params UIElement[] children) => Populate(new StackPanel(), children);
    public static WrapPanel Row(params UIElement[] children) => Populate(new WrapPanel(), children);
    public static UniformGrid Columns(int count, params UIElement[] children) => Populate(new UniformGrid { Columns=count }, children);
    private static T Populate<T>(T parent, UIElement[] children) where T:Panel
    {
        foreach (var child in children) parent.Children.Add(child);
        return parent;
    }

    public static Border Card(UIElement child, Brush? fill = null) => new()
    {
        Child = child, Background = fill ?? Surface, Padding = new(14), Margin = new(6,8,6,8), CornerRadius = new(18),
        BorderBrush = High ? Ink : Color("#D4DFE8"), BorderThickness = new(1)
    };

    public static TextBox Field(string name, string value = "", int length = 60) =>
        Named(new TextBox { Text=value, MaxLength=length, MinWidth=120 }, name);
    public static ComboBox Pick<T>(string name, IEnumerable<T> items, int index = -1) =>
        Named(new ComboBox { ItemsSource=items, SelectedIndex=index, MinWidth=130 }, name);
    public static CheckBox Check(string name, bool value = false) =>
        Named(new CheckBox { IsChecked=value, Content=Text(name), Margin=new(6), MinHeight=56,
            VerticalContentAlignment=VerticalAlignment.Center }, name);
    public static StackPanel Labeled(string name, UIElement field) => Stack(Text(name, 17, Muted, true), field);
}
