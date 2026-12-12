using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using InputX.Core;
using InputX.AI;
using InputX.Windows;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell : Window
{
    private readonly bool practiceOnly;
    private readonly RecordingSink recorder;
    private readonly IClock clock;
    private readonly StackPanel body = new() { Margin = new(22,14,22,22), MaxWidth = 1050 };
    private readonly StackPanel menu = new() { Margin = new(10,8,10,8) };
    private readonly TextBlock status = Text("Disarmed  ·  Local only", 17, Muted, true);
    private readonly ScrollViewer scroll = new() { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
    private readonly List<(string Title, string Icon, Action View)> pages = [];
    private string current = "Practice";
    private long gesture;
    private Action? back;

    public Shell(bool practiceOnly, RecordingSink recorder, IClock clock, Targets targets, IFrameSource frames, LunaPlanner? planner)
    {
        this.practiceOnly = practiceOnly;
        this.recorder = recorder;
        this.clock = clock;
        this.targets = targets;
        this.frames = frames;
        this.planner = planner;
        Closing += (_,_) => CancelMedia();
        Title = practiceOnly ? "InputX  •  Local practice" : "InputX";
        FontFamily = new("Segoe UI Variable Text, Segoe UI");
        Width = Math.Min(1060, SystemParameters.WorkArea.Width);
        Height = Math.Min(760, SystemParameters.WorkArea.Height);
        MinWidth = Math.Min(740, Width);
        MinHeight = Math.Min(510, Height);
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        pages.Add(("Practice", "hand", Practice));
        if (!practiceOnly) pages.Add(("Play", "go", OpenCommands));
        if (!practiceOnly) pages.Add((WindowsTitle,"window",ChooseWindow));
        pages.Add((ControlsTitle, "controls", ControlsPage));
        pages.Add((GoalTitle,"flag",Goals));
        pages.Add(("Access","settings",AccessPage));
        TryLocal(() => prefs = store.PreferencesOrDefault());
        Contrast = prefs.Contrast;
        BuildLayout();
        if (!practiceOnly) RestoreNotes();
        ShowPage(notes.InReview ? GoalTitle : "Practice");
        SetupScanner();
        Closing += (_,_) => scanner?.Stop();
        PreviewKeyDown += (_, e) =>
        {
            ScanPress(e);
            if (e.Key == Key.Escape)
            {
                e.Handled = true;
                if (!e.IsRepeat) GoBack();
            }
        };
    }

    internal void OpenCommands()
    {
        if (practiceOnly || rail!=null || faulted) return;
        CancelMedia();
        bool returning=false;
        var commands=new CommandBar(clock,targets,frames,planner,store,prefs,(window,controls)=>
        {
            returning=true;
            selected=window;
            if (controls!=null) teaching=new(controls);
            worked.Clear();
            ShowPage(ControlsTitle);
            Show();
            Activate();
        },selected,Map.Actions.IsEmpty ? null : Map);
        commands.Closed+=(_,_)=> { if (!returning) Close(); };
        Hide();
        commands.Show();
    }

    private void BuildLayout()
    {
        Background = Base;
        var root = new DockPanel();
        var header = new DockPanel { Background = Surface, LastChildFill = true };
        var stop = Btn("Stop", () => Stop("Stopped. Controls are off."), "stop", Tone.Stop);
        stop.MinWidth = 138;
        stop.Margin = new(12,10,18,10);
        DockPanel.SetDock(stop, Dock.Right);
        header.Children.Add(stop);
        var brand = new StackPanel { Orientation = Orientation.Horizontal, Width = 210 };
        brand.Children.Add(new Border { Background=Accent, CornerRadius=new(10), Margin=new(20,15,6,15), Width=46,
            Child=Symbol("controls",26,OnAccent) });
        brand.Children.Add(Text("InputX", 28, Ink, true));
        header.Children.Add(brand);
        AutomationProperties.SetLiveSetting(status, AutomationLiveSetting.Polite);
        header.Children.Add(status);
        DockPanel.SetDock(header, Dock.Top);
        root.Children.Add(header);
        var side = new DockPanel { Background = Nav, Width=212 };
        var utilities = Stack(Btn("Back", GoBack, "back", Tone.Nav), Btn("Help", Help, "help", Tone.Nav));
        utilities.Margin = new(10);
        DockPanel.SetDock(utilities, Dock.Bottom);
        side.Children.Add(utilities);
        side.Children.Add(new ScrollViewer { Content=menu, VerticalScrollBarVisibility=ScrollBarVisibility.Auto });
        root.Children.Add(side);
        scroll.Content = body;
        root.Children.Add(scroll);
        Content = root;
    }

    private void ShowPage(string page)
    {
        CancelMedia();
        current = page;
        back = null;
        menu.Children.Clear();
        foreach (var item in pages)
        {
            var b = Btn(item.Title, () => ShowPage(item.Title), item.Icon, current == item.Title ? Tone.Soft : Tone.Nav);
            b.HorizontalContentAlignment = HorizontalAlignment.Left;
            menu.Children.Add(b);
        }
        pages.Single(x => x.Title == page).View();
    }

    private void Page(string heading, string note, params UIElement[] items)
    {
        body.Children.Clear();
        body.Children.Add(Text(heading, 33, Ink, true));
        if (note.Length > 0) body.Children.Add(Text(note, 18, Muted));
        foreach (var item in items) body.Children.Add(item);
        scroll.ScrollToTop();
    }

    private void Tell(string message)
    {
        status.Text = message;
        UIElementAutomationPeer.FromElement(status)?.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    private void Stop(string reason)
    {
        if (media != null || picture != null) ShowPage("Practice");
        rail?.Close();
        Tell(reason);
    }
    private void GoBack()
    {
        if (back != null) { var exit = back; back = null; exit(); }
        else ShowPage("Practice");
    }
    private void Help()
    {
        if (notes.Goal.Length > 0) { notes.More(); ShowPage(GoalTitle); return; }
        back = () => ShowPage(current);
        Page("Help", "Take as long as you need.", Card(Stack(
            Text("Practice records your choices here. The game receives nothing."),
            Text("Stop cancels control. Back leaves this screen. Your game may still be running."),
            Btn("Go back", GoBack, "back", Tone.Primary))));
    }

    private void Practice()
    {
        var counter = Named(Text(recorder.Count.ToString(), 64, Ink, true), "Recorded taps");
        counter.TextAlignment = TextAlignment.Center;
        AutomationProperties.SetLiveSetting(counter, AutomationLiveSetting.Polite);
        var caption = Text("Recorded taps", 18, Muted, true);
        caption.TextAlignment = TextAlignment.Center;
        var pad = Btn("Tap to practise", () =>
        {
            if (!recorder.Record(++gesture, null)) { Tell("Practice paused. Try again."); return; }
            counter.Text = recorder.Count.ToString();
            AutomationProperties.SetName(counter, $"{recorder.Count} recorded taps");
            UIElementAutomationPeer.FromElement(counter)?.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
            Tell("Recorded here  ·  No input sent");
        }, "hand", Tone.Primary, true);
        pad.MinHeight = 172;
        var countBox = Stack(counter, caption);
        countBox.VerticalAlignment = VerticalAlignment.Center;
        var sample = Card(Columns(2, pad, countBox));
        var privacy = Card(Stack(Text("You’re in control", 22, Ink, true),
            Text("Microphone off   •   Capture off   •   Cloud off",18,Muted,true),
            Text("Practice stays on this PC. A tap changes the counter once. No real key or click goes to another window.")), Tint);
        Page("Try the controls", practiceOnly ? "Practice only. Live input is unavailable in this session." :
            "Start here, with all controls disarmed.", sample, privacy);
        var next = Row(Btn("Teach a button", () => { ShowPage(ControlsTitle); EditTile(); }, "add"));
        if (!practiceOnly) next.Children.Add(Btn("Choose a window",()=>ShowPage(WindowsTitle),"window",Tone.Primary));
        body.Children.Add(next);
        if (notes.Goal.Length > 0)
            body.Children.Add(Btn(notes.Goal,()=>ShowPage(GoalTitle),notes.Picture,Tone.Soft));
        if (!Map.Actions.IsEmpty)
        {
            var tiles = Columns(2);
            foreach (var a in Map.Actions)
                tiles.Children.Add(Btn(a.Label, () =>
                {
                    if (recorder.Record(++gesture, a))
                    {
                        counter.Text = recorder.Count.ToString();
                        Tell($"Practice only  ·  {BindingText(a)}");
                    }
                }, a.Icon, Tone.Soft, true));
            body.Children.Add(tiles);
        }
    }
}
