using System.IO;
using System.Windows;
using System.Windows.Controls;
using InputX.Core;
using Microsoft.Win32;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell
{
    private readonly LocalStore store = new(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"InputX"));
    private Preferences prefs = Preferences.Default;
    private Teaching teaching = new(Profiles.Empty("My controls"));
    private Profile Map => teaching.Map;
    private const string ControlsTitle = "Controls";

    private void TryLocal(Action action)
    {
        try { action(); }
        catch (InvalidDataException e) { Tell(e.Message); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { Tell("Check access to the local folder and try again."); }
    }

    private static string BindingText(Tile a) => a.Binding.Mode == "tap" ?
        $"Tap {a.Binding.Code}" : $"Hold {a.Binding.Code} · up to {a.Binding.DurationMs} ms";

    private void ControlsPage()
    {
        back = null;
        CancelMedia();
        Page(Map.Name, selected==null ? "Choose a window to read controls or teach a button here." :
            "Show the control settings in your window, then read the labels.");
        var options = Row();
        if (selected != null) options.Children.Add(Btn("Read controls",()=>StartCapture(Analysis.Discover),"inspect",Tone.Primary));
        else if (!practiceOnly) options.Children.Add(Btn("Choose a window",()=>ShowPage(WindowsTitle),"window",Tone.Primary));
        options.Children.Add(Btn("Teach a button",()=>EditTile(),"add"));
        options.Children.Add(Btn("Profiles",ProfilesPage,"controls"));
        body.Children.Add(options);
        if (selected != null)
        {
            body.Children.Add(Text("Selected  ·  "+selected.Caption,16,Muted));
            if (teaching.Reviewed) body.Children.Add(Btn("Review rail",ReviewRail,"go",Tone.Primary));
        }
        if (Map.Actions.Length > 0)
        {
            if (teaching.Reviewed) body.Children.Add(Row(Btn("Arrange for me",Arrange,"controls",Tone.Soft),
                Btn("Edit panel",()=>PreviewBoard(Board.Build(Map,null,prefs.Order)),"edit")));
            var tiles = Columns(2);
            foreach (var a in Map.Actions)
            {
                var item = Btn(a.Label + "  ·  " + a.Binding.Code, () => Review(a),a.Icon, a.Verified ? Tone.Soft : Tone.Plain,true);
                var details = Text(a.Verified ? "Reviewed" : "Review needed",16,Muted,true);
                details.TextAlignment = TextAlignment.Center;
                tiles.Children.Add(Stack(item,details));
            }
            body.Children.Add(tiles);
            body.Children.Add(Row(Btn("Save profile", SaveProfile,"check"),Btn("Remember order", RememberOrder,"pin")));
        }
    }

    private void RememberOrder()
    {
        TryLocal(() =>
        {
            prefs = prefs with { Order=Map.Actions.Select(a => a.Slot).ToArray() };
            store.SaveData("preferences.json",prefs);
            Tell("Role order saved for other profiles.");
        });
    }

    private void ProfilesPage()
    {
        back = ControlsPage;
        var name = Field("Profile name",Map.Name);
        Page("Profiles", "Open or import to review a fresh copy. A saved profile never arms controls.",
            Card(Stack(Labeled("Profile name",name), Row(
                Btn("Save", () => TryLocal(() => { teaching.Rename(name.Text.Trim()); SaveProfile(); }), "check",Tone.Primary),
                Btn("New", () => ChangeProfile(Profiles.Empty(string.IsNullOrWhiteSpace(name.Text) ? "My controls" : name.Text.Trim())), "add"),
                Btn("Import", Import), Btn("Export", Export)))));
        TryLocal(() =>
        {
            foreach (var p in store.ProfilesOnDisk())
                body.Children.Add(Card(Stack(Text($"{p.Name}  ·  v{p.Revision}  ·  {p.Actions.Length} actions",20,Ink,true),
                    Row(Btn("Open",()=>ChangeProfile(p),"open"),Btn("Delete",()=>DeleteProfile(p),"close")))));
            if (store.Warning != null) Tell(store.Warning);
        });
    }

    private void ChangeProfile(Profile p)
    {
        worked.Clear();
        teaching = new(p);
        teaching.ApplyOrder(prefs.Order);
        ControlsPage();
        Tell("Disarmed. Review these buttons before play.");
    }

    private void DeleteProfile(Profile p)
    {
        back = ProfilesPage;
        Page("Delete profile?",p.Name, Row(Btn("Cancel",ProfilesPage,"back"), Btn("Delete saved copy",()=>TryLocal(() =>
        {
            store.Delete(p.ProfileId);
            if (Map.ProfileId == p.ProfileId) teaching = new(Profiles.Empty("My controls"));
            ProfilesPage();
            Tell("Saved profile deleted.");
        }),"close",Tone.Stop)));
    }

    private void SaveProfile() => TryLocal(() =>
    {
        store.Save(Map);
        Tell("Saved on this PC. Input remains off.");
        ControlsPage();
    });

    private void Import() => TryLocal(() =>
    {
        var file = new OpenFileDialog { Filter="Control profile|*.json", Multiselect=false };
        if (file.ShowDialog(this) == true) ChangeProfile(Profiles.Import(LocalStore.ReadBytes(file.FileName)));
    });
    private void Export() => TryLocal(() =>
    {
        var data = Profiles.Write(Map);
        var file = new SaveFileDialog { FileName="Controls.inputx.json", Filter="Control profile|*.json" };
        if (file.ShowDialog(this) == true) LocalStore.Replace(file.FileName,data);
    });

    private void EditTile(Tile? old = null, string? labelDraft = null, string? keyDraft = null, string? source = null)
    {
        back = ControlsPage;
        var label = Field("Action label", labelDraft ?? old?.Label ?? "",36);
        var key = Pick("Key or mouse button", Profiles.Codes, Profiles.Codes.IndexOf(keyDraft ?? old?.Binding.Code ?? ""));
        var slot = Pick("Role", Profiles.Slots, Profiles.Slots.IndexOf(old?.Slot ?? "custom"));
        var icons = Icons.Keys.ToList();
        var icon = Pick("Picture", icons, Math.Max(0, icons.IndexOf(old?.Icon ?? "custom")));
        var sample = Symbol(icon.SelectedItem.ToString()!,36);
        icon.SelectionChanged += (_,_) => sample.Text = Glyph((string)icon.SelectedItem);
        var hold = Check("Press and hold",old?.Binding.Mode=="hold");
        var duration = Field("Maximum hold in milliseconds", old?.Binding.Mode == "hold" ? old.Binding.DurationMs.ToString() : "250",3);
        var aliases = Field("Other phrases",old == null ? "" : string.Join(", ",old.Aliases),270);
        void Rehearse() => TryLocal(() =>
        {
            if (key.SelectedItem is not string code) { Tell("Choose a key from the list."); return; }
            bool held = hold.IsChecked == true;
            int.TryParse(duration.Text, out var ms);
            var proposal = new Tile(old?.Id ?? Profiles.NewId(), (string)slot.SelectedItem, label.Text.Trim(), (string)icon.SelectedItem,
                [..aliases.Text.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)],
                new(code, held ? "hold":"tap", held ? ms : 0), source ?? "manual",false);
            teaching.Edit(proposal);
            worked.Remove(proposal.Id);
            Review(proposal, true);
        });
        Page(old == null ? "Teach a button" : "Change a button", "Use a single control. Nothing is sent during setup.",
            Columns(2,Labeled("Short label",label), Labeled("Physical control",key)),
            Columns(2,Labeled("Picture",Row(icon,sample)),Labeled("Role",slot)),
            Row(Btn("Rehearse",Rehearse,"hand",Tone.Primary),Btn("Cancel",ControlsPage,"back")),
            Text("Optional settings",21,Ink,true), Columns(2,hold,Labeled("Hold limit in ms (50–750)",duration)),
            Labeled("Other phrases, separated by commas", aliases));
    }

    private void Review(Tile a, bool rehearse = false)
    {
        back = ControlsPage;
        var response = Text("Try it here first.",18,Muted);
        var approve = Btn("Approve binding", () =>
        {
            if (teaching.Approve(a.Id)) { ControlsPage(); Tell("Approved for practice. Live input is off."); }
        },"check",Tone.Primary);
        approve.IsEnabled = false;
        void TryIt()
        {
            if (!teaching.Rehearse(a.Id,recorder,++gesture)) return;
            response.Text = $"Recorded {BindingText(a)}  ·  {recorder.Count} total. Does it match?";
            approve.IsEnabled = true;
        }
        void Move(int direction) => TryLocal(() => { teaching.Move(a.Id, direction); ControlsPage(); });
        Page("Check your button", "Recording only. You will test this separately in your chosen window.",
            Card(Stack(Btn(a.Label,TryIt,a.Icon,Tone.Soft,true),Text(BindingText(a),22,Ink,true),response,
                Row(approve,Btn("Change",()=>EditTile(a),"edit")))),
            Row(Btn("Earlier",()=>Move(-1),"up"),Btn("Later",()=>Move(1),"down"),
                Btn("Remove",()=>{ teaching.Remove(a.Id); ControlsPage(); },"close")));
        if (rehearse) TryIt();
    }
}
