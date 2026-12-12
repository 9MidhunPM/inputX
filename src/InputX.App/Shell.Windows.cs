using InputX.Core;
using InputX.Windows;
using System.Windows;
using System.Windows.Controls;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell
{
    private readonly Targets targets;
    private readonly HashSet<string> worked = [];
    private WindowChoice? selected;
    private Rail? rail;
    private bool faulted;
    private const string WindowsTitle = "Window";
    internal static string Describe(Tile a) => BindingText(a);

    private void ChooseWindow()
    {
        back = null;
        var picker = Pick("Visible window", targets.List());
        var permitted = Check("This is an offline, permitted single-player session or an isolated test receiver.");
        var box = Stack(Labeled("Visible windows on this PC",picker), permitted);
        void Choose()
        {
            if (permitted.IsChecked != true || picker.SelectedItem is not WindowChoice item || !targets.Matches(item.Lease))
            {
                Tell("Choose a current window and confirm permission.");
                return;
            }
            selected = item;
            worked.Clear();
            teaching = new(Map);
            Tell("Window selected  ·  Disarmed");
            ShowPage(ControlsTitle);
        }
        box.Children.Add(Row(Btn("Choose window",Choose,"check",Tone.Primary), Btn("Refresh", ChooseWindow,"refresh")));
        Page("Choose a window", "Input and capture stay off. Exclude chat, purchases, protected sessions and online play. Use windowed mode.",Card(box));
        if (selected != null)
            body.Children.Add(Card(Stack(Text("Selected  ·  "+selected), Btn("Review rail",ReviewRail,"go",Tone.Soft))));
    }

    private void ReviewRail()
    {
        back = () => ShowPage(ControlsTitle);
        if (selected == null || !targets.Matches(selected.Lease))
        {
            selected=null;
            ShowPage(WindowsTitle);
            Tell("Choose a window again. Its position or identity changed.");
            return;
        }
        var modes = Pick("Play mode", Enum.GetValues<PlayMode>(),(int)PlayMode.Assist);
        var approval = Check("I checked this window and these bindings. Open disarmed.");
        var review = Text(string.Join("\n",Map.Actions.Select(a => $"{a.Label}   ·   {BindingText(a)}")),18,Ink,true);
        void Open()
        {
            if (faulted) { Tell("Check for stuck keys and restart before using input."); return; }
            if (!teaching.Reviewed || approval.IsChecked != true) { Tell("Approve each binding and check the window."); return; }
            if (selected == null || !targets.Matches(selected.Lease)) { ShowPage(WindowsTitle); Tell("Choose the window again."); return; }
            var mode=(PlayMode)modes.SelectedItem;
            var session = new LiveSession(clock,targets,selected.Lease,Map,mode,prefs.StopKey,prefs.SwitchKey);
            if (!session.Ready)
            {
                session.Dispose();
                Tell("Stop or window checks unavailable. Check the shortcut.");
                return;
            }
            string? rejected = null;
            var currentRail = new Rail(session,mode,Map,prefs,selected.Caption,worked,id => rejected=id,notes,()=>TryLocal(KeepNotes),
                new(clock,frames,planner,new LocalSpeech(),new PatchTracker()));
            rail = currentRail;
            currentRail.Closed += (_,_) =>
            {
                rail=null;
                faulted |= currentRail.Faulted;
                if (rejected!=null)
                {
                    worked.Remove(rejected);
                    teaching.Reject(rejected);
                }
                Show();
                ShowPage(currentRail.ReviewGoal ? GoalTitle : ControlsTitle);
                Tell(faulted ? "Input fault. Check for stuck keys and restart." : rejected!=null ?
                    "Control disabled. Change its binding." : "Disarmed. Check your controls.");
            };
            Hide();
            currentRail.Show();
        }
        Page("Check before play",selected.ToString(), Card(Stack(review,approval,
            Row(modes,Btn("Open rail",Open,"go",Tone.Primary)))),
            Text($"Only Assist can send. Focus the selected window yourself, then tap Arm controls. Stop with Ctrl+Shift+F{prefs.StopKey}."));
    }

    private void AccessPage()
    {
        var side = Check("Dock on the left",prefs.Left);
        var large = Check("Larger rail",prefs.Large);
        var contrast = Check("Use Windows colours",prefs.Contrast);
        var stop = Pick("Stop shortcut",Enumerable.Range(6,6).Select(k=>$"Ctrl+Shift+F{k}").ToList(),prefs.StopKey-6);
        var scan=Pick("One switch",new[]{"Off","F6","F7","F8","F9","F10","F11"},prefs.SwitchKey==0?0:prefs.SwitchKey-5);
        var speed=Pick("Scan speed",Enumerable.Range(1,10).Select(i=>$"{i/2d:0.0} seconds").ToArray(),Math.Clamp(prefs.ScanMs/500-1,0,9));
        var voice=Check("Offer local speech",prefs.Voice);
        var read=Check("Offer read-aloud",prefs.Narrate);
        Page("Access","The microphone stays off until you choose Speak.",Card(Stack(Columns(2,side,large,voice,read),contrast,
            Columns(2,Labeled("Single switch",scan),Labeled("Scan interval",speed)),
            Labeled("Stop shortcut",stop),Btn("Save preferences",()=>TryLocal(() =>
            {
                int key=scan.SelectedIndex==0 ? 0 : scan.SelectedIndex+5;
                SafeJson.Require(key!=stop.SelectedIndex+6,"Use different switch and Stop keys.");
                prefs = prefs with { Left=side.IsChecked==true, Large=large.IsChecked==true,
                    SwitchKey=key, ScanMs=(speed.SelectedIndex+1)*500, Voice=voice.IsChecked==true, Narrate=read.IsChecked==true,
                    Contrast=contrast.IsChecked==true, StopKey=stop.SelectedIndex+6 };
                store.SaveData("preferences.json",prefs);
                SetupScanner();
                Contrast=prefs.Contrast;
                Tell("Preferences saved. Restart to apply colours everywhere.");
            }),"check",Tone.Primary))));
        if (!practiceOnly) body.Children.Add(Btn("Personal cloud access",CredentialPage,"key"));
    }
}
