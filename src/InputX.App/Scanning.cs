using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using System.Windows.Input;
using InputX.Core;
using InputX.Windows;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed class Scanner
{
    private readonly DispatcherTimer timer=new();
    private readonly ScanCycle<Button> scan=new();
    private readonly Func<IEnumerable<Button>> options;
    private readonly Func<bool> paused;
    private readonly Action<Button> trigger;
    private Button? current;
    private Brush? original;
    private Thickness edge;
    private Button[] known=[];

    public Scanner(int milliseconds, Func<IEnumerable<Button>> options,Func<bool> paused,Action<Button> trigger)
    {
        this.options=options;
        this.paused=paused;
        this.trigger=trigger;
        timer.Interval=TimeSpan.FromMilliseconds(milliseconds);
        timer.Tick+=(_,_)=>Advance();
        timer.Start();
    }
    public static IEnumerable<Button> Controls(DependencyObject root)
    {
        if (root is Button b)
        {
            if (b.IsVisible && b.IsEnabled && b.ActualHeight>0) yield return b;
            yield break;
        }
        for(int i=0;i<VisualTreeHelper.GetChildrenCount(root);i++)
            foreach (var child in Controls(VisualTreeHelper.GetChild(root,i))) yield return child;
    }

    private void Remove()
    {
        if (current==null) return;
        current.BorderThickness=edge;
        current.BorderBrush=original;
        current=null;
    }

    private void Advance()
    {
        if (paused()) { Remove(); return; }
        var fresh=options().ToArray();
        if (!fresh.SequenceEqual(known) || current==null) scan.Set(known=fresh);
        else scan.Tick();
        Remove();
        if (scan.Current==null) return;
        current=scan.Current;
        original=current.BorderBrush;
        edge=current.BorderThickness;
        current.BorderBrush=High ? SystemColors.HighlightBrush : Color("#C06000");
        current.BorderThickness=new(5);
        current.BringIntoView();
    }

    public void Select()
    {
        if (paused() || current==null || !options().SequenceEqual(known)) return;
        var choice=scan.Press();
        if (choice==null) return;
        Remove();
        timer.Stop();
        try { trigger(choice); }
        finally { scan.Release(); if (enabled) timer.Start(); }
    }
    private bool enabled=true;
    public void Stop() { enabled=false; timer.Stop(); Remove(); }
}

internal sealed partial class Rail
{
    private Scanner? scanner;
    private void StartScanning()
    {
        if (prefs.SwitchKey==0) return;
        scanner=new(prefs.ScanMs,()=>Scanner.Controls(this).Where(b=>b.Tag is SurfaceHit),
            ()=>closing || surface?.Active!=false || !session.Foreground || session.Holding,
            b=>
            {
                if (b.Tag is not SurfaceHit hit || !actions.TryGetValue(hit.Id,out var control) || control.Hit!=hit) return;
                control.Apply();
            });
        session.Switch+=Pressed;
    }

    private void Pressed()
    {
        long generation=session.Generation;
        Dispatcher.InvokeAsync(() =>
        {
            if (!closing && session.Generation==generation && session.Foreground) scanner?.Select();
        },DispatcherPriority.Input);
    }
    private void StopScanning() { session.Switch-=Pressed; scanner?.Stop(); }
}

internal sealed partial class Shell
{
    private Scanner? scanner;
    private void SetupScanner()
    {
        scanner?.Stop();
        scanner=null;
        if (prefs.SwitchKey==0) return;
        scanner=new(prefs.ScanMs,()=>Scanner.Controls(this),()=>!IsActive || !IsVisible ||
            TouchesCapturedWithin.Any() || Mouse.LeftButton==MouseButtonState.Pressed,
            b=>b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent,b)));
    }
    private void ScanPress(KeyEventArgs args)
    {
        if (scanner==null || args.Key!=(Key)((int)Key.F1+prefs.SwitchKey-1) || Keyboard.Modifiers!=ModifierKeys.None) return;
        args.Handled=true;
        if (!args.IsRepeat) scanner.Select();
    }
}
