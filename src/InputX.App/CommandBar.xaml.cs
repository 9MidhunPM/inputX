using InputX.AI;
using InputX.Core;
using InputX.Windows;
using System.IO;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;

namespace InputX.App;

internal sealed partial class CommandBar : Window
{
    private readonly IClock clock;
    private readonly Targets targets;
    private readonly IFrameSource frames;
    private readonly LunaPlanner? planner;
    private readonly LocalStore store;
    private readonly int stopKey;
    private readonly Action<WindowChoice?,Profile?> edit;
    private readonly int[] availableKeys;
    private LiveSession? session;
    private SessionNotifications? notifications;
    private Profile? profile;
    private CancellationTokenSource? pending;
    private bool collapsed, switching, closing, enterPressed, escapePressed, fault;
    private string shortcut = "";
    private record Option(Profile Value)
    {
        public override string ToString() => $"{Value.Name}   ·   {Value.Actions.Length} " + (Value.Actions.Length==1 ? "control" : "controls");
    }

    internal CommandBar(IClock clock, Targets targets, IFrameSource frames, LunaPlanner? planner,
        LocalStore store, Preferences preferences, Action<WindowChoice?,Profile?> edit,
        WindowChoice? previous, Profile? current)
    {
        this.clock = clock;
        this.targets = targets;
        this.frames = frames;
        this.planner = planner;
        this.store = store;
        this.edit = edit;
        InitializeComponent();
        MaxHeight = SystemParameters.WorkArea.Height;
        stopKey = preferences.StopKey;
        availableKeys = [..Enumerable.Range(6,6).Where(n=>n!=stopKey)];
        Shortcut.ItemsSource = availableKeys.Select(n=>$"Ctrl+Shift+F{n}");
        Shortcut.SelectedIndex = Math.Max(0,Array.IndexOf(availableKeys,8));
        StopButton.ToolTip = $"Stop and disarm   Ctrl+Shift+F{stopKey}";
        Fold.Visibility = Visibility.Collapsed;
        LoadWindows(previous);
        LoadProfiles(current);
        Send.IsEnabled=false;
        AllowVision.Visibility=Visibility.Visible;
        AllowVision.IsEnabled=planner?.Available==true;
        VisionConsent.Text=AllowVision.IsEnabled ?
            "Enable AI vision for this session. Each visual command shares your words, control labels and up to 5 game views with OpenAI. Adults only. Keep private details off screen. Charges may apply." :
            "For visual commands, choose Edit controls → Access → Personal cloud access. Local commands work offline.";
        Deactivated += (_,_) =>
        {
            enterPressed=escapePressed=false;
            if (!closing && !collapsed && !switching && session?.Armed==true)
                Halt("Typing interrupted. Input is off.");
        };
        SourceInitialized += (_,_) =>
        {
            var hwnd=new WindowInteropHelper(this).Handle;
            if (HwndSource.FromHwnd(hwnd) is not { } source) return;
            source.AddHook(WindowMessage);
            notifications=new(hwnd);
        };
        Closing += (_,_) => { closing=true; Release(); notifications?.Dispose(); };
    }

    private nint WindowMessage(nint hwnd,int msg,nint w,nint l,ref bool handled)
    {
        if (!closing && SessionNotifications.Interrupts((uint)msg,w))
            session?.Stop("Display or session changed. Check the window.");
        return 0;
    }

    private void LoadWindows(WindowChoice? previous)
    {
        var list = targets.List();
        Games.ItemsSource = list;
        Games.SelectedItem = list.FirstOrDefault(w => previous != null && w.Lease with {Id=previous.Lease.Id} == previous.Lease);
        Permitted.IsChecked = AllowVision.IsChecked = false;
        Message.Text = "Choose a window. Input and capture are off.";
    }

