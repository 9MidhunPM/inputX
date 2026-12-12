using InputX.Core;
using InputX.Windows;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed record PlayerServices(IClock Clock,IFrameSource Frames,InputX.AI.LunaPlanner? Planner,
    LocalSpeech Speech,ILocalTracker Tracker);

internal sealed partial class Rail : Window
{
    private sealed record Control(SurfaceHit Hit, Action Apply);
    private readonly Dictionary<string,Control> actions = [];
    private readonly TextBlock state = Text("Disarmed",18,Ink,true);
    private readonly TextBlock message = Text("",17,Muted);
    private readonly StackPanel tiles = new();
    private readonly StackPanel command = new();
    private readonly StackPanel extra = new();
    private readonly LiveSession session;
    private readonly PlayerServices services;
    private readonly ScrollViewer reader = new() { VerticalScrollBarVisibility=ScrollBarVisibility.Auto };
    private readonly StackPanel tools = new();
    private readonly PlayMode mode;
    private readonly Profile profile;
    private readonly Preferences prefs;
    private readonly HashSet<string> worked;
    private readonly Action<string> reject;
    private readonly GoalNotes notes;
    private readonly Action save;
    private readonly StackPanel support = new();
    public bool ReviewGoal { get; private set; }
    private RailSurface? surface;
    private int page;
    private Tile? testing;
    private bool closing;
    public bool Faulted => session.Faulted;

    public Rail(LiveSession session, PlayMode mode, Profile profile, Preferences preferences, string caption,
        HashSet<string> worked, Action<string> reject, GoalNotes notes, Action save,PlayerServices services)
    {
        this.session = session;
        this.services=services;
        this.mode = mode;
        this.profile = profile;
        this.worked = worked;
        this.reject = reject;
        this.notes = notes;
        this.save = save;
        prefs = preferences;
        Title = "InputX rail";
        WindowStyle = WindowStyle.None;
        ResizeMode = ResizeMode.NoResize;
        ShowInTaskbar = false;
        ShowActivated = false;
        Topmost = true;
        Background = Base;
        Width = Math.Min(prefs.Large ? 388 : 332, SystemParameters.WorkArea.Width);
        Height = Math.Min(prefs.Large ? 970 : 834, SystemParameters.WorkArea.Height);
        Left = prefs.Left ? SystemParameters.WorkArea.Left : SystemParameters.WorkArea.Right - Width;
        Top = SystemParameters.WorkArea.Top + (SystemParameters.WorkArea.Height - Height)/2;
        var root = new DockPanel { Margin = new(6) };
        var stop = Key("stop","Stop","stop",()=>Halt("Stopped. Input is off."),Tone.Stop);
        var utility = Stack(stop,Columns(2,Key("back","Back","back",Back),Key("help","Help","help",Help)));
        DockPanel.SetDock(utility,Dock.Bottom);
        root.Children.Add(utility);
        var target = Text(caption,15,Muted);
        target.TextTrimming=TextTrimming.CharacterEllipsis;
        target.TextWrapping=TextWrapping.NoWrap;
        var top = Stack(target, state, command);
        DockPanel.SetDock(top,Dock.Top);
        root.Children.Add(top);
        AutomationProperties.SetLiveSetting(message,AutomationLiveSetting.Polite);
        message.Height=66;
        message.TextTrimming=TextTrimming.CharacterEllipsis;
        reader.Content=Stack(message,extra,tiles,tools,support);
        root.Children.Add(reader);
        Content = root;
        session.Stopped += OnStopped;
        SourceInitialized += (_,_) =>
        {
            surface = new(new WindowInteropHelper(this).Handle,Hit,Contact,Halt);
            Render();
            StartScanning();
            Say(mode == PlayMode.Assist ? $"Focus your window, then arm. Stop with Ctrl+Shift+F{prefs.StopKey}." :
                "Coaching only. Choose a picture.");
            if (!surface.Ready || !session.Ready) Say("Protection unavailable. Back to setup.");
        };
        Activated += (_,_) => Halt("Rail took focus. Input is off.");
        Closing += (_,_) =>
        {
            closing=true;
            StopScanning();
            ClearChoice();
            session.Stopped -= OnStopped;
            session.Stop("Closing");
            surface?.Dispose();
            session.Dispose();
        };
    }

    private Button Key(string id,string title,string icon,Action apply,Tone tone=Tone.Plain,bool hold=false,bool tile=false)
    {
        var hit = new SurfaceHit(id,hold,id=="stop");
        actions[id] = new(hit,apply);
        // Only the native gesture path can commit. There is no WPF Click dispatch.
        var button = Btn(title,()=>{},icon,tone,tile);
        button.Focusable = false;
        button.Tag = hit;
        button.Padding = new(5,7,5,7);
        if (prefs.Large) button.MinHeight = 70;
        return button;
    }

    private SurfaceHit? Hit(int x,int y)
    {
        var pt = PointFromScreen(new(x,y));
        for (var node = InputHitTest(pt) as DependencyObject; node != null; node = VisualTreeHelper.GetParent(node))
            if (node is FrameworkElement { IsEnabled:true, Tag:SurfaceHit hit } element)
            {
                if (hit.Id=="scene") sceneTap=element.PointFromScreen(new(x,y));
                return hit;
            }
        return null;
    }

    private void Contact(Phase phase,string? id)
    {
        if (phase == Phase.Stop) { Halt("Stopped. Input is off."); return; }
        if (phase == Phase.Lift)
        {
            session.Lift();
            if (session.Armed && testing is { } a) ShowTrial(a);
            return;
        }
        if (phase is Phase.Commit or Phase.Hold && id != null && actions.TryGetValue(id,out var item))
            item.Apply();
    }

