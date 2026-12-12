using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

namespace InputX.InputReceiver;

// Foreground messages to this window only. No hooks, IPC, event persistence or InputX dependencies.
internal sealed class Receiver : Window
{
    private readonly HashSet<int> held = [];
    private readonly Queue<string> history = new();
    private readonly TextBlock totals = new() { FontSize = 21, TextWrapping = TextWrapping.Wrap };
    private readonly TextBlock rows = new() { FontFamily = new("Consolas"), FontSize = 17 };
    private int downs, ups, repeats, pointers, transitions;
    private readonly long start = Stopwatch.GetTimestamp();

    [STAThread]
    public static void Main() => new Application().Run(new Receiver());

    private Receiver()
    {
        Title = "Input receiver";
        Width = 740;
        Height = 610;
        var reset = new Button { Content = "Clear counters", MinHeight = 56, FontSize = 18, Focusable = false };
        var panel = new StackPanel { Margin = new(24) };
        panel.Children.Add(new TextBlock { Text = "Local event receiver", FontSize = 30, FontWeight = FontWeights.Bold });
        panel.Children.Add(new TextBlock { Text = "This window only  •  Time in ms and system performance ticks", Margin = new(0, 8, 0, 20), FontSize = 17 });
        panel.Children.Add(totals);
        panel.Children.Add(reset);
        panel.Children.Add(rows);
        Content = new ScrollViewer { Content = panel };
        reset.Click += (_, _) =>
        {
            if (held.Count > 0) { ShowEvent("Check held controls before clearing"); return; }
            history.Clear();
            downs = ups = repeats = pointers = transitions = 0;
            ShowEvent("Counters cleared");
        };
        SourceInitialized += (_, _) => ((HwndSource)PresentationSource.FromVisual(this)).AddHook(Observe);
        ShowEvent("Waiting");
    }

    private nint Observe(nint hwnd, int msg, nint w, nint l, ref bool handled)
    {
        var key = (int)w;
        switch (msg)
        {
            case 0x100 or 0x104:
                bool repeat = !held.Add(key) || (l & (1 << 30)) != 0;
                if (repeat) repeats++;
                downs++;
                ShowEvent($"{(repeat ? "Repeat" : "Down")}  VK {key:X2}  scan {(l >> 16) & 511:X3}");
                break;
            case 0x101 or 0x105:
                ups++;
                ShowEvent($"Up  VK {key:X2}" + (held.Remove(key) ? "" : "  unmatched"));
                break;
            case 0x246 or 0x201 or 0x204 or 0x207:
                pointers++;
                ShowEvent($"Pointer down  0x{msg:X}");
                break;
            case 0x202 or 0x205 or 0x247: ShowEvent($"Pointer up  0x{msg:X}"); break;
            case 0x6:
                transitions++;
                ShowEvent((w & 65535) == 0 ? "Blur" : "Focus");
                break;
        }
        return 0;
    }

    private void ShowEvent(string kind)
    {
        long now = Stopwatch.GetTimestamp();
        history.Enqueue($"{Stopwatch.GetElapsedTime(start, now).TotalMilliseconds,11:F2} {now,17}  {kind}");
        if (history.Count > 14) history.Dequeue();
        totals.Text = $"Downs {downs}    Ups {ups}    Repeats {repeats}    Pointer downs {pointers}\nFocus changes {transitions}    Unmatched downs {held.Count}\n";
        rows.Text = string.Join(Environment.NewLine, history.Reverse());
    }
}