    private void LoadProfiles(Profile? current)
    {
        List<Option> list = [];
        if (current is {Actions.Length:>0}) list.Add(new(current));
        try
        {
            foreach (var saved in store.ProfilesOnDisk())
                if (current?.ProfileId != saved.ProfileId) list.Add(new(saved));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { Message.Text="Check your local controls folder."; }
        ProfilesList.ItemsSource=list;
        ProfilesList.SelectedIndex = list.Count==1 || current is {Actions.Length:>0} ? 0 : -1;
        if (list.Count==0) Bindings.Text="Use Edit controls to read your bindings or teach a key.";
        if (list.Count>1 && profile==null) Bindings.Text="Select your saved controls to check each binding.";
        if (store.Warning!=null) Message.Text=store.Warning;
    }

    private void Refresh(object sender,RoutedEventArgs args) => LoadWindows(null);
    private void GameChanged(object sender,SelectionChangedEventArgs args)
    {
        Permitted.IsChecked = AllowVision.IsChecked = false;
        Message.Text = Games.SelectedItem is WindowChoice choice
            ? $"Selected window {choice.Lease.Window:X}   ·   Input is off" : "Choose a window.";
    }

    private void ProfileChanged(object sender,SelectionChangedEventArgs args)
    {
        Permitted.IsChecked=false;
        profile=(ProfilesList.SelectedItem as Option)?.Value;
        Bindings.Text=profile==null ? "Choose or edit your controls." :
            string.Join("    ·    ",GameCommands.ForSession(profile).Actions.Select(a=>
                $"{a.Label}  {a.Binding.Code}"+(a.Binding.Mode=="hold" ? $" ({a.Binding.DurationMs} ms)" : "")))+
            "    ·    Relative camera";
    }

    private void EditControls(object sender,RoutedEventArgs args)
    {
        Release();
        edit(Permitted.IsChecked==true ? Games.SelectedItem as WindowChoice : null,profile);
        Close();
    }

    private void DragBar(object sender,MouseButtonEventArgs args)
    {
        if (args.ChangedButton==MouseButton.Left && args.LeftButton==MouseButtonState.Pressed)
            try { DragMove(); } catch (InvalidOperationException) { }
    }

    private void CommandChanged(object sender,TextChangedEventArgs args)
    {
        Placeholder.Visibility=Entry.Text.Length==0 ? Visibility.Visible : Visibility.Hidden;
        Send.IsEnabled=!string.IsNullOrWhiteSpace(Entry.Text);
    }

    private void CloseClick(object sender,RoutedEventArgs args) => Close();
    private void SetupClick(object sender,RoutedEventArgs args) { Release(); DisplaySetup("Session ended. Input is off."); }
    private void FoldClick(object sender,RoutedEventArgs args) => Toggle();
    private void StopClick(object sender,RoutedEventArgs args) => Halt("Stopped. Input is off.");
    private void SendClick(object sender,RoutedEventArgs args) => Submit();

    private void KeyDownInBar(object sender,KeyEventArgs e)
    {
        if (e.Key==Key.Escape)
        {
            e.Handled=true;
            if (!e.IsRepeat && session!=null) escapePressed=true;
        }
        if (e.Key==Key.Enter && Entry.IsKeyboardFocused)
        {
            e.Handled=true;
            if (!e.IsRepeat && Keyboard.Modifiers==ModifierKeys.None) enterPressed=true;
        }
    }

    private void KeyUpInBar(object sender,KeyEventArgs e)
    {
        if (e.Key==Key.Escape && escapePressed)
        {
            e.Handled=true;
            escapePressed=false;
            Toggle();
            return;
        }
        if (e.Key!=Key.Enter || !enterPressed) return;
        e.Handled=true;
        enterPressed=false;
        if (Entry.IsKeyboardFocused && Keyboard.Modifiers==ModifierKeys.None) Submit();
    }

    private void Status(string note, bool active=false)
    {
        Message.Text=note;
        StateLabel.Text=active ? "Working" : session?.Armed==true ? "Armed" : "Disarmed";
        ProgressPanel.Visibility=active ? Visibility.Visible : Visibility.Collapsed;
        Lamp.Fill = Ui.Color(active ? "#F9C06A" : session?.Armed==true ? "#81F1CA":"#A8B8D0");
        UIElementAutomationPeer.FromElement(Message)?.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    private void DisplaySetup(string reason)
    {
        HideTarget();
        collapsed=false;
        Width=564;
        Setup.Visibility=Visibility.Visible;
        Composer.Visibility=Fold.Visibility=Footer.Visibility=Visibility.Collapsed;
        Entry.Clear();
        Arm.IsEnabled=!fault;
        Permitted.IsChecked=AllowVision.IsChecked=false;
        Status(fault ? "Check held controls and restart. Input fault." : reason);
        KeepOnScreen();
    }

    private void KeepOnScreen()
    {
        UpdateLayout();
        var area=SystemParameters.WorkArea;
        Left=Math.Clamp(Left,area.Left,Math.Max(area.Left,area.Right-Width));
        Top=Math.Clamp(Top,area.Top,Math.Max(area.Top,area.Bottom-ActualHeight));
    }

    private void FoldTo(bool small)
    {
        collapsed=small;
        if (!small) HideTarget();
        Width=small ? 414 : 564;
        Setup.Visibility=Visibility.Collapsed;
        Fold.Visibility=Visibility.Visible;
        Composer.Visibility=Footer.Visibility=small ? Visibility.Collapsed : Visibility.Visible;
        Fold.Content=small ? "\uE70D":"\uE70E";
        Hint.Text=$"{shortcut}   ·   Stop with Ctrl+Shift+F{stopKey}";
        KeepOnScreen();
    }

    private void Toggle()
    {
        if (session==null || switching) return;
        if (pending!=null) { Halt("Command interrupted. Input is off."); return; }
        if (!collapsed)
        {
            Entry.Clear();
            FoldTo(true);
            if (!session.ReturnToTarget()) Halt("Return to your window and arm again.");
            return;
        }
        FoldTo(false);
        if ((!Activate() && !IsActive) || !Entry.Focus() || !session.BeginEditing())
        {
            Halt("Couldn’t focus the command field. Input is off.");
            return;
        }
        Status("Type here. Enter to send, Esc to close.");
    }

    private void ToggleFromShortcut()
    {
        var previous=session;
        Dispatcher.InvokeAsync(()=> { if (previous==session && session!=null && !closing) Toggle(); });
    }

    private void Halt(string reason)
    {
        if (session==null) { Status(reason); return; }
        session.Stop(reason);
    }

    private void Release()
    {
        pending?.Cancel();
        var old=session;
        session=null;
        if (old==null) return;
        old.Stopped-=Stopped;
        old.ToggleBar-=ToggleFromShortcut;
        old.Dispose();
        fault|=old.Faulted;
    }

    private void Stopped(string reason)
    {
        var previous=session;
        Dispatcher.InvokeAsync(()=>
        {
            if (closing || previous==null || previous!=session || previous.Armed) return;
            Release();
            DisplaySetup(reason);
        },System.Windows.Threading.DispatcherPriority.Send);
    }

    private async Task<bool> ReturnAsync(LiveSession live,long generation)
    {
        if (live!=session || !live.ReturnToTarget()) return false;
        for (int i=0;i<15 && live==session && live.Generation==generation && live.Ready;i++)
        {
            await Task.Delay(30);
            if (live==session && live.Generation==generation && live.Foreground) return true;
        }
        return false;
    }

    private async void ArmClick(object sender,RoutedEventArgs args)
    {
        if (switching || session!=null || fault || pending!=null) return;
        if (notifications?.Ready!=true)
        { Status("Windows session monitoring is unavailable. Reopen InputX."); return; }
        if (Games.SelectedItem is not WindowChoice game || !targets.Matches(game.Lease))
        { Status("Refresh the list and choose an open window."); return; }
        if (profile==null || profile.Actions.Length==0) { Status("Choose or teach controls first."); return; }
        if (Permitted.IsChecked!=true) { Status("Check the controls and confirm offline play."); return; }
        if (Shortcut.SelectedIndex<0) return;
        int barKey=availableKeys[Shortcut.SelectedIndex];
        shortcut=$"Ctrl+Shift+F{barKey}";
        switching=true;
        try
        {
            var reviewed=new Teaching(GameCommands.ForSession(profile));
            var rehearsal=new RecordingSink();
            long id=0;
            foreach (var a in profile.Actions)
                if (!reviewed.Rehearse(a.Id,rehearsal,++id) || !reviewed.Approve(a.Id))
                { Status("Check this profile before play."); return; }
            activeMap=reviewed.Map;
            consent=AllowVision.IsChecked==true && AllowVision.IsEnabled;
            var live=session=new LiveSession(clock,targets,game.Lease,activeMap,PlayMode.Assist,stopKey,
                editor:new WindowInteropHelper(this).Handle, commandKey:barKey);
            live.Stopped+=Stopped;
            live.ToggleBar+=ToggleFromShortcut;
            if (!live.Ready)
            {
                Release();
                Status("Shortcut unavailable. Close any other InputX rail or change the shortcut.");
                return;
            }
            FoldTo(true);
            Top=SystemParameters.WorkArea.Top + 18;
            Left=SystemParameters.WorkArea.Right - Width - 16;
            Status("Checking your window…");
            if (!await ReturnAsync(live,live.Generation) || !live.Arm())
            {
                if (session==live) { Release(); DisplaySetup("Couldn’t focus the selected window. Check it and try again."); }
                return;
            }
            Status($"Press {shortcut} to type a command.");
        }
        catch (InvalidDataException) { Release(); DisplaySetup("Check your control profile."); }
        finally { switching=false; }
    }

    private Profile? activeMap;
    private bool consent;
    private void HideTarget()
    {
        TargetPanel.Child=null;
        TargetPanel.Visibility=Visibility.Collapsed;
    }
    private async void Submit()
    {
        if (session is not {Armed:true} live || activeMap==null || collapsed || !IsActive || switching || pending!=null) return;
        string input=Entry.Text.Trim();
        if (!SafeJson.Text(input,240)) { Status("Enter one short command."); return; }
        Entry.Clear();
        if (GameCommands.IsStop(input)) { Halt("Stopped. Input is off."); return; }
        long generation=live.Generation;
        CommandTicket? ticket=null;
        using var job=pending=new CancellationTokenSource(CommandTicket.TimeoutMs);
        var token=job.Token;
        FoldTo(true);
        Status("Returning to the game…",true);
        try
        {
            if (!await ReturnAsync(live,generation) || (ticket=live.BeginCommand(generation))==null)
            { live.Stop("Focus changed. Input is off."); return; }
            token.ThrowIfCancellationRequested();
            var result=await PlayAsync(live,activeMap,input,ticket,token);
            if (!closing && live==session && live.Armed && generation==live.Generation)
                Status(result+"   ·   "+shortcut);
        }
        catch (OperationCanceledException) { if (session==live) live.Stop("Command cancelled or timed out."); }
        catch (CaptureUnavailableException) { if (session==live) live.Stop("No current game picture. Try a visible, windowed game. Input is off."); }
        catch (Exception) { if (session==live) live.Stop("Couldn’t verify the command. Input is off."); }
        finally
        {
            if (ticket!=null) live.EndCommand(ticket);
            if (pending==job) pending=null;
        }
    }

    private async Task<string> PlayAsync(LiveSession live,Profile map,string input,CommandTicket ticket,CancellationToken token)
    {
        var action=GameCommands.Basic(input,map);
        if (action==null)
        {
            if (GameCommands.VisualIssue(input) is { } issue) return issue;
            if (!consent || planner==null) return "Enable AI vision in Setup for visual commands.";
            long generation=live.Generation;
            bool Current() => !token.IsCancellationRequested && live.Armed && live.Ready &&
                live.Generation==generation && live.Foreground;
            var vision=new PlayVision(clock,live.Lease,map,frames,planner,Current,
                (frame,ct)=>Task.Run(()=>Still.Png(Still.Bitmap(frame,frame.Bounds,[])),ct),
                async (step,observed,ct)=>
                {
                    if (!await live.StepAsync(ticket,step,observed,ct)) return false;
                    // Let the renderer present the post-action view. There is no owned down during this delay.
                    await Task.Delay(step.Motion!=null ? 100 : 135,ct);
                    return Current();
                },
                (text,frame,plan)=>Dispatcher.InvokeAsync(()=>
                {
                    if (!Current() || session!=live || closing) return;
                    Status(text,true);
                    if (frame==null || plan==null) return;
                    TargetPanel.Child=Still.Surface(Still.Bitmap(frame,frame.Bounds,[]),
                        marker:Scene.Point(frame,plan.Anchor),box:Scene.Region(frame,plan.Box));
                    TargetPanel.Visibility=Visibility.Visible;
                }).Task);
            return await Task.Run(()=>vision.RunAsync(input,consent,token),token);
        }
        var label=action.Motion==null ? map.Actions.Single(a=>a.Id==action.ActionId).Label : "Camera";
        Status(label+"…",true);
        if (!await live.StepAsync(ticket,action,null,token)) { live.Stop("Command blocked."); return "Stopped."; }
        return $"Sent {label}. Check the game.";
    }
}