    private void Render()
    {
        surface?.Reset();
        ClearChoice();
        foreach (string id in actions.Keys.Where(id=>id is not ("back" or "help" or "stop")).ToArray()) actions.Remove(id);
        tiles.Visibility=support.Visibility=tools.Visibility=Visibility.Visible;
        reader.ScrollToTop();
        state.Text = $"{mode}   •   " + (session.Armed ? "Armed" : "Disarmed");
        state.Foreground = session.Armed && !High ? Alert : Ink;
        command.Children.Clear();
        if (mode == PlayMode.Assist)
        {
            var arm = Key("arm",session.Armed ? "Disarm" : "Arm controls",session.Armed ? "pause":"go",Arm,Tone.Primary);
            arm.IsEnabled = surface?.Ready == true && session.Ready;
            command.Children.Add(arm);
        }
        extra.Children.Clear();
        tiles.Children.Clear();
        var grid = Columns(2);
        foreach (var a in profile.Actions.Skip(page*4).Take(4))
        {
            string code = a.Binding.Mode == "hold" ? $"Hold {a.Binding.Code}" : a.Binding.Code;
            var tile = Key(a.Id,$"{a.Label}\n{code}", a.Icon, ()=>Play(a),
                mode == PlayMode.Guide && grid.Children.Count == 0 ? Tone.Soft : Tone.Plain,
                a.Binding.Mode == "hold" && mode == PlayMode.Assist,true);
            tile.IsEnabled = mode != PlayMode.Assist || session.Armed && testing == null;
            grid.Children.Add(tile);
        }
        tiles.Children.Add(grid);
        tools.Children.Clear();
        if (session.Armed && testing==null)
        {
            var shortcuts=Columns(2,Key("inspect","Inspect","inspect",AskInspect,Tone.Soft),
                Key("choose","Choose","controls",()=>ChooseAction(null),Tone.Soft));
            if (prefs.Voice) shortcuts.Children.Add(Key("talk","Speak","mic",()=>Listen(false)));
            if (prefs.Narrate) shortcuts.Children.Add(Key("read","Read aloud","sound",Narrate));
            tools.Children.Add(shortcuts);
        }
        support.Children.Clear();
        if (notes.Goal.Length > 0)
        {
            support.Children.Add(Key("goal",notes.Goal,notes.Picture,GoalReview,Tone.Soft));
            if (notes.Next.Length > 0)
                support.Children.Add(Key("done","I finished  ·  "+notes.Next,"check",() =>
                {
                    notes.Verify(true);
                    save();
                    Render();
                    Say("Step marked. Help is still available.");
                }));
        }
        if (profile.Actions.Length>4)
            tiles.Children.Add(Key("more","More","more",()=>{ page=(page+1)%((profile.Actions.Length+3)/4); Render(); }));
    }

    private void Arm()
    {
        if (session.Armed) { Halt("Disarmed."); return; }
        if (surface?.Ready != true || !session.Arm()) { Say("Check the shortcut and focus the chosen window first."); return; }
        Render();
        Say("Tap once to try a control. Check the result.");
    }

    private void Play(Tile a)
    {
        if (mode != PlayMode.Assist) { Say($"{a.Label}  ·  {Shell.Describe(a)}. No input sent."); return; }
        if (!session.Armed || testing != null) return;
        var result = session.Direct(a.Id);
        if (result is Delivery.Sent or Delivery.Holding)
        {
            Say(result == Delivery.Holding ? "Release to end the hold." : "Sent. Check the result.");
            if (!worked.Contains(a.Id))
            {
                testing=a;
                if (result == Delivery.Sent) ShowTrial(a);
            }
        }
    }

    private void ShowTrial(Tile a)
    {
        Render();
        Say($"Did “{a.Label}” work?");
        extra.Children.Add(Columns(2,
            Key("worked","Worked","check",()=>{ worked.Add(a.Id); testing=null; Render(); Say("Ready for your next choice."); },Tone.Soft),
            Key("failed","No","close",()=>{ session.Stop("Check the binding."); reject(a.Id); Close(); })));
    }

    private void Back()
    {
        if (choosing) { Render(); Say("Choice cancelled."); return; }
        if (page != 0 && testing == null) { page=0; Render(); return; }
        session.Stop("Back to setup.");
        Close();
    }

    private void GoalReview()
    {
        session.Stop("Taking a break.");
        ReviewGoal=true;
        save();
        Close();
    }

    private void Help()
    {
        if (choosing) { Say("Choose a picture or tap Back to change your mind. Stop turns input off."); return; }
        if (testing != null) { Say("Choose Worked or No. Stop is always available."); return; }
        if (notes.Goal.Length == 0) { Say($"Choose a picture. Back returns to setup. Ctrl+Shift+F{prefs.StopKey} stops control."); return; }
        notes.More();
        extra.Children.Clear();
        extra.Children.Add(Card(Stack(Text(notes.Hint),
            Columns(2,Key("less","Less","undo",()=>{ notes.Less(); extra.Children.Clear(); Say(notes.Hint); }),
                      Key("dismiss","Hide","close",()=>{notes.Hide();extra.Children.Clear();})),
            Key("break","Take a break","pause",GoalReview)),Tint));
        Say("Help again for more detail.");
    }
    private void Say(string note)
    {
        message.Text = note;
        UIElementAutomationPeer.FromElement(message)?.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }
    private void Halt(string reason) => session.Stop(reason);
    private void OnStopped(string reason)
    {
        Dispatcher.InvokeAsync(() =>
        {
            if (closing) return;
            testing=null;
            Render();
            Say(reason);
        },System.Windows.Threading.DispatcherPriority.Send);
    }
}
